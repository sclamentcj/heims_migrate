# Copyright (c) 2026, HEIMS and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class MigrationStep(Document):
	def autoname(self):
		self.name = f"{self.source}-S{int(self.step_no):02d}"
