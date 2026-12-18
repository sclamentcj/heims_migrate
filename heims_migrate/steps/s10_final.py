"""Step 10: final statuses (SPEC-012 amendment A5, FR-1277 to FR-1281).

Steps 1 to 8 load everything open (Active terms, enrolments, batches, staff) so that each later step can attach its
records. Step 10 closes what HiGrade says is over, through HEIMS's own status actions and in HEIMS's order: term
courses, then activations, then terms, then years; enrolments, then batches; masters; former staff. Each mapper works
on records earlier steps created, so `match` adopts the record and `update` walks it to its final status.
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

from heims_migrate.engine import mapmap
from heims_migrate.engine.mapper import Fail, Mapper, Skip, text
from heims_migrate.steps.s4_staff import exit_date as wizard_exit_date
from heims_migrate.steps.s4_staff import former_staff_end_date
from heims_migrate.steps.s6_programme import COURSE
from heims_migrate.steps.s6_programme import VERSION as PROGRAMME_VERSION
from heims_migrate.steps.s7_student import BATCH_TABLE, ENROLMENT_TABLE, STUDENT, EnrolmentMapper, _plan_of
from heims_migrate.steps.s8_teaching import YTERM

SOURCE = {
	"hr_employee": ["exit_staff", "active", "staff_status"],
	"employee_life_log": ["employee_id", "end_date"],
	"wizard_employee_exit": ["employee_id", "exit_date"],
	"hr_department": ["parent_id", "active"],
	COURSE: ["active"],
	PROGRAMME_VERSION: ["active"],
	"academic_year": ["start_date", "end_date"],
	YTERM: ["start_date", "end_date"],
}

TERM_PATH = ["Planned", "Registration Open", "Teaching", "Examination", "Result Processing", "Closed"]
ACTIVATION_PATH = ["Planned", "Registration Open", "Active", "Exam Processing", "Completed", "Closed"]
YEAR_PATH = ["Planned", "Open", "In Progress", "Completed"]
# The exit reason of each final_outcome is one of the reasons step 1 loads from the settings (`exit_reasons`), named
# after the outcome: Completed, Discontinued, Dismissed, Did not return (OQ-1240).
EXIT_REASON_TABLE = "settings:exit_reason"
REASON = "Migrated from HiGrade"


def path_after(path, current, target):
	"""The statuses to pass through, in order, to go from `current` to `target` (empty when already there or past).
	Pure, so it is unit tested."""
	if current not in path or target not in path:
		raise ValueError(f"{current} or {target} is not on the path")
	start, end = path.index(current), path.index(target)
	return path[start + 1 : end + 1] if end > start else []


def _cached(ctx, key, build):
	key = ("s10", key)
	if key not in ctx.cache:
		ctx.cache[key] = build()
	return ctx.cache[key]


def _today():
	return getdate(nowdate())


def _past_terms(ctx):
	"""{HEIMS term: end date} of the terms that ended before today (OQ-1239)."""

	def build():
		return {
			t.name: getdate(t.end_date)
			for t in frappe.get_all("Academic Term", fields=["name", "end_date"], limit_page_length=0)
			if t.end_date and getdate(t.end_date) < _today()
		}

	return _cached(ctx, "past_terms", build)


def _current_terms(ctx):
	def build():
		today = _today()
		return [
			t.name
			for t in frappe.get_all(
				"Academic Term", fields=["name", "start_date", "end_date"], limit_page_length=0
			)
			if t.start_date and t.end_date and getdate(t.start_date) <= today <= getdate(t.end_date)
		]

	return _cached(ctx, "current_terms", build)


def _current_term_start(ctx):
	starts = [getdate(_term_start(ctx)[t]) for t in _current_terms(ctx) if _term_start(ctx).get(t)]
	return min(starts) if starts else None


def _term_start(ctx):
	return _cached(
		ctx,
		"term_start",
		lambda: dict(
			frappe.get_all("Academic Term", fields=["name", "start_date"], as_list=True, limit_page_length=0)
		),
	)


# ------------------------------------------------------------------ teaching (FR-1277)


class TermCourseFinal(Mapper):
	"""A past term course whose groups all have a Primary teacher completes with outcome Attempted (OQ-1236)."""

	step, order = 10, 10
	entity = "Term courses completed"
	source_table = "term_course:final"
	source = SOURCE
	target_doctype = "Term Course"

	def rows(self, ctx):
		past = _past_terms(ctx)
		names = set(mapmap.targets(ctx.source, "term_course").values())
		found = frappe.get_all(
			"Term Course",
			filters={"name": ["in", list(names) or ["-"]]},
			fields=["name", "academic_term"],
			limit_page_length=0,
		)
		start = _term_start(ctx)
		rows = [{"id": t.name, "term": t.academic_term} for t in found if t.academic_term in past]
		return sorted(rows, key=lambda r: (str(start.get(r["term"])), r["id"]))

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("Term course {0}").format(row["id"])

	def transform(self, ctx, row):
		from heims_core.heims_teaching.offering import unallocated_groups

		status = frappe.db.get_value("Term Course", row["id"], "status")
		if status != "Completed":
			missing = unallocated_groups(row["id"])
			if missing:
				raise Skip(
					_(
						"Unstaffed in HiGrade: {0} group(s) without one Primary teacher ({1}); left {2}, the activation "
						"completes its registrations"
					).format(len(missing), ", ".join(missing[:3]), status)
				)
		return {"status": "Completed", "outcome": "Attempted"}

	def match(self, ctx, row, values):
		return row["id"]

	def update(self, ctx, name, values):
		from heims_core.heims_teaching.offering import set_offering_status

		status = frappe.db.get_value("Term Course", name, "status")
		if status == "Completed":
			return False
		if status in ("Planned", "Open"):
			set_offering_status(name, "Running")
		set_offering_status(name, "Completed", values["outcome"])
		return True


class ActivationFinal(Mapper):
	"""A past activation goes Active -> Exam Processing -> Completed -> Closed; its term enrolments are dated the term's
	end, not today (OQ-1238)."""

	step, order = 10, 20
	entity = "Activations closed"
	source_table = "batch_term_activation:final"
	source = SOURCE
	target_doctype = "Academic Batch Term Activation"

	def rows(self, ctx):
		past = _past_terms(ctx)
		names = set(mapmap.targets(ctx.source, "batch_term_activation").values())
		found = frappe.get_all(
			"Academic Batch Term Activation",
			filters={"name": ["in", list(names) or ["-"]]},
			fields=["name", "academic_term"],
			limit_page_length=0,
		)
		start = _term_start(ctx)
		rows = [{"id": a.name, "term": a.academic_term} for a in found if a.academic_term in past]
		return sorted(rows, key=lambda r: (str(start.get(r["term"])), r["id"]))

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("Activation {0}").format(row["id"])

	def transform(self, ctx, row):
		return {"status": "Closed", "completed_on": _past_terms(ctx)[row["term"]]}

	def match(self, ctx, row, values):
		return row["id"]

	def update(self, ctx, name, values):
		from heims_core.heims_student.doctype.academic_batch_term_activation.academic_batch_term_activation import (
			set_activation_status,
		)

		changed = False
		for status in path_after(
			ACTIVATION_PATH, frappe.db.get_value(self.target_doctype, name, "status"), "Closed"
		):
			if status == "Closed":
				changed = _date_term_enrolments(name, values["completed_on"]) or changed
			set_activation_status(name, status)
			changed = True
		return _date_term_enrolments(name, values["completed_on"]) or changed


def _date_term_enrolments(activation, end):
	"""HEIMS stamps today when it completes a term enrolment; HiGrade's term ended earlier (OQ-1238)."""
	changed = False
	for te in frappe.get_all(
		"Term Enrolment",
		filters={"batch_term_activation": activation, "status": "Completed", "completed_on": ["!=", end]},
		pluck="name",
	):
		doc = frappe.get_doc("Term Enrolment", te)
		doc.completed_on = end
		doc.flags.system = True
		doc.save(ignore_permissions=True)
		changed = True
	return changed


