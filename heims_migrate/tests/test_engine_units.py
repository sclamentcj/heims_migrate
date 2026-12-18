"""Unit tests for the engine parts that need neither HiGrade nor HEIMS data (TASK-1213)."""

from frappe.tests import UnitTestCase

from heims_migrate.engine import mapmap, registry
from heims_migrate.engine.mapper import make_code, topological
from heims_migrate.engine.settings import Settings, defaults, norm


class TestSettings(UnitTestCase):
	def setUp(self):
		values, maps = defaults()
		rules = [
			{"step": 3, "source_table": "hr_department", "field": "name", "value": "Old Dept", "reason": ""}
		]
		self.s = Settings(values, maps, rules)

	def test_norm_ignores_case_and_spaces(self):
		self.assertEqual(norm("  Computer   Science "), "computer science")
		self.assertEqual(norm(None), "")

	def test_map_hit_fallback_and_miss(self):
		self.assertEqual(self.s.map("faculty_type", "FT"), ("Permanent", False))
		self.assertEqual(self.s.map("faculty_type", "something new"), ("Permanent", True))
		self.assertEqual(self.s.map("no_such_map", "x"), (None, False))

	def test_skip_rule_matches_its_step_only(self):
		row = {"name": "old  dept"}
		self.assertTrue(self.s.skip_reason(3, "hr_department", row))
		self.assertIsNone(self.s.skip_reason(4, "hr_department", row))
		self.assertIsNone(self.s.skip_reason(3, "hr_department", {"name": "Physics"}))


class TestCodes(UnitTestCase):
	def test_code_is_clean_short_and_unique(self):
		taken = set()
		self.assertEqual(make_code("cs-01", "Computer Science", taken), "CS01")
		self.assertEqual(make_code("CS01", "Other", taken), "CS012")
		self.assertEqual(make_code("", "Department of Physics", taken), "DOP")
		long = make_code("ABCDEFGHIJKL", "x", taken)
		self.assertEqual(len(long), 10)
		self.assertLessEqual(len(make_code("ABCDEFGHIJKL", "x", taken)), 10)


class TestTopological(UnitTestCase):
	def test_parents_come_first_and_cycles_are_marked(self):
		rows = [
			{"id": 3, "parent_id": 2},
			{"id": 2, "parent_id": 1},
			{"id": 1, "parent_id": None},
			{"id": 5, "parent_id": 6},
			{"id": 6, "parent_id": 5},
		]
		order = [r["id"] for r in topological(rows)]
		self.assertLess(order.index(1), order.index(2))
		self.assertLess(order.index(2), order.index(3))
		self.assertTrue(any(r.get("_cycle") for r in rows if r["id"] in (5, 6)))


class TestFingerprint(UnitTestCase):
	def test_stable_and_version_sensitive(self):
		a = mapmap.fingerprint({"b": 1, "a": 2}, 1)
		self.assertEqual(a, mapmap.fingerprint({"a": 2, "b": 1}, 1))
		self.assertNotEqual(a, mapmap.fingerprint({"a": 2, "b": 1}, 2))


class TestRegistry(UnitTestCase):
	def test_dependencies_point_backwards(self):
		for s in registry.STEPS:
			self.assertTrue(all(d < s["no"] for d in s["depends"]), s["no"])
		self.assertEqual([s["no"] for s in registry.STEPS], list(range(11)))


class TestMergeChecks(UnitTestCase):
	"""Check and Migrate must report the same defaults for a row (found on the pilot, step 3)."""

	def test_defaults_join_once_and_other_findings_are_returned(self):
		from types import SimpleNamespace

		from heims_migrate.engine.runner import _merge_checks

		class M:
			def checks(self, ctx, row):
				return [
					("Default", "No code: one is made from the name"),
					("Default", "Inactive in HiGrade"),
					("Exception", "Date of birth is missing"),
				]

		ctx = SimpleNamespace(defaults=["No code: one is made from the name"])
		others = _merge_checks(ctx, M(), {})
		self.assertEqual(ctx.defaults, ["No code: one is made from the name", "Inactive in HiGrade"])
		self.assertEqual(others, [("Exception", "Date of birth is missing")])


