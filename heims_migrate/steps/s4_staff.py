"""Step 4: minimal staff record, faculty profiles, heads, principal and group members (SPEC-012 FR-1230 to FR-1234).

Every employee is loaded Active, so that past appointments, memberships and (in step 8) teaching can be recorded
under HEIMS's own rules; step 10 sets former staff to Left (INT-012 BR-1211, BR-1220). No status is flipped here.
"""

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate, validate_email_address, validate_phone_number

from heims_migrate.engine.mapper import Fail, Mapper, text
from heims_migrate.engine.settings import norm

EMPLOYEE = {
	"hr_employee": [
		"name",
		"last_name",
		"middle_name",
		"gender",
		"birthday",
		"department_id",
		"job_title",
		"job_id",
		"active",
		"staff_status",
		"work_email",
		"mobile_phone",
		"acronym",
		"is_teaching_staff",
		"staff_job_type",
		"job_type",
	],
	"employee_life_log": ["employee_id", "start_date", "end_date", "deignation_id"],
	"wizard_employee_exit": ["employee_id", "exit_date"],
	"academic_year": ["start_date"],
}


def _first_year_start(ctx):
	if "first_year" not in ctx.cache:
		starts = [r["start_date"] for r in ctx.rows("academic_year") if r.get("start_date")]
		ctx.cache["first_year"] = min(starts) if starts else None
	return ctx.cache["first_year"]


def is_former(ctx, employee_id):
	row = ctx.row("hr_employee", employee_id) or {}
	return not (row.get("active") and (row.get("staff_status") or "active") == "active")


def exit_date(ctx, employee_id):
	"""The latest exit date HiGrade holds for the employee, from the exit wizard or the staff history."""
	if "exit_dates" not in ctx.cache:
		dates = {}
		for r in ctx.rows("wizard_employee_exit"):
			if r.get("exit_date") and r.get("employee_id"):
				dates[r["employee_id"]] = max(dates.get(r["employee_id"], r["exit_date"]), r["exit_date"])
		ctx.cache["exit_dates"] = dates
	return ctx.cache["exit_dates"].get(employee_id)


def former_staff_end_date(ctx):
	"""End date for open records of staff who left without an exit date (SR-1203): the setting, or the day before the
	first Migrate of step 4, which is then saved on the Source so a re-run does not move it."""
	configured = ctx.settings.get("former_staff_end_date")
	if configured:
		return getdate(configured)
	value = getdate(add_days(nowdate(), -1))
	if ctx.mode == "Migrate":
		frappe.db.set_value("Migration Source", ctx.source, "former_staff_end_date", value)
		ctx.settings.values["former_staff_end_date"] = str(value)
	return value


def employee_of(ctx, employee_id, what):
	if not employee_id:
		raise Fail(_("No {0}").format(what))
	return ctx.need("hr_employee", employee_id, what)


def end_for_former(ctx, employee_id, from_date, to_date):
	"""An open record of someone who has left ends on their exit date, or the set date (SR-1203)."""
	if to_date or not is_former(ctx, employee_id):
		return to_date
	end = exit_date(ctx, employee_id)
	if end:
		ctx.used_default(_("Open record of a former staff member ended on the exit date {0}").format(end))
	else:
		end = former_staff_end_date(ctx)
		ctx.used_default(
			_("Open record of a former staff member ended on {0} (no exit date in HiGrade)").format(end)
		)
	if from_date and getdate(end) < getdate(from_date):
		end = from_date
	return end


def _unit_department(ctx, hr_department_id):
	"""(Department, is_academic) of a migrated HiGrade department."""
	unit = ctx.need("hr_department", hr_department_id, _("Its department"))
	if unit.startswith("(new "):
		# Check before step 3 is migrated: the unit will exist; assume it is fine.
		return unit, 1
	values = frappe.db.get_value("Unit", unit, ["department", "is_academic"], as_dict=True)
	return (values.department, values.is_academic) if values else (None, 0)


