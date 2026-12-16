# Copyright (c) 2026, HEIMS and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class MigrationIssue(Document):
	pass


def on_doctype_update():
	frappe.db.add_index("Migration Issue", ["source", "step_no", "issue_type", "status"])
	frappe.db.add_index("Migration Issue", ["source_table", "source_id"])
