"""The Migration Map: one row per HiGrade row, naming the HEIMS record it became (SPEC-012 FR-1207, FR-1208)."""

import hashlib
import json

import frappe
from frappe.utils import now_datetime

TABLE = "tabMigration Map"


def fingerprint(values, version):
	payload = json.dumps({"v": version, "values": values}, sort_keys=True, default=str)
	return hashlib.sha1(payload.encode()).hexdigest()


def load(source, step_no):
	"""{(source_table, source_id): map row} for every row of a step."""
	rows = frappe.get_all(
		"Migration Map",
		filters={"source": source, "step_no": step_no},
		fields=[
			"name",
			"source_table",
			"source_id",
			"target_doctype",
			"target_name",
			"outcome",
			"fingerprint",
			"entity",
		],
	)
	return {(r.source_table, r.source_id): r for r in rows}


def targets(source, source_table):
	"""{source_id: target_name} of migrated rows of one table (used to resolve links between steps)."""
	return dict(
		frappe.get_all(
			"Migration Map",
			filters={"source": source, "source_table": source_table, "outcome": "Migrated"},
			fields=["source_id", "target_name"],
			as_list=True,
		)
	)


def upsert(
	source,
	step_no,
	entity,
	source_table,
	source_id,
	outcome,
	run,
	target_doctype=None,
	target_name=None,
	fp=None,
	version=None,
	defaults_used=None,
	keep_target=True,
):
	"""Write the row's outcome. This is the app's own bookkeeping table, so a single upsert statement is used for
	speed; HEIMS tables are never written this way. A failed or skipped re-run keeps the last good target unless
	`keep_target` is False, so a record that once loaded is not orphaned by a later failure."""
	now = now_datetime()
	user = frappe.session.user
	values = {
		"name": frappe.generate_hash(length=12),
		"creation": now,
		"modified": now,
		"owner": user,
		"modified_by": user,
		"docstatus": 0,
		"source": source,
		"step_no": step_no,
		"entity": entity,
		"source_table": source_table,
		"source_id": str(source_id),
		"outcome": outcome,
		"last_run": run,
		"target_doctype": target_doctype,
		"target_name": target_name,
		"fingerprint": fp,
		"mapping_version": version or 0,
		"defaults_used": "\n".join(defaults_used) if defaults_used else None,
	}
	columns = ", ".join(f"`{c}`" for c in values)
	placeholders = ", ".join(["%s"] * len(values))
	if target_name is None and keep_target:
		target_update = "`target_doctype` = `target_doctype`, `target_name` = `target_name`, `fingerprint` = `fingerprint`"
	else:
		target_update = "`target_doctype` = VALUES(`target_doctype`), `target_name` = VALUES(`target_name`), `fingerprint` = VALUES(`fingerprint`)"
	frappe.db.sql(
		f"""insert into `{TABLE}` ({columns}) values ({placeholders})
		on duplicate key update `modified` = VALUES(`modified`), `modified_by` = VALUES(`modified_by`),
			`step_no` = VALUES(`step_no`), `entity` = VALUES(`entity`), `outcome` = VALUES(`outcome`),
			`last_run` = VALUES(`last_run`), `mapping_version` = VALUES(`mapping_version`),
			`defaults_used` = VALUES(`defaults_used`), {target_update}""",
		tuple(values.values()),
	)
