"""Step 3: categories, units and groups (SPEC-012 FR-1222 to FR-1224).

HiGrade keeps its organisation in `hr_department` (units, with an `org_category` of level "unit") and `org_unit`
(groups such as committees, category level "group"; an `org_unit` of level "unit" without a department is a heading,
a Unit Block). Departments become Units through `heims_structure.units.create_unit`, so ERPNext makes the Department.
Inactive departments are loaded active and deactivated in step 10 (INT-012 BR-1211).
"""

import frappe
from frappe import _

from heims_migrate.engine.mapper import Fail, Mapper, Skip, make_code, text, topological
from heims_migrate.engine.settings import norm

DEPT = {
	"hr_department": [
		"name",
		"acronym",
		"parent_id",
		"category_id",
		"is_academic_department",
		"established_year",
		"active",
	]
}
ORG = {
	"org_unit": ["name", "code", "parent_id", "category_id", "dept_id"],
	"org_category": ["name", "code", "level", "nature"],
}


def _level(ctx, category_id):
	return (ctx.row("org_category", category_id) or {}).get("level")


def _duplicate(ctx, table, row):
	"""True for the second and later rows of a table that share a name."""
	key = ("first_by_name", table)
	if key not in ctx.cache:
		first = {}
		for r in sorted(ctx.rows(table), key=lambda x: x["id"]):
			first.setdefault(norm(r.get("name")), r["id"])
		ctx.cache[key] = first
	return ctx.cache[key].get(norm(row.get("name"))) != row["id"]


def _unique_name(ctx, table, row, code_field):
	name = text(row.get("name"))
	if name and _duplicate(ctx, table, row):
		name = f"{name} ({text(row.get(code_field)) or '#' + str(row['id'])})"
		ctx.used_default(_("Name used twice in HiGrade: its code was added"))
	return name


def _codes(ctx, doctype, field):
	key = ("codes", doctype)
	if key not in ctx.cache:
		ctx.cache[key] = set(frappe.get_all(doctype, filters={"company": ctx.institution()}, pluck=field))
	return ctx.cache[key]


# ------------------------------------------------------------------ categories


class _CategoryMapper(Mapper):
	step = 3
	source_table = "org_category"
	source = {**DEPT, **ORG}
	level = ""
	nature_map = ""
	sample_fields = (("Name", "name", "category_name"),)

	def rows(self, ctx):
		used = {
			r.get("category_id")
			for r in ctx.rows("org_unit")
			if _level(ctx, r.get("category_id")) == self.level
		}
		if self.level == "unit":
			used |= {r.get("category_id") for r in ctx.rows("hr_department")}
		return [r for r in ctx.rows("org_category") if r.get("level") == self.level and r["id"] in used]

	def transform(self, ctx, row):
		name = text(row.get("name"))
		if not name:
			raise Fail(_("Category without a name"))
		nature, fallback = ctx.settings.map(self.nature_map, row.get("nature"))
		if fallback or not nature:
			by_name, by_name_fallback = ctx.settings.map(self.nature_map, name.split()[0])
			nature, fallback = (
				(by_name, by_name_fallback) if by_name and not by_name_fallback else (nature or by_name, True)
			)
		if fallback:
			ctx.used_default(_("Nature {0}").format(nature))
		return {"category_name": name, "nature": nature}

	def match(self, ctx, row, values):
		for r in frappe.get_all(self.target_doctype, pluck="name"):
			if norm(r) == norm(values["category_name"]):
				return r
		return None

	def update(self, ctx, name, values):
		# Categories already on the site (seeded by HEIMS) keep their own nature.
		return False


class UnitCategoryMapper(_CategoryMapper):
	order = 10
	entity = "Unit Category"
	target_doctype = "Unit Category"
	level, nature_map = "unit", "unit_category_nature"


class GroupCategoryMapper(_CategoryMapper):
	order = 20
	entity = "Group Category"
	target_doctype = "Group Category"
	level, nature_map = "group", "group_category_nature"


def _unit_category(ctx, category_id):
	if category_id:
		return ctx.need("org_category", category_id, _("Its category"))
	ctx.used_default(_("No category: {0} used").format(ctx.settings.get("default_unit_category")))
	return ctx.settings.get("default_unit_category")


# ------------------------------------------------------------------ units


