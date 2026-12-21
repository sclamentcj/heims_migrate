"""Read and save calls behind the Migration Desk page (ported from the mig-bk page, reshaped for steps).

Actions (Check, Migrate, Accept, ...) stay in `api.py`, so the page and the step form share one set of rules.
"""

import json

import frappe
from frappe import _

from heims_migrate.engine import guards, issues, registry
from heims_migrate.engine import settings as settings_mod

ACTIVE = ("Queued", "Running")
RUN_FIELDS = [
	"name",
	"source",
	"step",
	"step_no",
	"mode",
	"status",
	"started_by",
	"started_on",
	"finished_on",
	"rows_done",
	"summary",
	"error",
]


def _can_manage():
	return "Migration Manager" in frappe.get_roles() or "System Manager" in frappe.get_roles()


def _require_reader():
	if not _can_manage():
		frappe.throw(_("Only a Migration Manager can open the Migration Desk"), frappe.PermissionError)


@frappe.whitelist()
def page_data(source=None):
	_require_reader()
	sources = frappe.get_all("Migration Source", fields=["name", "label", "status"], order_by="name")
	if not source and sources:
		source = sources[0].name
	out = {
		"sources": sources,
		"source": None,
		"steps": [],
		"run": None,
		"open_exceptions": 0,
		"backup": _backup(),
		"can_manage": _can_manage(),
		"can_migrate": "System Manager" in frappe.get_roles() and _can_manage(),
	}
	if not source or not frappe.db.exists("Migration Source", source):
		return out

	doc = frappe.get_doc("Migration Source", source)
	out["source"] = {
		"name": doc.name,
		"label": doc.label,
		"status": doc.status,
		"host": doc.host,
		"port": doc.port,
		"database": doc.database,
		"db_user": doc.db_user,
		"checked_on": doc.checked_on,
		"hgp_base_version": doc.hgp_base_version,
		"check_report": doc.check_report,
	}
	steps = frappe.get_all(
		"Migration Step",
		filters={"source": source},
		fields=[
			"name",
			"step_no",
			"title",
			"status",
			"depends_on",
			"in_scope",
			"migrated",
			"skipped",
			"exceptions",
			"open_exceptions",
			"defaults",
			"difference",
			"last_check",
			"last_run",
			"accepted_by",
			"accepted_on",
		],
		order_by="step_no",
	)
	for s in steps:
		s["built"] = s.step_no == 0 or registry.is_built(s.step_no)
		s["problems"] = guards.problems(frappe.get_doc("Migration Step", s.name)) if s["built"] else {}
		# The records the step loads, in load order, so the college can see where (say) batches come.
		s["loads"] = [m.entity for m in registry.mappers(s.step_no)] if s["built"] else []
	out["steps"] = steps
	out["open_exceptions"] = sum(s.open_exceptions or 0 for s in steps)
	latest = frappe.get_all(
		"Migration Run", filters={"source": source}, pluck="name", order_by="creation desc", limit=1
	)
	out["run"] = run_progress(latest[0]) if latest else None
	return out