class TestCalendar(UnitTestCase):
	"""Step 5 rules (SPEC-012 A1: FR-1240, FR-1242)."""

	def _ctx(self, years, terms):
		from types import SimpleNamespace

		tables = {
			"academic_year": {y["id"]: y for y in years},
			"academic_year_term": {t["id"]: t for t in terms},
		}
		ctx = SimpleNamespace(cache={})
		ctx.rows = lambda name: list(tables[name].values())

		def index(name, field):
			out = {}
			for r in tables[name].values():
				out.setdefault(r.get(field), []).append(r)
			return out

		ctx.index = index
		return ctx

	def test_year_code_follows_heims(self):
		from heims_migrate.steps.s5_calendar import year_code

		self.assertEqual(year_code("2026-2027"), "2026-27")
		self.assertEqual(year_code(" 2011 - 2012 "), "2011-12")
		self.assertEqual(year_code("Special 2020"), "Special 2020")

	def test_year_widens_to_its_term_but_not_into_the_next_year(self):
		from heims_migrate.steps.s5_calendar import year_bounds

		years = [
			{"id": 1, "start_date": "2022-07-18", "end_date": "2023-06-16"},
			{"id": 2, "start_date": "2023-06-19", "end_date": "2024-05-31"},
		]
		terms = [
			{"id": 10, "academic_year_id": 1, "start_date": "2023-01-04", "end_date": "2023-06-18"},
			{"id": 20, "academic_year_id": 2, "start_date": "2023-12-01", "end_date": "2024-06-30"},
		]
		ctx = self._ctx(years, terms)
		_start, end, widened = year_bounds(ctx, years[0])
		self.assertEqual(str(end), "2023-06-18")
		self.assertTrue(widened)
		# The last year has no next year, so it widens too; a term reaching into the next year would not.
		years.append({"id": 3, "start_date": "2024-06-15", "end_date": "2025-05-31"})
		ctx = self._ctx(years, terms)
		_s, end2, widened2 = year_bounds(ctx, years[1])
		self.assertEqual(str(end2), "2024-05-31")
		self.assertFalse(widened2)


class TestProgramme(UnitTestCase):
	def test_year_of_reads_four_digits(self):
		from heims_migrate.steps.s6_programme import year_of

		self.assertEqual(year_of("2020"), 2020)
		self.assertEqual(year_of("2020-21"), 2020)
		self.assertIsNone(year_of(None))
		self.assertIsNone(year_of("0"))

	def test_repeated_version_code_goes_to_the_active_row_first(self):
		from heims_migrate.steps.s6_programme import version_codes

		rows = [
			{"id": 1, "programme_id": 18, "programme_version": "v5", "active": False},
			{"id": 2, "programme_id": 18, "programme_version": "V5", "active": True},
			{"id": 3, "programme_id": 19, "programme_version": "V5", "active": False},
		]
		self.assertEqual(version_codes(rows), {2: "V5", 1: "V5-2", 3: "V5"})

	def test_courses_merge_by_code_and_name_and_split_by_name(self):
		from heims_migrate.steps.s6_programme import course_groups

		rows = [
			{"id": 1, "course_code": "ca1", "name": "Accounts", "active": False},
			{"id": 2, "course_code": "CA1", "name": " accounts ", "active": True},
			{"id": 3, "course_code": "CA1", "name": "Auditing", "active": True},
			{"id": 4, "course_code": None, "name": "No code", "active": True},
		]
		canonical, codes = course_groups(rows, in_curriculum={1})
		# Row 1 is in a curriculum, so it is the course even though it is inactive.
		self.assertEqual(canonical, {1: 1, 2: 1, 3: 3})
		self.assertEqual(codes, {1: "CA1", 3: "CA1-2"})


class TestStudent(UnitTestCase):
	def test_version_is_the_latest_started_by_the_batch_year(self):
		from heims_migrate.steps.s7_student import pick_version

		versions = [(2012, 1), (2017, 2), (2020, 3)]
		self.assertEqual(pick_version(versions, 2019), 2)
		self.assertEqual(pick_version(versions, 2020), 3)
		self.assertEqual(pick_version(versions, 2010), 1)
		self.assertIsNone(pick_version([], 2020))

	def test_batch_code_suffix_only_for_the_smaller_version(self):
		from heims_migrate.steps.s7_student import batch_codes

		codes = batch_codes({("CA", 2020): {5: 3, 6: 111}, ("CO", 2024): {9: 70}}, lambda vid: f"V{vid}")
		self.assertEqual(codes, {(6, 2020): "CA-2020", (5, 2020): "CA-2020-V5", (9, 2024): "CO-2024"})

	def test_enrolment_status_from_the_last_year(self):
		from heims_migrate.steps.s7_student import enrolment_status

		self.assertEqual(enrolment_status("inprogress", True, False), ("Active", None, False))
		self.assertEqual(
			enrolment_status("inprogress", False, False), ("Discontinued", "Did not return", True)
		)
		self.assertEqual(enrolment_status("completed", False, True), ("Completed", None, False))
		self.assertEqual(
			enrolment_status("completed", False, False), ("Discontinued", "Did not return", True)
		)
		self.assertEqual(enrolment_status("absent", False, False), ("Discontinued", "Did not return", False))
		self.assertEqual(enrolment_status("dismissed", False, False), ("Dismissed", "Dismissed", False))