class TermFinal(Mapper):
	"""A past term goes to Closed through every status; one never taught (still Planned) too."""

	step, order = 10, 30
	entity = "Terms closed"
	source_table = YTERM
	source = SOURCE
	target_doctype = "Academic Term"

	def map_table(self, row):
		return f"{YTERM}:final"

	def rows(self, ctx):
		return sorted(ctx.rows(YTERM), key=lambda t: (str(t.get("start_date") or ""), t["id"]))

	def transform(self, ctx, row):
		term = ctx.need(YTERM, row["id"], _("The term"))
		if term not in _past_terms(ctx):
			raise Skip(_("Not over yet: it stays as it is (OQ-1239)"))
		return {"term": term, "status": "Closed"}

	def match(self, ctx, row, values):
		return values["term"]

	def update(self, ctx, name, values):
		from heims_core.heims_calendar.doctype.academic_term.academic_term import set_term_status

		steps = path_after(TERM_PATH, frappe.db.get_value("Academic Term", name, "status"), "Closed")
		for status in steps:
			set_term_status(name, status, _("{0}: the term ended").format(REASON))
		return bool(steps)


class YearFinal(Mapper):
	"""A past year whose terms are all Closed becomes Completed, a year with no terms too (OQ-1243)."""

	step, order = 10, 40
	entity = "Years completed"
	source_table = "academic_year"
	source = SOURCE
	target_doctype = "Academic Year"

	def map_table(self, row):
		return "academic_year:final"

	def rows(self, ctx):
		return sorted(ctx.rows("academic_year"), key=lambda y: (str(y.get("start_date") or ""), y["id"]))

	def transform(self, ctx, row):
		year = ctx.need("academic_year", row["id"], _("The year"))
		end = frappe.db.get_value("Academic Year", year, "end_date")
		if not end or getdate(end) >= _today():
			raise Skip(_("Not over yet: HEIMS keeps its status"))
		return {"year": year, "status": "Completed"}

	def match(self, ctx, row, values):
		return values["year"]

	def update(self, ctx, name, values):
		from heims_core.heims_calendar.doctype.academic_year.academic_year import set_year_status

		open_terms = frappe.get_all(
			"Academic Term", {"academic_year": name, "status": ["!=", "Closed"]}, pluck="name"
		)
		if open_terms:
			raise Fail(_("Its terms are not all Closed: {0}").format(", ".join(open_terms)))
		steps = path_after(YEAR_PATH, frappe.db.get_value("Academic Year", name, "status"), "Completed")
		for status in steps:
			set_year_status(name, status, _("{0}: the year ended").format(REASON))
		return bool(steps)


