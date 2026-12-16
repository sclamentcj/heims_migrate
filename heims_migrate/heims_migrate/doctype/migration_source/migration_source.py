# Copyright (c) 2026, HEIMS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from heims_migrate.engine import registry

CONNECTION_FIELDS = ("host", "port", "database", "db_user", "db_password")


class MigrationSource(Document):
	def autoname(self):
		# Naming runs before validate, so the code is normalised here as well; step names derive from it.
		self.client_code = (self.client_code or "").strip().upper()
		self.name = self.client_code

	def validate(self):
		self.client_code = (self.client_code or "").strip().upper()
		if not self.client_code.isalnum():
			frappe.throw(_("The college code may hold only letters and digits"))
		if not self.is_new() and any(self.has_value_changed(f) for f in CONNECTION_FIELDS):
			# A different database must be checked again before any step runs from it.
			self.status = "Not Checked"

	def after_insert(self):
		ensure_steps(self.name)


def ensure_steps(source):
	"""One Migration Step per step of the registry (SPEC-012 FR-1204). Safe to call again when steps are added."""
	for s in registry.STEPS:
		depends = ", ".join(str(d) for d in s["depends"])
		name = frappe.db.get_value("Migration Step", {"source": source, "step_no": s["no"]})
		if name:
			frappe.db.set_value(
				"Migration Step", name, {"title": s["title"], "depends_on": depends}, update_modified=False
			)
			continue
		frappe.get_doc(
			{
				"doctype": "Migration Step",
				"source": source,
				"step_no": s["no"],
				"title": s["title"],
				"depends_on": depends,
			}
		).insert(ignore_permissions=True)