# ------------------------------------------------------------------ employees


class EmployeeMapper(Mapper):
	step, order = 4, 10
	entity = "Employees"
	source_table = "hr_employee"
	source = EMPLOYEE
	target_doctype = "Employee"
	# Status is not owned: step 10 sets it, and a re-run of step 4 must not undo that.
	owned_fields = (
		"first_name",
		"middle_name",
		"last_name",
		"gender",
		"date_of_birth",
		"date_of_joining",
		"department",
		"designation",
		"employee_number",
		"cell_number",
		"company_email",
	)
	sample_fields = (
		("Name", "name", "employee_name"),
		("Staff code", "acronym", "employee_number"),
		("Date of birth", "birthday", "date_of_birth"),
	)

	def label(self, row):
		return f"hr_employee #{row['id']} (staff code {row.get('acronym') or '-'})"

	def checks(self, ctx, row):
		out = []
		if not row.get("birthday"):
			out.append(("Exception", _("Date of birth is missing (HRMS requires it)")))
		if not row.get("gender"):
			out.append(("Exception", _("Gender is missing")))
		return out

	def _joining(self, ctx, row):
		starts = [
			r["start_date"]
			for r in ctx.index("employee_life_log", "employee_id").get(row["id"], [])
			if r.get("start_date")
		]
		if starts:
			return min(starts)
		default = ctx.settings.get("default_joining_date") or _first_year_start(ctx)
		if not default:
			raise Fail(_("No joining date in the staff history and no default_joining_date"))
		ctx.used_default(_("No staff history: joining date set to {0}").format(default))
		return getdate(default)

	def _designation(self, ctx, row):
		history = sorted(
			(
				r
				for r in ctx.index("employee_life_log", "employee_id").get(row["id"], [])
				if r.get("deignation_id")
			),
			key=lambda r: (r.get("start_date") or getdate("1900-01-01"), r["id"]),
		)
		if history:
			return ctx.need("hgp_designation", history[-1]["deignation_id"], _("Its designation"))
		if text(row.get("job_title")):
			return ctx.need("hr_employee:job_title", norm(row["job_title"]), _("Its job title"))
		if row.get("job_id"):
			return ctx.need("hr_job", row["job_id"], _("Its job position"))
		ctx.used_default(_("No designation: {0}").format(ctx.settings.get("default_designation")))
		return ctx.need("settings:designation", "default", _("The default designation"))

	def transform(self, ctx, row):
		name = text(row.get("name"))
		if not name:
			raise Fail(_("Employee without a name"))
		if not row.get("birthday"):
			raise Fail(_("Date of birth is missing (HRMS requires it)"))
		gender, _fallback = ctx.settings.map("gender", row.get("gender"))
		if not gender:
			raise Fail(
				_("Gender {0} is not in the value map gender").format(row.get("gender") or _("(empty)"))
			)
		joining = self._joining(ctx, row)
		if getdate(row["birthday"]) >= getdate(joining):
			raise Fail(
				_("Date of birth {0} is on or after the joining date {1}").format(row["birthday"], joining)
			)
		department = _unit_department(ctx, row["department_id"])[0] if row.get("department_id") else None
		last = text(row.get("last_name"))
		middle = text(row.get("middle_name"))
		# HiGrade's name usually already holds the whole name; repeat the other parts only when they are not in it.
		if last and norm(last) in norm(name):
			last = None
		if middle and norm(middle) in norm(name):
			middle = None
		email = text(row.get("work_email"))
		if email and not validate_email_address(email):
			ctx.used_default(_("Email {0} is not valid: left empty").format(email))
			email = None
		phone = text(row.get("mobile_phone"))
		if phone and not validate_phone_number(phone):
			ctx.used_default(_("Mobile {0} is not a phone number: left empty").format(phone))
			phone = None
		return {
			"first_name": name,
			"middle_name": middle,
			"last_name": last,
			"gender": gender,
			"date_of_birth": str(row["birthday"]),
			"date_of_joining": str(joining),
			"company": ctx.institution(),
			"department": department,
			"designation": self._designation(ctx, row),
			"employee_number": text(row.get("acronym")),
			"cell_number": phone,
			"company_email": email,
			"status": "Active",
		}