class UnitMapper(Mapper):
	"""`hr_department` → Unit and its ERPNext Department."""

	step, order = 3, 30
	entity = "Units and Departments"
	source_table = "hr_department"
	source = {**DEPT, **ORG}
	target_doctype = "Unit"
	owned_fields = ("is_academic", "year_established")
	sample_fields = (
		("Name", "name", "unit_name"),
		("Code", "acronym", "unit_code"),
		("Parent", "parent_id", "parent_unit"),
	)

	def rows(self, ctx):
		return topological(ctx.rows("hr_department"))

	def checks(self, ctx, row):
		out = []
		if not text(row.get("acronym")):
			out.append(("Default", _("No code: one is made from the name")))
		if not row.get("category_id"):
			out.append(
				("Default", _("No category: {0} used").format(ctx.settings.get("default_unit_category")))
			)
		if not row.get("active"):
			out.append(("Default", _("Inactive in HiGrade: loaded active, deactivated in step 10")))
		return out

	def transform(self, ctx, row):
		if row.get("_cycle"):
			raise Fail(_("Its parent chain loops back to itself; correct the parent in HiGrade"))
		name = _unique_name(ctx, "hr_department", row, "acronym")
		if not name:
			raise Fail(_("Department without a name"))
		parent = (
			ctx.need("hr_department", row["parent_id"], _("Its parent department"))
			if row.get("parent_id")
			else None
		)
		year = text(row.get("established_year"))
		if not text(row.get("acronym")):
			ctx.used_default(_("No code: one is made from the name"))
		return {
			"unit_name": name,
			"code_hint": text(row.get("acronym")),
			"category": _unit_category(ctx, row.get("category_id")),
			"parent_unit": parent,
			"is_academic": 1 if row.get("is_academic_department") else 0,
			"year_established": int(year) if year and year.isdigit() else None,
		}

	def match(self, ctx, row, values):
		from erpnext.setup.doctype.department.department import get_abbreviated_name

		dept = get_abbreviated_name(values["unit_name"], ctx.institution())
		if frappe.db.exists("Department", dept):
			return frappe.db.get_value("Unit", {"department": dept}, "name")
		return None

	def create(self, ctx, values):
		from erpnext.setup.doctype.department.department import get_abbreviated_name
		from heims_core.heims_structure.units import create_unit

		company = ctx.institution()
		code = make_code(values["code_hint"], values["unit_name"], _codes(ctx, "Unit", "unit_code"))
		dept = get_abbreviated_name(values["unit_name"], company)
		if frappe.db.exists("Department", dept):
			# A Department that HEIMS or ERPNext set up already (for example "Accounts"): give it its Unit.
			unit = frappe.get_doc(
				{
					"doctype": "Unit",
					"department": dept,
					"unit_name": values["unit_name"],
					"company": company,
					"category": values["category"],
					"unit_code": code,
					"parent_unit": values["parent_unit"],
					"campus": ctx.campus(),
					"is_academic": values["is_academic"],
					"year_established": values["year_established"],
				}
			).insert()
			return unit.name
		out = create_unit(
			values["unit_name"],
			company,
			values["category"],
			code,
			parent_unit=values["parent_unit"],
			campus=ctx.campus(),
			is_academic=values["is_academic"],
		)
		if values.get("year_established"):
			unit = frappe.get_doc("Unit", out["unit"])
			unit.year_established = values["year_established"]
			unit.save()
		return out["unit"]


class BlockUnitMapper(Mapper):
	"""`org_unit` of a unit-level category without a department: a heading over other units (Unit Block)."""

	step, order = 3, 40
	entity = "Unit Blocks"
	source_table = "org_unit"
	source = {**DEPT, **ORG}
	target_doctype = "Unit"
	sample_fields = (("Name", "name", "unit_name"),)

	def rows(self, ctx):
		return topological([r for r in ctx.rows("org_unit") if _level(ctx, r.get("category_id")) == "unit"])

	def map_table(self, row):
		return "org_unit:block"

	def transform(self, ctx, row):
		if row.get("dept_id"):
			raise Skip(_("Repeats a department that step 3 already loads as a unit"))
		name = text(row.get("name"))
		if not name:
			raise Fail(_("Unit without a name"))
		category = _unit_category(ctx, row.get("category_id"))
		return {"unit_name": name, "code_hint": text(row.get("code")), "category": category}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Unit",
			{"company": ctx.institution(), "unit_name": values["unit_name"], "department": ["is", "not set"]},
			"name",
		)

	def create(self, ctx, values):
		from heims_core.heims_structure.units import create_unit, is_block_category

		if not is_block_category(values["category"]):
			raise Fail(
				_("Unit {0} has no department and its category {1} is not a Block").format(
					values["unit_name"], values["category"]
				)
			)
		code = make_code(values["code_hint"], values["unit_name"], _codes(ctx, "Unit", "unit_code"))
		return create_unit(
			values["unit_name"], ctx.institution(), values["category"], code, campus=ctx.campus()
		)["unit"]

	def update(self, ctx, name, values):
		return False


# ------------------------------------------------------------------ groups


class GroupMapper(Mapper):
	step, order = 3, 50
	entity = "Groups"
	source_table = "org_unit"
	source = {**DEPT, **ORG}
	target_doctype = "Group"
	owned_fields = ("group_name", "owning_unit", "parent_group", "is_group")
	sample_fields = (("Name", "name", "group_name"), ("Code", "code", "group_code"))

	def rows(self, ctx):
		return topological([r for r in ctx.rows("org_unit") if _level(ctx, r.get("category_id")) == "group"])

	def transform(self, ctx, row):
		if row.get("_cycle"):
			raise Fail(_("Its parent chain loops back to itself; correct the parent in HiGrade"))
		name = _unique_name(ctx, "org_unit", row, "code")
		if not name:
			raise Fail(_("Group without a name"))
		category = ctx.need("org_category", row.get("category_id"), _("Its category"))
		parent = None
		parent_row = ctx.row("org_unit", row.get("parent_id"))
		if parent_row and _level(ctx, parent_row.get("category_id")) == "group":
			parent = ctx.need("org_unit", row["parent_id"], _("Its parent group"))
		owning = ctx.target("hr_department", row.get("dept_id")) if row.get("dept_id") else None
		has_children = any(r.get("parent_id") == row["id"] for r in ctx.rows("org_unit"))
		return {
			"group_name": name,
			"code_hint": text(row.get("code")),
			"category": category,
			"company": ctx.institution(),
			"parent_group": parent,
			"owning_unit": owning,
			"is_group": 1 if has_children else 0,
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Group", {"company": values["company"], "group_name": values["group_name"]}, "name"
		)

	def create(self, ctx, values):
		values = dict(values)
		values["group_code"] = make_code(
			values.pop("code_hint"), values["group_name"], _codes(ctx, "Group", "group_code")
		)
		doc = frappe.get_doc({"doctype": "Group", **values})
		doc.insert()
		return doc.name


MAPPERS = [UnitCategoryMapper, GroupCategoryMapper, UnitMapper, BlockUnitMapper, GroupMapper]
