"""Conditions a run must meet (SPEC-012 FR-1206, FR-1212, §4). Each returns a reason, or None when it is met, so
the form can show why a button is disabled and the server refuses with the same words."""

import glob
import os
import time

import frappe
from frappe import _

from heims_migrate.engine import issues, registry

MANAGER = "Migration Manager"
BACKUP_MAX_AGE = 3600  # seconds (INT-012 BR-1226)


def require_manager():
	if MANAGER not in frappe.get_roles():
		frappe.throw(_("Only a Migration Manager can do this"), frappe.PermissionError)


def require_migrator():
	"""Migrate writes HEIMS records as the operator, so it also needs System Manager (BD-1)."""
	require_manager()
	if "System Manager" not in frappe.get_roles():
		frappe.throw(
			_("Migrate needs the System Manager role as well as Migration Manager"), frappe.PermissionError
		)


def latest_backup():
	"""(path, age in seconds) of the newest database backup of this site, or (None, None)."""
	folder = frappe.get_site_path("private", "backups")
	files = glob.glob(os.path.join(folder, "*-database.sql.gz"))
	if not files:
		return None, None
	newest = max(files, key=os.path.getmtime)
	return newest, time.time() - os.path.getmtime(newest)


def backup_problem():
	path, age = latest_backup()
	if not path or age > BACKUP_MAX_AGE:
		return _("Take a backup first: there is no site backup from the last hour")
	return None


def busy_problem():
	running = frappe.get_all(
		"Migration Run", filters={"status": ["in", ["Queued", "Running"]]}, fields=["name", "step"], limit=1
	)
	if running:
		return _("Run {0} is still in progress").format(running[0].name)
	return None


def source_problem(source):
	if frappe.db.get_value("Migration Source", source, "status") != "Ready":
		return _("Run Check Source first: the source is not Ready")
	return None


def dependency_problem(step_doc):
	waiting = []
	for no in registry.step(step_doc.step_no)["depends"]:
		status = frappe.db.get_value("Migration Step", {"source": step_doc.source, "step_no": no}, "status")
		if status != "Accepted":
			waiting.append(str(no))
	if waiting:
		return _("Accept step {0} first").format(", ".join(waiting))
	return None


def built_problem(step_doc):
	if not registry.is_built(step_doc.step_no):
		return _("Step {0} is not built yet").format(step_doc.step_no)
	return None


def precondition_problem(step_doc):
	if not registry.is_built(step_doc.step_no):
		return None
	return registry.precondition(step_doc.step_no, frappe.get_doc("Migration Source", step_doc.source))


def check_problem(step_doc):
	return (
		built_problem(step_doc)
		or source_problem(step_doc.source)
		or busy_problem()
		or precondition_problem(step_doc)
	)


def migrate_problem(step_doc):
	if step_doc.step_no == 0:
		return _("Step 0 has nothing to migrate; accept it once Check Source is Ready")
	return (
		built_problem(step_doc)
		or source_problem(step_doc.source)
		or busy_problem()
		or dependency_problem(step_doc)
		or precondition_problem(step_doc)
		or backup_problem()
	)


def accept_problem(step_doc):
	if step_doc.step_no == 0:
		return source_problem(step_doc.source)
	if step_doc.status != "Migrated":
		return _("Only a migrated step can be accepted")
	if busy_problem():
		return busy_problem()
	open_count = issues.open_exceptions(step_doc.source, step_doc.step_no)
	if open_count:
		return _("{0} open exception(s): load them or close them as Accepted Loss").format(open_count)
	if step_doc.difference:
		return _("The difference is {0}; it must be 0").format(step_doc.difference)
	return None


def problems(step_doc):
	"""Why each button is disabled, for the form."""
	return {
		# Step 0's Check is Check Source, which is how a source becomes Ready.
		"check": busy_problem() if step_doc.step_no == 0 else check_problem(step_doc),
		"backup": busy_problem(),
		"migrate": migrate_problem(step_doc),
		"reconcile": None if step_doc.status in ("Migrated", "Accepted") else _("Migrate the step first"),
		"accept": accept_problem(step_doc) if step_doc.status != "Accepted" else _("Already accepted"),
	}
