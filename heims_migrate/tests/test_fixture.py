"""Integration tests against the fixture database hgp13_mini (TASK-1213; TC-1201 to TC-1203).

They need the fixture loaded with its two accounts (docs/test-plan.md, "Fixture") and the password in
HEIMS_MIGRATE_PG_PASSWORD; without it they are skipped. Check runs commit their run records, so every test removes
the Source it made, with its steps, runs, issues and map rows. Run them on a scratch site only.
"""

import os
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from heims_migrate.engine import checks, guards, registry, runner

ENV = os.environ.get
PASSWORD = ENV("HEIMS_MIGRATE_PG_PASSWORD")
READER = ENV("HEIMS_MIGRATE_PG_READER", "hgmini_ro")
WRITER = ENV("HEIMS_MIGRATE_PG_WRITER", "hgmini_rw")
# HEIMS records steps 1 to 4 create; a Check must leave every count as it was (AC-1203).
TARGETS = (
	"Country",
	"State",
	"District",
	"City",
	"Community",
	"Designation",
	"Company",
	"Campus",
	"Unit",
	"Unit Category",
	"Group",
	"Group Category",
	"Department",
	"Employee",
	"Faculty Profile",
	"Department Head Appointment",
	"Institution Head Appointment",
	"Exit Reason",
)


def _skip_without_fixture(cls):
	if not PASSWORD:
		return __import__("unittest").skip("HEIMS_MIGRATE_PG_PASSWORD is not set: load the fixture first")(
			cls
		)
	return cls


@_skip_without_fixture
class TestFixtureSource(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		if guards.busy_problem():
			self.skipTest("Another migration run is in progress on this site")
		self.sources = []

	def tearDown(self):
		for source in self.sources:
			for doctype in ("Migration Issue", "Migration Map", "Migration Run", "Migration Step"):
				frappe.db.delete(doctype, {"source": source})
			frappe.delete_doc("Migration Source", source, force=True, ignore_permissions=True)
		frappe.db.commit()
		super().tearDown()

	def source(self, user):
		doc = frappe.get_doc(
			{
				"doctype": "Migration Source",
				"client_code": "FIX" + frappe.generate_hash(length=6).upper(),
				"host": ENV("HEIMS_MIGRATE_PG_HOST", "localhost"),
				"port": int(ENV("HEIMS_MIGRATE_PG_PORT", "5000")),
				"database": ENV("HEIMS_MIGRATE_PG_DB", "hgp13_mini"),
				"db_user": user,
				"db_password": PASSWORD,
			}
		).insert(ignore_permissions=True)
		frappe.db.commit()
		self.sources.append(doc.name)
		return doc

	def step(self, source, no):
		return frappe.get_doc("Migration Step", {"source": source, "step_no": no})

	def test_reader_is_ready(self):
		src = self.source(READER)
		result = checks.check_source(src.name)
		self.assertEqual(result["status"], "Ready", result["report"])
		self.assertIn("The account can only read", result["report"])
		self.assertIn("13.0.1.0.0", result["report"])

	def test_writer_is_refused_and_no_step_runs(self):
		"""TC-1201 / AC-1201."""
		src = self.source(WRITER)
		result = checks.check_source(src.name)
		self.assertEqual(result["status"], "Not Ready")
		self.assertIn("Refused", result["report"])
		for no in range(1, 11):
			step = self.step(src.name, no)
			self.assertEqual(guards.check_problem(step), "Run Check Source first: the source is not Ready")
			self.assertIsNotNone(guards.migrate_problem(step))

	def test_missing_column_is_listed_and_step_3_refused(self):
		"""TC-1202 / AC-1202: step 3 reads a column the source lacks."""
		src = self.source(READER)
		real = registry.layout

		def layout(steps=None):
			out = real(steps)
			out["hr_department"] = [*out["hr_department"], "missing_in_fixture"]
			return out

		with patch.object(registry, "layout", layout):
			result = checks.check_source(src.name)
		self.assertEqual(result["status"], "Not Ready")
		self.assertIn("hr_department: missing_in_fixture", result["report"])
		step = self.step(src.name, 3)
		self.assertEqual(guards.check_problem(step), "Run Check Source first: the source is not Ready")
		self.assertEqual(guards.migrate_problem(step), "Run Check Source first: the source is not Ready")

	def test_check_writes_nothing_in_heims(self):
		"""TC-1203 / AC-1203: Check of steps 1 to 4 on the fixture changes no HEIMS record."""
		src = self.source(READER)
		self.assertEqual(checks.check_source(src.name)["status"], "Ready")
		frappe.db.commit()
		targets = [d for d in TARGETS if frappe.db.exists("DocType", d)]
		before = {d: frappe.db.count(d) for d in targets}
		for no in (1, 2, 3, 4):
			with patch.object(frappe, "enqueue", return_value=None):
				run = runner.start(self.step(src.name, no).name, "Check")
			frappe.db.commit()
			runner.execute(run)
			status, summary, error = frappe.db.get_value("Migration Run", run, ["status", "summary", "error"])
			self.assertEqual(status, "Completed", error)
			self.assertTrue(summary)
		self.assertEqual({d: frappe.db.count(d) for d in targets}, before)

	def test_check_lists_the_fixture_defects(self):
		"""The deliberate defects surface in Check of steps 1 and 3 (docs/test-plan.md, "Fixture")."""
		src = self.source(READER)
		checks.check_source(src.name)
		frappe.db.commit()
		for no in (1, 3):
			with patch.object(frappe, "enqueue", return_value=None):
				run = runner.start(self.step(src.name, no).name, "Check")
			frappe.db.commit()
			runner.execute(run)
		reasons = frappe.get_all(
			"Migration Issue",
			{"source": src.name, "issue_type": "Exception"},
			["source_table", "source_id", "reason"],
		)
		ids = {(r.source_table, r.source_id) for r in reasons}
		self.assertIn(("res_district", "3"), ids, reasons)  # no state
		self.assertTrue({("hr_department", "7"), ("hr_department", "8")} & ids, reasons)  # parent cycle