# ------------------------------------------------------------------ students (FR-1278, FR-1279)


class EnrolmentFinal(Mapper):
	"""Each enrolment gets the status final_outcome gives, with HiGrade's exit date and a HEIMS exit reason."""

	step, order = 10, 50
	entity = "Enrolment statuses"
	source_table = STUDENT
	source = SOURCE
	target_doctype = "Programme Enrolment"

	def map_table(self, row):
		return f"{ENROLMENT_TABLE}:final"

	def label(self, row):
		return _("Enrolment of {0} #{1}").format(STUDENT, row["id"])

	def transform(self, ctx, row):
		before = len(ctx.defaults)
		status, reason, exit_on, cooked = EnrolmentMapper().final_outcome(ctx, row)
		# Step 7 already listed the defaults final_outcome works through (admission dates); do not list them twice.
		del ctx.defaults[before:]
		enrolment = ctx.need(ENROLMENT_TABLE, row["id"], _("The enrolment"))
		if status == "Active":
			return {"enrolment": enrolment, "status": "Active"}
		exit_on = getdate(exit_on)
		if exit_on > _today():
			# HiGrade gave no leaving date and the fallback, the year's end, is still to come: the student left
			# during the current term (some have a term enrolment in it).
			exit_on = _current_term_start(ctx) or exit_on
			ctx.used_default(
				_("Exit date {0}: no leaving date in HiGrade, left in the current term").format(exit_on)
			)
		history = _plan_of(ctx, row)["history"]
		last = text((history[-1] if history else {}).get("status")) or _("none")
		exit_reason = ctx.need(
			EXIT_REASON_TABLE, reason or status, _("Exit reason {0}").format(reason or status)
		)
		if cooked:
			ctx.used_default(
				_("{0} ({1}): HiGrade's last yearly status is {2}, not a final one").format(
					status, exit_reason, last
				)
			)
		category = frappe.db.get_value("Exit Reason", exit_reason, "category")
		if category != status:
			raise Fail(
				_("Exit reason {0} is for {1}, not {2}; correct it in the settings").format(
					exit_reason, category, status
				)
			)
		return {
			"enrolment": enrolment,
			"status": status,
			"exit_reason": exit_reason,
			"exit_date": exit_on,
			"status_reason": _("{0}: {1}").format(REASON, last),
		}

	def match(self, ctx, row, values):
		return values["enrolment"]

	def update(self, ctx, name, values):
		if values["status"] == "Active":
			return False
		doc = frappe.get_doc("Programme Enrolment", name)
		if (
			doc.status == values["status"]
			and doc.exit_reason == values["exit_reason"]
			and getdate(doc.exit_date) == values["exit_date"]
		):
			return False
		if doc.status != values["status"]:
			doc.status = values["status"]
			doc.status_reason = values["status_reason"]
		# Set before the save: HEIMS dates an exit with no date today.
		doc.exit_date = values["exit_date"]
		doc.exit_reason = values["exit_reason"]
		doc.save()
		return True


