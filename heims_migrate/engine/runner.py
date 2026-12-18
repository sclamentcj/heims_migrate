"""Check and Migrate jobs (SPEC-012 FR-1205 to FR-1209, FR-1213).

Every row runs in its own savepoint, so a row that fails is rolled back alone and the run goes on. The run commits
every CHUNK rows. Migrate is safe to repeat (FR-1208), so a run that stops part-way is recovered by running the step
again; there is no checkpoint or resume.
"""

import traceback
from collections import Counter

import frappe
from frappe import _
from frappe.utils import cstr, now_datetime, strip_html

from heims_migrate.engine import guards, issues, mapmap, reconcile, registry
from heims_migrate.engine import settings as settings_mod
from heims_migrate.engine import source as src
from heims_migrate.engine.context import Context
from heims_migrate.engine.mapper import Fail, Skip

CHUNK = 500
LIVE_EVERY = 25
SAVEPOINT = "heims_migrate_row"


# ------------------------------------------------------------------ starting a run


def start(step_name, mode):
	step = frappe.get_doc("Migration Step", step_name)
	# One run at a time on the site: lock the Source row, then look again for a run in progress.
	frappe.db.get_value("Migration Source", step.source, "name", for_update=True)
	problem = guards.check_problem(step) if mode == "Check" else guards.migrate_problem(step)
	if problem:
		frappe.throw(problem)
	backup = guards.latest_backup()[0] if mode == "Migrate" else None
	run = frappe.get_doc(
		{
			"doctype": "Migration Run",
			"source": step.source,
			"step": step.name,
			"step_no": step.step_no,
			"mode": mode,
			"status": "Queued",
			"started_by": frappe.session.user,
			"backup_file": backup and backup.rsplit("/", 1)[-1],
		}
	).insert(ignore_permissions=True)
	job = frappe.enqueue(
		"heims_migrate.engine.runner.execute",
		queue="long",
		# Steps 7 and 8 run for hours on a large college; RQ hard-kills a job at its timeout and leaves the run
		# Running (MRUN-00033 died at 4 hours, 200 enrolments from the end).
		timeout=24 * 3600,
		run=run.name,
		job_id=f"heims_migrate::{run.name}",
		enqueue_after_commit=True,
	)
	run.db_set("job_id", getattr(job, "id", None) or f"heims_migrate::{run.name}")
	return run.name


def cancel(run_name):
	run = frappe.get_doc("Migration Run", run_name)
	if run.status not in ("Queued", "Running"):
		frappe.throw(
			_("Run {0} is {1}; only a queued or running run can be cancelled").format(run.name, run.status)
		)
	run.db_set(
		{
			"status": "Cancelled",
			"finished_on": now_datetime(),
			"error": _("Cancelled by {0}").format(frappe.session.user),
		}
	)
	if run.mode == "Migrate":
		frappe.db.set_value("Migration Step", run.step, "status", "Failed")
	return run.name


def _cancelled(run_name):
	return frappe.db.get_value("Migration Run", run_name, "status", for_update=False) == "Cancelled"


# ------------------------------------------------------------------ the job


def execute(run):
	run_doc = frappe.get_doc("Migration Run", run)
	if run_doc.status != "Queued":
		return
	step = frappe.get_doc("Migration Step", run_doc.step)
	source_doc = frappe.get_doc("Migration Source", run_doc.source)
	previous_status = step.status
	run_doc.db_set({"status": "Running", "started_on": now_datetime()})
	if run_doc.mode == "Migrate":
		step.db_set("status", "Running")
	frappe.db.commit()

	muted = frappe.flags.mute_emails
	frappe.flags.mute_emails = True
	try:
		result = _run(run_doc, step, source_doc)
		if _cancelled(run):
			return
		_finish(run_doc, step, result)
		_notify(
			run_doc,
			step,
			_("Step {0} {1}: {2}").format(
				step.step_no, _("checked") if run_doc.mode == "Check" else _("migrated"), result["summary"]
			),
		)
	except Exception:
		frappe.db.rollback()
		run_doc.reload()
		run_doc.db_set(
			{"status": "Failed", "finished_on": now_datetime(), "error": traceback.format_exc()[-8000:]}
		)
		frappe.db.set_value(
			"Migration Step", step.name, "status", "Failed" if run_doc.mode == "Migrate" else previous_status
		)
		_notify(
			run_doc,
			step,
			_("Step {0} stopped with an error. Open run {1}.").format(step.step_no, run_doc.name),
		)
		frappe.db.commit()
	finally:
		frappe.flags.mute_emails = muted


