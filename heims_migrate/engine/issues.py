"""Migration Issues: exceptions (block acceptance), defaults and skips (SPEC-012 FR-1210)."""

import frappe
from frappe import _
from frappe.utils import now_datetime


def clear_for_run(source, step_no, mode):
	"""A new run replaces the step's Check findings and the informational issues of the last Migrate. Exceptions
	found by Migrate stay: they close when the row loads (FR-1210)."""
	frappe.db.delete("Migration Issue", {"source": source, "step_no": step_no, "origin": "Check"})
	if mode == "Migrate":
		frappe.db.delete(
			"Migration Issue",
			{
				"source": source,
				"step_no": step_no,
				"origin": "Migrate",
				"issue_type": ["in", ["Default", "Skipped"]],
			},
		)


def record(ctx, mapper, row, issue_type, reason, error_text=None, waits_for=None):
	values = {
		"source": ctx.source,
		"step_no": mapper.step,
		"entity": mapper.entity,
		"issue_type": issue_type,
		"origin": ctx.mode,
		"source_table": mapper.map_table(row),
		"source_id": mapper.key(row),
		"source_label": mapper.label(row)[:140],
		"run": ctx.run,
		"reason": reason,
		"waits_for": waits_for,
		"error_text": error_text,
	}
	if issue_type == "Exception" and ctx.mode == "Migrate":
		existing = frappe.db.get_value(
			"Migration Issue",
			{
				"source": ctx.source,
				"step_no": mapper.step,
				"entity": mapper.entity,
				"issue_type": "Exception",
				"origin": "Migrate",
				"source_table": values["source_table"],
				"source_id": values["source_id"],
			},
			["name", "status", "closed_as"],
			as_dict=True,
		)
		if existing:
			update = {
				"reason": reason,
				"error_text": error_text,
				"waits_for": waits_for,
				"run": ctx.run,
				"source_label": values["source_label"],
			}
			if existing.status == "Closed" and existing.closed_as == "Loaded":
				# It loaded once and fails again: open it again.
				update.update(
					{
						"status": "Open",
						"closed_as": None,
						"closed_by": None,
						"closed_on": None,
						"close_reason": None,
					}
				)
			frappe.db.set_value("Migration Issue", existing.name, update, update_modified=True)
			return existing.name
	doc = frappe.get_doc({"doctype": "Migration Issue", **values})
	doc.insert(ignore_permissions=True)
	return doc.name


def close_loaded(ctx, mapper, row):
	"""The row loaded, so its open exception closes as Loaded."""
	for name in frappe.get_all(
		"Migration Issue",
		filters={
			"source": ctx.source,
			"step_no": mapper.step,
			"entity": mapper.entity,
			"issue_type": "Exception",
			"status": "Open",
			"source_table": mapper.map_table(row),
			"source_id": mapper.key(row),
		},
		pluck="name",
	):
		frappe.db.set_value(
			"Migration Issue",
			name,
			{
				"status": "Closed",
				"closed_as": "Loaded",
				"closed_on": now_datetime(),
				"closed_by": frappe.session.user,
				"close_reason": _("Loaded by {0}").format(ctx.run),
			},
		)


def accept_loss(issue, reason):
	doc = frappe.get_doc("Migration Issue", issue)
	if doc.issue_type != "Exception" or doc.status != "Open":
		frappe.throw(_("Only an open exception can be closed as Accepted Loss"))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for accepting this loss"))
	doc.db_set(
		{
			"status": "Closed",
			"closed_as": "Accepted Loss",
			"closed_by": frappe.session.user,
			"closed_on": now_datetime(),
			"close_reason": reason.strip(),
		}
	)
	return doc.name


def open_exceptions(source, step_no):
	"""Open exceptions found by Migrate. Check findings are a preview and do not block acceptance."""
	return frappe.db.count(
		"Migration Issue",
		{
			"source": source,
			"step_no": step_no,
			"issue_type": "Exception",
			"status": "Open",
			"origin": "Migrate",
		},
	)
