# Copyright (c) 2026, HEIMS and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class MigrationMap(Document):
	pass


def on_doctype_update():
	# One map row per HiGrade row (SPEC-012 FR-1207); the upsert in engine/mapmap.py relies on this key.
	frappe.db.add_unique(
		"Migration Map", ["source", "source_table", "source_id"], constraint_name="unique_source_row"
	)
	frappe.db.add_index("Migration Map", ["target_doctype", "target_name"])
	frappe.db.add_index("Migration Map", ["source", "step_no"])