class BatchFinal(Mapper):
	"""A batch with no Active or On Leave enrolment left becomes Completed (OQ-1245)."""

	step, order = 10, 60
	entity = "Batches completed"
	source_table = BATCH_TABLE
	source = SOURCE
	target_doctype = "Academic Batch"

	def map_table(self, row):
		return f"{BATCH_TABLE}:final"

	def rows(self, ctx):
		return [{"id": k, "batch": v} for k, v in sorted(mapmap.targets(ctx.source, BATCH_TABLE).items())]

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("Batch {0}").format(row["batch"])

	def transform(self, ctx, row):
		if ctx.mode == "Check":
			# The enrolments are still Active during Check; their final status comes from final_outcome.
			return {"batch": row["batch"], "status": "Completed or Active"}
		live = frappe.db.exists(
			"Programme Enrolment", {"academic_batch": row["batch"], "status": ["in", ["Active", "On Leave"]]}
		)
		if live:
			raise Skip(_("Students still enrolled: it stays Active"))
		return {"batch": row["batch"], "status": "Completed"}

	def match(self, ctx, row, values):
		return values["batch"]

	def update(self, ctx, name, values):
		doc = frappe.get_doc("Academic Batch", name)
		if doc.status != "Active":
			return False
		doc.status = "Completed"
		doc.save()
		return True


# ------------------------------------------------------------------ masters (FR-1280)


class CourseFinal(Mapper):
	"""A course HiGrade marks inactive becomes Inactive (OQ-1244), unless another HiGrade course that step 6 loaded into
	the same HEIMS course is still active: then it stays (or is put back) Active."""

	step, order = 10, 70
	entity = "Courses made inactive"
	source_table = COURSE
	source = SOURCE
	target_doctype = "Course"

	def map_table(self, row):
		return f"{COURSE}:final"

	def rows(self, ctx):
		return [r for r in ctx.rows(COURSE) if not r.get("active")]

	def transform(self, ctx, row):
		course = ctx.target(COURSE, row["id"])
		if not course:
			raise Skip(_("Not loaded in step 6"))
		if course in _live_courses(ctx):
			return {"course": course, "status": "Active"}
		return {"course": course, "status": "Inactive"}

	def match(self, ctx, row, values):
		return values["course"]

	def update(self, ctx, name, values):
		doc = frappe.get_doc("Course", name)
		if doc.status == values["status"] or doc.status == "Retired":
			return False
		doc.status = values["status"]
		doc.save()
		return True


def _live_courses(ctx):
	"""HEIMS courses that hold at least one active HiGrade course (step 6 loads duplicates into one course)."""

	def build():
		active = {str(r["id"]) for r in ctx.rows(COURSE) if r.get("active")}
		return {t for s, t in mapmap.targets(ctx.source, COURSE).items() if s in active}

	return _cached(ctx, "live_courses", build)


class DepartmentFinal(Mapper):
	"""An inactive HiGrade department is deactivated through HEIMS's unit action; children first."""

	step, order = 10, 80
	entity = "Departments disabled"
	source_table = "hr_department"
	source = SOURCE
	target_doctype = "Unit"

	def map_table(self, row):
		return "hr_department:final"

	def rows(self, ctx):
		rows = {r["id"]: r for r in ctx.rows("hr_department")}

		def depth(r, seen=()):
			parent = rows.get(r.get("parent_id"))
			return 0 if not parent or parent["id"] in seen else 1 + depth(parent, (*seen, r["id"]))

		return sorted((r for r in rows.values() if not r.get("active")), key=lambda r: (-depth(r), r["id"]))

	def transform(self, ctx, row):
		return {"unit": ctx.need("hr_department", row["id"], _("The department")), "active": 0}

	def match(self, ctx, row, values):
		return values["unit"]

	def update(self, ctx, name, values):
		from heims_core.heims_structure.units import set_unit_active

		if not cint(frappe.db.get_value("Unit", name, "is_active")):
			return False
		set_unit_active(name, 0, _("{0}: inactive in HiGrade").format(REASON))
		return True


class VersionFinal(Mapper):
	"""An inactive HiGrade version that HEIMS holds Active is Retired; Draft versions stay Draft."""

	step, order = 10, 90
	entity = "Versions retired"
	source_table = PROGRAMME_VERSION
	source = SOURCE
	target_doctype = "Programme Version"

	def map_table(self, row):
		return f"{PROGRAMME_VERSION}:final"

	def rows(self, ctx):
		return [r for r in ctx.rows(PROGRAMME_VERSION) if not r.get("active")]

	def transform(self, ctx, row):
		version = ctx.need(PROGRAMME_VERSION, row["id"], _("The version"))
		status = frappe.db.get_value("Programme Version", version, "status")
		if status in ("Draft", "Approved"):
			raise Skip(_("{0}: it stays {0}").format(status))
		return {"version": version, "status": "Retired"}

	def match(self, ctx, row, values):
		return values["version"]

	def update(self, ctx, name, values):
		from heims_core.heims_programme.doctype.programme_version.programme_version import transition_version

		if frappe.db.get_value("Programme Version", name, "status") != "Active":
			return False
		transition_version(name, "Retired", _("{0}: inactive in HiGrade").format(REASON))
		return True