class TestTeaching(UnitTestCase):
	def test_semester_level_from_year_and_term(self):
		from heims_migrate.steps.s8_teaching import semester_level

		self.assertEqual(semester_level(1, "ODD"), 1)
		self.assertEqual(semester_level(1, "EVEN"), 2)
		self.assertEqual(semester_level("3", "even"), 6)
		self.assertEqual(semester_level(2, "EVEN", annual=True), 2)
		self.assertIsNone(semester_level(None, "ODD"))

	def test_majority_breaks_ties_the_same_way(self):
		from heims_migrate.steps.s8_teaching import majority

		self.assertEqual(majority([3, 3, 4]), 3)
		self.assertEqual(majority(["B", "A", "B", "A"]), "A")
		self.assertIsNone(majority([None]))

	def test_shared_hours_add_up_to_the_group(self):
		from heims_migrate.steps.s8_teaching import share_hours

		self.assertEqual(share_hours([4, 4], 4), [2.0, 2.0])
		parts = share_hours([1, 1, 1], 5)
		self.assertAlmostEqual(sum(parts), 5)
		self.assertEqual(share_hours([0, 6], 6), [0.86, 5.14])

	def test_coordinator_handovers_do_not_overlap(self):
		from frappe.utils import getdate

		from heims_migrate.steps.s8_teaching import coordinator_periods

		rows = [
			{"id": 52, "staff_id": 1, "start_date": "2023-07-03", "end_date": "2024-06-18"},
			{"id": 75, "staff_id": 1, "start_date": "2024-06-01", "end_date": "2025-04-30"},
			{"id": 169, "staff_id": 2, "start_date": "2026-06-01", "end_date": None},
			{"id": 160, "staff_id": 2, "start_date": "2026-08-04", "end_date": "2026-08-11"},
		]
		out = coordinator_periods(rows)
		self.assertEqual(out[52], (getdate("2023-07-03"), getdate("2024-05-31"), "trimmed"))
		self.assertEqual(out[75], (getdate("2024-06-01"), getdate("2025-04-30"), None))
		self.assertEqual(out[169], (getdate("2026-06-01"), None, None))
		self.assertEqual(out[160][2], "inside")


class TestWorkload(UnitTestCase):
	def test_explain_lists_every_cause(self):
		from heims_migrate.steps.s9_workload import explain

		lines = [
			{"id": 1, "hrs": 6},
			{"id": 2, "hrs": 4},
			{"id": 3, "hrs": 3},
			{"id": 4, "hrs": 2},
			{"id": 5, "hrs": 0},
		]
		loaded = {
			1: ("Migrated", "Active", 5),  # capped at the course's 5 hours
			2: ("Migrated", "Ended", 4),  # inactive in HiGrade
			3: ("Skipped", None, 0),  # repeated line
			5: ("Migrated", "Active", 3),  # blank in HiGrade, the group's 3 hours
		}
		higrade, taken, causes = explain(lines, loaded)
		self.assertEqual((higrade, taken), (15, 8))
		self.assertEqual(sorted(causes.values()), [1, 2, 3, 3, 4])
		self.assertEqual(higrade - taken, sum(causes.values()) - 2 * 3)

	def test_explain_no_difference(self):
		from heims_migrate.steps.s9_workload import explain

		self.assertEqual(explain([{"id": 1, "hrs": 4}], {1: ("Migrated", "Approved", 4)}), (4, 4, {}))


class TestFinalStatuses(UnitTestCase):
	def test_path_walks_every_status(self):
		from heims_migrate.steps.s10_final import TERM_PATH, YEAR_PATH, path_after

		self.assertEqual(
			path_after(TERM_PATH, "Teaching", "Closed"), ["Examination", "Result Processing", "Closed"]
		)
		self.assertEqual(path_after(TERM_PATH, "Planned", "Closed"), TERM_PATH[1:])
		self.assertEqual(path_after(YEAR_PATH, "Open", "Completed"), ["In Progress", "Completed"])

	def test_path_is_empty_when_there_or_past(self):
		from heims_migrate.steps.s10_final import TERM_PATH, path_after

		self.assertEqual(path_after(TERM_PATH, "Closed", "Closed"), [])
		self.assertEqual(path_after(TERM_PATH, "Closed", "Examination"), [])
		with self.assertRaises(ValueError):
			path_after(TERM_PATH, "Cancelled", "Closed")

	def test_every_outcome_has_an_exit_reason(self):
		from heims_migrate.engine.settings import defaults
		from heims_migrate.steps.s7_student import EXIT

		reasons = defaults()[1]["exit_reasons"]
		for status, reason in EXIT.values():
			self.assertEqual(reasons.get(reason), status)
		self.assertEqual(reasons.get("Completed"), "Completed")