def _run(run_doc, step, source_doc):
	settings = settings_mod.load(source_doc)
	mode = run_doc.mode
	with src.connect(source_doc) as conn:
		ctx = Context(source_doc, settings, conn, run_doc.name, mode, registry.layout())
		issues.clear_for_run(source_doc.name, step.step_no, mode)
		maps = mapmap.load(source_doc.name, step.step_no)
		counts, seen, done = {}, {}, 0
		for mapper in registry.mappers(step.step_no):
			c = counts[mapper.entity] = Counter()
			keys = seen[mapper.entity] = set()
			for row in mapper.rows(ctx):
				key = (mapper.map_table(row), mapper.key(row))
				if key in keys:
					continue
				keys.add(key)
				c["in_scope"] += 1
				_process(ctx, mapper, row, c, maps)
				done += 1
				if done % CHUNK == 0:
					frappe.db.commit()
					if _cancelled(run_doc.name):
						return {}
					_progress(run_doc, step, mapper.entity, done)
				elif done % LIVE_EVERY == 0:
					# Some HEIMS inserts take seconds (ERPNext clears the whole cache on every Employee save),
					# so tell the page between commits; the run row itself changes only at a commit.
					_progress(run_doc, step, mapper.entity, done, store=False)
			frappe.db.commit()
			_progress(run_doc, step, mapper.entity, done)
		if mode == "Migrate":
			reconcile.report_deleted(ctx, step.step_no, seen)
		entities = reconcile.entities(ctx, step.step_no, counts, seen if mode == "Migrate" else None)
	frappe.db.commit()
	return {"entities": entities, "rows": done, "summary": reconcile.summary(entities, mode)}


def _process(ctx, mapper, row, c, maps):
	table, key = mapper.map_table(row), mapper.key(row)
	ctx.defaults = []
	try:
		reason = ctx.settings.skip_reason(mapper.step, table, row)
		if reason:
			raise Skip(reason)
		if ctx.mode == "Check":
			_check_row(ctx, mapper, row, c, maps)
			return
		frappe.db.savepoint(SAVEPOINT)
		try:
			target, outcome = _load_row(ctx, mapper, row, maps)
		except BaseException:
			frappe.db.rollback(save_point=SAVEPOINT)
			raise
		frappe.db.release_savepoint(SAVEPOINT)
		c[outcome] += 1
		c["defaults"] += len(ctx.defaults)
		mapmap.upsert(
			ctx.source,
			mapper.step,
			mapper.entity,
			table,
			key,
			"Migrated",
			ctx.run,
			mapper.target_doctype or None,
			target,
			_fp(mapper, ctx, row),
			mapper.mapping_version,
			ctx.defaults,
		)
		ctx.remember(table, key, target)
		issues.close_loaded(ctx, mapper, row)
		for what in ctx.defaults:
			issues.record(ctx, mapper, row, "Default", what)
	except Skip as e:
		c["skipped"] += 1
		if ctx.mode == "Migrate":
			mapmap.upsert(ctx.source, mapper.step, mapper.entity, table, key, "Skipped", ctx.run)
		issues.record(ctx, mapper, row, "Skipped", e.reason)
	except Fail as e:
		c["exceptions"] += 1
		if ctx.mode == "Migrate":
			mapmap.upsert(ctx.source, mapper.step, mapper.entity, table, key, "Exception", ctx.run)
		issues.record(ctx, mapper, row, "Exception", e.reason, waits_for=e.waits_for)
	except Exception as e:
		# A HEIMS rule refused the record: keep its message for the college and the traceback for support.
		c["exceptions"] += 1
		if ctx.mode == "Migrate":
			mapmap.upsert(ctx.source, mapper.step, mapper.entity, table, key, "Exception", ctx.run)
		message = strip_html(cstr(getattr(e, "message", None) or e)).strip() or e.__class__.__name__
		issues.record(
			ctx,
			mapper,
			row,
			"Exception",
			_("HEIMS refused the record: {0}").format(message)[:1000],
			error_text=traceback.format_exc()[-4000:],
		)
	finally:
		frappe.local.message_log = []


def _fp(mapper, ctx, row):
	return ctx.cache.get(("fp", mapper.entity, mapper.map_table(row), mapper.key(row)))


