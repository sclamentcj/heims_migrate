"""Whitelisted methods behind the Desk buttons (SPEC-012 §10). Each checks the role on the server first."""

import frappe
from frappe import _
from frappe.utils import now_datetime

from heims_migrate.engine import checks, guards, issues, reconcile, runner
from heims_migrate.engine import issues as issues_mod
from heims_migrate.engine import settings as settings_mod


@frappe.whitelist()
def check_source(source):
	guards.require_manager()
	if guards.busy_problem():
		frappe.throw(guards.busy_problem())
	return checks.check_source(source)


@frappe.whitelist()
def step_state(step):
	"""Why each button is disabled, and the backup on file, for the step form."""
	guards.require_manager()
	doc = frappe.get_doc("Migration Step", step)
	path, age = guards.latest_backup()
	return {
		"problems": guards.problems(doc),
		"backup": {
			"file": path and path.rsplit("/", 1)[-1],
			"age_minutes": None if age is None else int(age // 60),
		},
		"open_exceptions": issues.open_exceptions(doc.source, doc.step_no),
		"running": frappe.get_all(
			"Migration Run",
			filters={"step": step, "status": ["in", ["Queued", "Running"]]},
			fields=["name", "mode", "status", "rows_done"],
			limit=1,
		),
	}


@frappe.whitelist()
def check_step(step):
	guards.require_manager()
	return runner.start(step, "Check")


@frappe.whitelist()
def migrate_step(step):
	guards.require_migrator()
	return runner.start(step, "Migrate")


@frappe.whitelist()
def take_backup():
	guards.require_migrator()
	if guards.busy_problem():
		frappe.throw(guards.busy_problem())
	frappe.enqueue(
		"heims_migrate.api._backup",
		queue="long",
		timeout=3600,
		user=frappe.session.user,
		job_id=f"heims_migrate::backup::{frappe.local.site}",
		deduplicate=True,
	)
	return True


def _backup(user):
	from frappe.utils.backups import new_backup

	new_backup(ignore_files=False, force=True)
	frappe.publish_realtime("heims_migrate_backup", {"done": 1}, user=user)


@frappe.whitelist()
def cancel_run(run):
	guards.require_manager()
	return runner.cancel(run)


@frappe.whitelist()
def reconcile_step(step):
	guards.require_manager()
	doc = frappe.get_doc("Migration Step", step)
	if doc.status not in ("Migrated", "Accepted"):
		frappe.throw(_("Migrate the step first"))
	if guards.busy_problem():
		frappe.throw(guards.busy_problem())
	return reconcile.recount(step)


@frappe.whitelist()
def sample_step(step):
	guards.require_manager()
	return reconcile.samples(step)


@frappe.whitelist()
def accept_step(step, remarks=None):
	guards.require_manager()
	doc = frappe.get_doc("Migration Step", step)
	problem = guards.accept_problem(doc)
	if problem:
		frappe.throw(problem)
	doc.status = "Accepted"
	doc.accepted_by = frappe.session.user
	doc.accepted_on = now_datetime()
	doc.acceptance_remarks = remarks
	doc.flags.ignore_permissions = True
	doc.save()
	return doc.name


@frappe.whitelist()
def close_issue(issue, reason):
	guards.require_manager()
	name = issues.accept_loss(issue, reason)
	doc = frappe.get_doc("Migration Issue", name)
	step = frappe.db.get_value("Migration Step", {"source": doc.source, "step_no": doc.step_no}, "name")
	if step:
		frappe.db.set_value(
			"Migration Step", step, "open_exceptions", issues.open_exceptions(doc.source, doc.step_no)
		)
	return name


@frappe.whitelist(methods=["POST"])
def close_issues(issues, reason):
	"""Close several open exceptions as Accepted Loss with one reason (the Desk's "Accept loss for selected")."""
	guards.require_manager()
	names = frappe.parse_json(issues) or []
	if not names:
		frappe.throw(_("Select the exceptions to close"))
	steps = set()
	for name in names:
		issues_mod.accept_loss(name, reason)
		doc = frappe.db.get_value("Migration Issue", name, ["source", "step_no"], as_dict=True)
		steps.add((doc.source, doc.step_no))
	for source, step_no in steps:
		step = frappe.db.get_value("Migration Step", {"source": source, "step_no": step_no}, "name")
		if step:
			frappe.db.set_value(
				"Migration Step", step, "open_exceptions", issues_mod.open_exceptions(source, step_no)
			)
	return len(names)


@frappe.whitelist()
def export_settings(source):
	guards.require_manager()
	return settings_mod.export(frappe.get_doc("Migration Source", source))


@frappe.whitelist()
def import_settings(source, data):
	guards.require_manager()
	doc = settings_mod.apply(frappe.get_doc("Migration Source", source), data)
	doc.save()
	return doc.name