def _backup():
	path, age = guards.latest_backup()
	return {"file": path and path.rsplit("/", 1)[-1], "age_minutes": None if age is None else int(age // 60)}


@frappe.whitelist()
def run_progress(run):
	_require_reader()
	r = frappe.db.get_value("Migration Run", run, RUN_FIELDS, as_dict=True)
	if not r:
		return None
	r["active"] = r.status in ACTIVE
	r["error"] = (r.error or "").strip().splitlines()[-1:] if r.error else []
	# Rows expected: what the last Check or Migrate of the step found in scope.
	r["in_scope"] = frappe.db.get_value("Migration Step", r.step, "in_scope") or 0
	r["step_title"] = frappe.db.get_value("Migration Step", r.step, "title")
	return r


@frappe.whitelist()
def readiness(source, step_no):
	"""What the last Check found, grouped by rule: what the college must fix, and what will use a default."""
	_require_reader()
	rows = frappe.db.sql(
		"""select entity, issue_type, reason, waits_for, count(*) as n_rows,
			substring_index(group_concat(source_id order by source_id separator ','), ',', 20) as sample_ids,
			max(run) as run, max(creation) as found_on
		from `tabMigration Issue`
		where source = %(source)s and step_no = %(step)s and origin = 'Check' and status = 'Open'
		group by entity, issue_type, reason, waits_for
		order by field(issue_type, 'Exception', 'Default', 'Skipped'), n_rows desc""",
		{"source": source, "step": int(step_no)},
		as_dict=True,
	)
	for r in rows:
		r["sample_ids"] = (r.sample_ids or "").split(",") if r.sample_ids else []
	return rows


@frappe.whitelist()
def issue_list(source, step_no=None, issue_type=None, status="Open", origin=None, limit=500):
	_require_reader()
	filters = {"source": source}
	if step_no not in (None, "", "all"):
		filters["step_no"] = int(step_no)
	if issue_type:
		filters["issue_type"] = issue_type
	if status and status != "All":
		filters["status"] = status
	if origin:
		filters["origin"] = origin
	limit = min(int(limit or 500), 2000)
	rows = frappe.get_all(
		"Migration Issue",
		filters=filters,
		fields=[
			"name",
			"step_no",
			"entity",
			"issue_type",
			"origin",
			"status",
			"source_table",
			"source_id",
			"source_label",
			"reason",
			"waits_for",
			"closed_as",
			"close_reason",
		],
		order_by="step_no asc, entity asc, creation asc",
		limit=limit,
	)
	rank = {"Exception": 0, "Default": 1, "Skipped": 2}
	rows.sort(key=lambda r: (r.step_no, rank.get(r.issue_type, 3), r.entity))
	return {"rows": rows, "total": frappe.db.count("Migration Issue", filters)}


@frappe.whitelist()
def reconciliation(step):
	_require_reader()
	doc = frappe.get_doc("Migration Step", step)
	problem = guards.accept_problem(doc) if doc.status != "Accepted" else None
	return {
		"name": doc.name,
		"step_no": doc.step_no,
		"title": doc.title,
		"status": doc.status,
		"entities": [e.as_dict() for e in doc.entities],
		"totals": {
			k: doc.get(k) for k in ("in_scope", "migrated", "skipped", "exceptions", "defaults", "difference")
		},
		"open_exceptions": issues.open_exceptions(doc.source, doc.step_no),
		"last_run": doc.last_run,
		"accepted_by": doc.accepted_by,
		"accepted_on": doc.accepted_on,
		"acceptance_remarks": doc.acceptance_remarks,
		"accept_problem": problem,
		"reconcile_problem": None if doc.status in ("Migrated", "Accepted") else _("Migrate the step first"),
	}


# ------------------------------------------------------------------ configuration


SETTING_TYPES = {
	"overwrite_institution_values": "check",
	"hours_per_credit": "float",
	"practical_exam_hours": "float",
	"minimum_credits_fallback": "float",
	"default_credits": "float",
}
SETTING_LABELS = {
	"campus_code": _("Campus code"),
	"campus_name": _("Campus name"),
	"hours_per_credit": _("Hours per credit"),
	"credit_scheme": _("Credit scheme"),
	"default_course_category": _("Default course category"),
	"practical_exam_hours": _("Exam hours for a practical course"),
	"minimum_credits_fallback": _("Minimum credits for a version without credits"),
	"default_credits": _("Credits for a curriculum course with none in HiGrade"),
	"default_designation": _("Default designation"),
	"default_joining_date": _("Default joining date"),
	"former_staff_end_date": _("End date for former staff"),
	"overwrite_institution_values": _("Overwrite values already set on the Institution"),
}


@frappe.whitelist()
def configuration(source):
	"""Shipped defaults with this college's overrides on top, so the page can show both."""
	_require_reader()
	doc = frappe.get_doc("Migration Source", source)
	default_settings, default_maps = settings_mod.defaults()
	settings = [
		{
			"key": f,
			"label": SETTING_LABELS.get(f, f),
			"type": SETTING_TYPES.get(f, "date" if f.endswith("_date") else "data"),
			# An empty number field reads back as 0; show it as empty so the default applies (as in load()).
			"value": doc.get(f) or None,
			"default": default_settings.get(f),
		}
		for f in settings_mod.SETTING_FIELDS
	]
	overrides = {}
	for r in doc.value_maps:
		overrides.setdefault(r.map_name, {})[r.source_value] = r.target_value
	maps = {}
	for name in sorted(set(default_maps) | set(overrides)):
		rows = {}
		for k, v in (default_maps.get(name) or {}).items():
			rows[k] = {"source_value": k, "target_value": v, "is_default": 1, "default_value": v}
		for k, v in (overrides.get(name) or {}).items():
			row = rows.setdefault(k, {"source_value": k, "is_default": 0, "default_value": None})
			row["target_value"] = v
		maps[name] = list(rows.values())
	return {
		"settings": settings,
		"maps": maps,
		"skip_rules": [
			{k: r.get(k) for k in ("step", "source_table", "field", "value", "reason")}
			for r in doc.skip_rules
		],
		"steps": [{"no": s["no"], "title": s["title"]} for s in registry.STEPS if s["no"]],
		"can_manage": _can_manage(),
	}


@frappe.whitelist()
def save_configuration(source, data):
	"""Store only what differs from the shipped defaults, through the same path as Import."""
	guards.require_manager()
	if isinstance(data, str):
		data = json.loads(data)
	default_settings, default_maps = settings_mod.defaults()
	settings = {
		k: v
		for k, v in (data.get("settings") or {}).items()
		if k in settings_mod.SETTING_FIELDS and v not in (None, "") and v != default_settings.get(k)
	}
	value_maps = []
	for r in data.get("value_maps") or []:
		name, src, tgt = r.get("map_name"), (r.get("source_value") or "").strip(), r.get("target_value")
		if not name or not src or tgt in (None, ""):
			continue
		if (default_maps.get(name) or {}).get(src) == tgt:
			continue
		value_maps.append({"map_name": name, "source_value": src, "target_value": tgt})
	doc = frappe.get_doc("Migration Source", source)
	settings_mod.apply(
		doc, {"settings": settings, "value_maps": value_maps, "skip_rules": data.get("skip_rules") or []}
	)
	doc.save()
	return doc.name