def _load_row(ctx, mapper, row, maps):
	"""Create, update or leave the row's HEIMS record. Returns (target name, 'created' | 'updated' | 'unchanged')."""
	table, key = mapper.map_table(row), mapper.key(row)
	values = mapper.transform(ctx, row)
	_merge_checks(ctx, mapper, row)
	fp = mapmap.fingerprint(values, mapper.mapping_version)
	ctx.cache[("fp", mapper.entity, table, key)] = fp
	existing = maps.get((table, key))
	doctype = mapper.target_doctype or (existing and existing.target_doctype)
	if (
		existing
		and existing.outcome == "Migrated"
		and existing.target_name
		and frappe.db.exists(doctype, existing.target_name)
	):
		if existing.fingerprint == fp:
			return existing.target_name, "unchanged"
		mapper.update(ctx, existing.target_name, values)
		return existing.target_name, "updated"
	adopted = mapper.match(ctx, row, values)
	if adopted:
		mapper.update(ctx, adopted, values)
		return adopted, "created"
	return mapper.create(ctx, values), "created"


def _merge_checks(ctx, mapper, row):
	"""Fold the mapper's own checks into the row: its defaults join the transform's (once each), so Check and
	Migrate report the same defaults. Returns the other findings, which only Check records: at Migrate the
	transform or HEIMS itself refuses such a row."""
	others = []
	for issue_type, reason in mapper.checks(ctx, row):
		if issue_type == "Default":
			if reason not in ctx.defaults:
				ctx.defaults.append(reason)
		else:
			others.append((issue_type, reason))
	return others


def _check_row(ctx, mapper, row, c, maps):
	"""What Migrate would do with the row, without writing to HEIMS (FR-1205)."""
	values = mapper.transform(ctx, row)
	for issue_type, reason in _merge_checks(ctx, mapper, row):
		issues.record(ctx, mapper, row, issue_type, reason)
	fp = mapmap.fingerprint(values, mapper.mapping_version)
	existing = maps.get((mapper.map_table(row), mapper.key(row)))
	if existing and existing.outcome == "Migrated":
		c["unchanged" if existing.fingerprint == fp else "updated"] += 1
	else:
		c["created"] += 1
		# Later rows of the same step may link to this one; in Check it does not exist yet.
		ctx.remember(mapper.map_table(row), mapper.key(row), f"(new {mapper.entity} {mapper.key(row)})")
	c["defaults"] += len(ctx.defaults)
	for what in ctx.defaults:
		issues.record(ctx, mapper, row, "Default", what)


# ------------------------------------------------------------------ finishing


def _finish(run_doc, step, result):
	entities = result["entities"]
	totals = Counter()
	for e in entities:
		for k in (
			"in_scope",
			"created",
			"updated",
			"unchanged",
			"skipped",
			"exceptions",
			"defaults",
			"difference",
		):
			totals[k] += e.get(k) or 0
	step.reload()
	step.set("entities", [])
	for e in entities:
		step.append("entities", e)
	step.in_scope = totals["in_scope"]
	step.migrated = totals["created"] + totals["updated"] + totals["unchanged"]
	step.skipped = totals["skipped"]
	step.exceptions = totals["exceptions"]
	step.defaults = totals["defaults"]
	step.difference = totals["difference"]
	step.open_exceptions = issues.open_exceptions(step.source, step.step_no)
	if run_doc.mode == "Check":
		step.last_check = now_datetime()
		if step.status in ("Not Started", "Failed"):
			step.status = "Checked"
	else:
		step.last_run = now_datetime()
		step.last_run_by = run_doc.started_by
		step.status = "Migrated"
		step.accepted_by = step.accepted_on = step.acceptance_remarks = None
	step.flags.ignore_permissions = True
	step.save()
	run_doc.reload()
	run_doc.db_set(
		{
			"status": "Completed",
			"finished_on": now_datetime(),
			"rows_done": result["rows"],
			"summary": result["summary"],
		}
	)
	frappe.db.commit()


def _progress(run_doc, step, entity, done, store=True):
	if store:
		frappe.db.set_value("Migration Run", run_doc.name, "rows_done", done, update_modified=False)
	frappe.publish_realtime(
		"heims_migrate_progress",
		{"step": step.name, "run": run_doc.name, "entity": entity, "done": done},
		user=run_doc.started_by,
	)


def _notify(run_doc, step, subject):
	frappe.get_doc(
		{
			"doctype": "Notification Log",
			"subject": subject,
			"for_user": run_doc.started_by,
			"type": "Alert",
			"document_type": "Migration Step",
			"document_name": step.name,
		}
	).insert(ignore_permissions=True)
	frappe.publish_realtime(
		"heims_migrate_done", {"step": step.name, "run": run_doc.name}, user=run_doc.started_by
	)