# ------------------------------------------------------------------ faculty profiles


class FacultyProfileMapper(Mapper):
	"""A Faculty Profile for every employee who teaches, coordinates a class or appears on an active class."""

	step, order = 4, 20
	entity = "Faculty Profiles"
	source_table = "hr_employee"
	source = {**EMPLOYEE, "course_allocation_line": ["staff_id"], "academic_class_teacher": ["staff_id"]}
	target_doctype = "Faculty Profile"
	owned_fields = ("faculty_type", "department")
	sample_fields = (("Name", "name", "employee_name"),)

	def label(self, row):
		return f"hr_employee #{row['id']} (staff code {row.get('acronym') or '-'})"

	def map_table(self, row):
		return "hr_employee:faculty"

	def rows(self, ctx):
		teaching = {r.get("staff_id") for r in ctx.rows("course_allocation_line")} | {
			r.get("staff_id") for r in ctx.rows("academic_class_teacher")
		}
		return [
			r
			for r in ctx.rows("hr_employee")
			if r["id"] in teaching or r.get("is_teaching_staff") or r.get("staff_job_type") == "teaching"
		]

	def transform(self, ctx, row):
		employee = employee_of(ctx, row["id"], _("The employee"))
		if not row.get("department_id"):
			raise Fail(_("Teaching staff without a department: give them one in HiGrade"))
		department, academic = _unit_department(ctx, row["department_id"])
		if not department:
			raise Fail(_("Its department is a Unit Block without a Department"))
		if not academic:
			raise Fail(
				_(
					"Department {0} is not academic; a Faculty Profile needs an academic department (CONCERN-1203)"
				).format(department)
			)
		faculty_type, fallback = ctx.settings.map("faculty_type", row.get("job_type"))
		if fallback:
			ctx.used_default(_("Faculty type {0}").format(faculty_type))
		return {
			"employee": employee,
			"faculty_type": faculty_type,
			"department": department,
			"company": ctx.institution(),
		}

	def match(self, ctx, row, values):
		return frappe.db.exists("Faculty Profile", values["employee"])


# ------------------------------------------------------------------ heads, principal, members


class DepartmentHeadMapper(Mapper):
	step, order = 4, 30
	entity = "Department Head Appointments"
	source_table = "hgp_unit_heads"
	source = {**EMPLOYEE, "hgp_unit_heads": ["unit_head_id", "start_date", "end_date", "department_id"]}
	target_doctype = "Department Head Appointment"
	owned_fields = ("to_date",)
	sample_fields = (("From", "start_date", "from_date"), ("To", "end_date", "to_date"))

	def transform(self, ctx, row):
		if not row.get("department_id"):
			raise Fail(_("The unit head record has no department"))
		if not row.get("start_date"):
			raise Fail(_("Start date is missing"))
		department = _unit_department(ctx, row["department_id"])[0]
		if not department:
			raise Fail(_("Its department is a Unit Block without a Department"))
		employee = employee_of(ctx, row.get("unit_head_id"), _("The unit head"))
		to_date = end_for_former(ctx, row.get("unit_head_id"), row["start_date"], row.get("end_date"))
		return {
			"department": department,
			"employee": employee,
			"company": ctx.institution(),
			"from_date": str(row["start_date"]),
			"to_date": str(to_date) if to_date else None,
		}


