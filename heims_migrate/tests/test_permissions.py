"""TC-1214: every migration method checks the role on the server (SPEC-012 §4, AC-1214).

Each call here is refused before it reads or writes anything, so the test is safe on a site that holds a real
migration. The test users are created inside the test transaction and rolled back with it.
"""

import frappe
from frappe.tests import IntegrationTestCase

from heims_migrate import api, page_api

NOBODY = "hm-test-nobody@example.com"
MANAGER = "hm-test-manager@example.com"


def _user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"send_welcome_email": 0,
				"user_type": "System User",
				"roles": [{"role": r} for r in roles],
			}
		).insert(ignore_permissions=True)


class TestPermissions(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		_user(NOBODY, ["Desk User"] if frappe.db.exists("Role", "Desk User") else [])
		_user(MANAGER, ["Migration Manager"])

	def tearDown(self):
		frappe.set_user("Administrator")

	def assert_refused(self, fn, *args, **kwargs):
		with self.assertRaises(frappe.PermissionError, msg=fn.__name__):
			fn(*args, **kwargs)

	def test_user_without_the_role_can_call_nothing(self):
		frappe.set_user(NOBODY)
		for fn, args in (
			(api.check_source, ("X",)),
			(api.step_state, ("X",)),
			(api.check_step, ("X",)),
			(api.migrate_step, ("X",)),
			(api.take_backup, ()),
			(api.cancel_run, ("X",)),
			(api.reconcile_step, ("X",)),
			(api.sample_step, ("X",)),
			(api.accept_step, ("X",)),
			(api.close_issue, ("X", "reason")),
			(api.close_issues, ('["X"]', "reason")),
			(api.export_settings, ("X",)),
			(api.import_settings, ("X", "{}")),
			(page_api.page_data, ()),
			(page_api.run_progress, ("X",)),
			(page_api.readiness, ("X", 1)),
			(page_api.issue_list, ("X",)),
			(page_api.reconciliation, ("X",)),
			(page_api.configuration, ("X",)),
			(page_api.save_configuration, ("X", "{}")),
		):
			self.assert_refused(fn, *args)

	def test_manager_without_system_manager_cannot_migrate_or_back_up(self):
		"""BD-1: Migrate writes HEIMS records as the operator, so it needs System Manager too."""
		frappe.set_user(MANAGER)
		self.assertNotIn("System Manager", frappe.get_roles())
		self.assert_refused(api.migrate_step, "X")
		self.assert_refused(api.take_backup)

	def test_manager_can_read_the_desk(self):
		frappe.set_user(MANAGER)
		data = page_api.page_data()
		self.assertTrue(data["can_manage"])
		self.assertFalse(data["can_migrate"])

	def test_migration_doctypes_are_closed_to_other_users(self):
		frappe.set_user(NOBODY)
		for doctype in (
			"Migration Source",
			"Migration Step",
			"Migration Run",
			"Migration Issue",
			"Migration Map",
		):
			self.assertFalse(frappe.has_permission(doctype, "read"), doctype)