# ------------------------------------------------------------------ former staff (FR-1281)


def relieving_date(ctx, employee_id, joined):
	"""(date, default text or None): the latest life-log end date, else the exit wizard's, else the setting."""
	ends = [
		getdate(r["end_date"])
		for r in ctx.index("employee_life_log", "employee_id").get(employee_id, [])
		if r.get("end_date")
	]
	if ends:
		date, note = max(ends), None
	elif wizard_exit_date(ctx, employee_id):
		date, note = (
			getdate(wizard_exit_date(ctx, employee_id)),
			_("Relieving date from HiGrade's exit wizard"),
		)
	else:
		date = former_staff_end_date(ctx)
		note = _("Relieving date {0}: no exit date in HiGrade").format(date)
	if joined and date < getdate(joined):
		return getdate(joined), _("Relieving date {0} is before joining; the joining date used").format(date)
	return date, note


class _FormerStaff(Mapper):
	source_table = "hr_employee"
	source = SOURCE

	def rows(self, ctx):
		return [r for r in ctx.rows("hr_employee") if r.get("exit_staff")]

	def _employee(self, ctx, row):
		employee = ctx.target("hr_employee", row["id"])
		if not employee:
			raise Skip(_("Not migrated in step 4"))
		current = _current_terms(ctx)
		if current and frappe.db.exists(
			"Teaching Assignment",
			{"employee": employee, "academic_term": ["in", current], "status": "Active"},
		):
			raise Skip(_("Marked exited in HiGrade but teaching in the current term: stays Active (OQ-1241)"))
		return employee


class FacultyProfileFinal(_FormerStaff):
	"""The Faculty Profile of a former staff member is made inactive, before the Employee leaves."""

	step, order = 10, 100
	entity = "Faculty profiles made inactive"
	target_doctype = "Faculty Profile"

	def map_table(self, row):
		return "hr_employee:faculty:final"

	def rows(self, ctx):
		profiles = set(mapmap.targets(ctx.source, "hr_employee:faculty"))
		return [r for r in super().rows(ctx) if str(r["id"]) in profiles]

	def transform(self, ctx, row):
		employee = self._employee(ctx, row)
		return {
			"profile": ctx.need("hr_employee:faculty", row["id"], _("The Faculty Profile")),
			"employee": employee,
			"is_active": 0,
		}

	def match(self, ctx, row, values):
		return values["profile"]

	def update(self, ctx, name, values):
		doc = frappe.get_doc("Faculty Profile", name)
		if not cint(doc.is_active):
			return False
		if frappe.db.get_value("Employee", doc.employee, "status") != "Active":
			# HEIMS saves a profile only while its Employee is Active; a re-run after the Employee left.
			frappe.db.set_value("Faculty Profile", name, "is_active", 0)
			return True
		doc.is_active = 0
		doc.save()
		return True


class EmployeeFinal(_FormerStaff):
	"""A former staff member becomes Left, with HiGrade's exit date as the relieving date (OQ-1241)."""

	step, order = 10, 110
	entity = "Former staff relieved"
	target_doctype = "Employee"

	def map_table(self, row):
		return "hr_employee:final"

	def transform(self, ctx, row):
		employee = self._employee(ctx, row)
		joined = frappe.db.get_value("Employee", employee, "date_of_joining")
		date, note = relieving_date(ctx, row["id"], joined)
		if note:
			ctx.used_default(note)
		return {"employee": employee, "status": "Left", "relieving_date": date}

	def match(self, ctx, row, values):
		return values["employee"]

	def update(self, ctx, name, values):
		doc = frappe.get_doc("Employee", name)
		if doc.status == "Left" and getdate(doc.relieving_date) == values["relieving_date"]:
			return False
		doc.relieving_date = values["relieving_date"]
		doc.status = "Left"
		doc.save()
		return True


MAPPERS = [
	TermCourseFinal,
	ActivationFinal,
	TermFinal,
	YearFinal,
	EnrolmentFinal,
	BatchFinal,
	CourseFinal,
	DepartmentFinal,
	VersionFinal,
	FacultyProfileFinal,
	EmployeeFinal,
]