class PrincipalMapper(Mapper):
	step, order = 4, 40
	entity = "Principal"
	source_table = "res_company_principal"
	source = {**EMPLOYEE, "res_company_principal": ["staff_id", "start_date", "end_date"]}
	target_doctype = "Institution Head Appointment"
	owned_fields = ("to_date",)
	sample_fields = (("From", "start_date", "from_date"),)

	def transform(self, ctx, row):
		if not row.get("start_date"):
			raise Fail(_("Start date is missing"))
		employee = employee_of(ctx, row.get("staff_id"), _("The principal"))
		to_date = end_for_former(ctx, row.get("staff_id"), row["start_date"], row.get("end_date"))
		return {
			"company": ctx.institution(),
			"role": "Principal",
			"employee": employee,
			"from_date": str(row["start_date"]),
			"to_date": str(to_date) if to_date else None,
		}


class GroupMemberMapper(Mapper):
	"""`allocate_membership` (staff in a group, with a role tag) → a Group Member row on the Group."""

	step, order = 4, 50
	entity = "Group Members"
	source_table = "allocate_membership"
	source = {
		**EMPLOYEE,
		"allocate_membership": ["employee_id", "org_unit_id", "tag_id", "from_date", "to_date"],
		"res_partner_category": ["name", "active"],
	}
	target_doctype = "Group"

	def _next(self, ctx, row):
		later = [
			r
			for r in ctx.index("allocate_membership", "employee_id").get(row.get("employee_id"), [])
			if r["id"] != row["id"]
			and r.get("org_unit_id") == row.get("org_unit_id")
			and r.get("from_date")
			and row.get("from_date")
			and r["from_date"] > row["from_date"]
		]
		return min(later, key=lambda r: r["from_date"]) if later else None

	def transform(self, ctx, row):
		group = ctx.need("org_unit", row.get("org_unit_id"), _("Its group"))
		if not row.get("from_date"):
			raise Fail(_("From date is missing"))
		tag = ctx.row("res_partner_category", row.get("tag_id"))
		role = text((tag or {}).get("name"))
		if not role:
			role = ctx.settings.get("default_group_role")
			ctx.used_default(_("No role: {0}").format(role))
		to_date = row.get("to_date")
		later = self._next(ctx, row) if not to_date else None
		if later:
			# HiGrade added the new role without ending the old one: the old one ends the day before (SR-1204).
			to_date = add_days(getdate(later["from_date"]), -1)
			ctx.used_default(_("Open membership followed by a later one: ended on {0}").format(to_date))
		employee = employee_of(ctx, row.get("employee_id"), _("The member"))
		to_date = end_for_former(ctx, row.get("employee_id"), row["from_date"], to_date)
		return {
			"group": group,
			"employee": employee,
			"role": role,
			"role_active": 1 if (tag or {"active": 1}).get("active") else 0,
			"from_date": str(row["from_date"]),
			"to_date": str(to_date) if to_date else None,
		}

	def _role(self, values):
		if not frappe.db.exists("Group Role", values["role"]):
			frappe.get_doc(
				{
					"doctype": "Group Role",
					"role_name": values["role"],
					"applies_to": "Staff and Students",
					"is_active": values["role_active"],
				}
			).insert()
		return values["role"]

	def _find(self, doc, values):
		for r in doc.members:
			if (
				r.member_type == "Staff"
				and r.employee == values["employee"]
				and r.role == values["role"]
				and str(r.from_date) == values["from_date"]
			):
				return r
		return None

	def create(self, ctx, values):
		doc = frappe.get_doc("Group", values["group"])
		role = self._role(values)
		if not self._find(doc, values):
			doc.append(
				"members",
				{
					"member_type": "Staff",
					"employee": values["employee"],
					"role": role,
					"from_date": values["from_date"],
					"to_date": values["to_date"],
				},
			)
			doc.save()
		return doc.name

	def update(self, ctx, name, values):
		doc = frappe.get_doc("Group", values["group"])
		r = self._find(doc, values)
		if r is None:
			self.create(ctx, values)
			return True
		if str(r.to_date or "") != str(values["to_date"] or ""):
			r.to_date = values["to_date"]
			doc.save()
			return True
		return False


MAPPERS = [EmployeeMapper, FacultyProfileMapper, DepartmentHeadMapper, PrincipalMapper, GroupMemberMapper]
