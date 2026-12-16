"""Step 2: institution and campus (SPEC-012 FR-1221, INT-012 BR-1212)."""

import frappe
from frappe import _

from heims_migrate.engine.mapper import Fail, Mapper, Skip, text

COMPANY_COLUMNS = [
	"name",
	"parent_id",
	"institute_code",
	"establishment_year",
	"college_nature",
	"management_type_id",
	"is_evening_college_insti",
	"is_college_running_diploma",
]


def _top_companies(ctx):
	return sorted((r for r in ctx.rows("res_company") if not r.get("parent_id")), key=lambda r: r["id"])


class InstitutionMapper(Mapper):
	"""Fills the HEIMS fields of the Institution that HEIMS setup created. Never creates a Company."""

	step, order = 2, 10
	entity = "Institution"
	source_table = "res_company"
	source = {"res_company": COMPANY_COLUMNS, "management_type": ["name"]}
	target_doctype = "Company"
	sample_fields = (
		("Code", "institute_code", "heims_institution_code"),
		("Established", "establishment_year", "heims_established_year"),
	)

	def rows(self, ctx):
		return _top_companies(ctx)

	def checks(self, ctx, row):
		if _top_companies(ctx)[0]["id"] != row["id"]:
			return [
				(
					"Exception",
					_("A second top-level company: one HiGrade database must hold one institution (EC-1201)"),
				)
			]
		return []

	def transform(self, ctx, row):
		if _top_companies(ctx)[0]["id"] != row["id"]:
			raise Fail(
				_("A second top-level company: one HiGrade database must hold one institution (EC-1201)")
			)
		values = {
			"heims_institution_code": text(row.get("institute_code")),
			"heims_is_evening": 1 if row.get("is_evening_college_insti") else 0,
			"heims_is_diploma_only": 1 if row.get("is_college_running_diploma") else 0,
		}
		nature, _fallback = ctx.settings.map("institution_nature", row.get("college_nature"))
		if nature:
			values["heims_nature"] = nature
		management = (ctx.row("management_type", row.get("management_type_id")) or {}).get("name")
		mtype, _fallback = ctx.settings.map("management_type", management)
		if management and not mtype:
			ctx.used_default(
				_("Management type {0} is not in the value map; left as it is").format(management)
			)
		elif mtype:
			values["heims_management_type"] = mtype
		year = text(row.get("establishment_year"))
		if year and year.isdigit():
			values["heims_established_year"] = int(year)
		return {k: v for k, v in values.items() if v not in (None, "")}

	def match(self, ctx, row, values):
		return ctx.institution()

	def create(self, ctx, values):
		raise Fail(_("Create the Institution through HEIMS setup before migrating"))

	def update(self, ctx, name, values):
		doc = frappe.get_doc("Company", name)
		overwrite = ctx.settings.get("overwrite_institution_values")
		changed = False
		for field, value in values.items():
			if (overwrite or not doc.get(field)) and str(doc.get(field) or "") != str(value):
				doc.set(field, value)
				changed = True
		if changed:
			doc.save()
		return changed


class CampusMapper(Mapper):
	"""HiGrade has no campus: the one Campus comes from the settings (INT-012 BR-1212)."""

	step, order = 2, 20
	entity = "Campus"
	source_table = "res_company"
	source = {"res_company": COMPANY_COLUMNS}
	target_doctype = "Campus"
	owned_fields = ("campus_name",)
	sample_fields = (("Campus", None, "campus_name"),)

	def rows(self, ctx):
		return _top_companies(ctx)[:1]

	def map_table(self, row):
		return "res_company:campus"

	def transform(self, ctx, row):
		return {
			"company": ctx.institution(),
			"campus_code": ctx.campus_code(),
			"campus_name": ctx.settings.get("campus_name") or _("Main Campus"),
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Campus", {"company": values["company"], "campus_code": values["campus_code"]}, "name"
		)


class AcademicSettingsCheck(Mapper):
	"""HEIMS resolves settings Campus → Institution → Group → Tenant and falls back to its own defaults, so a
	missing Institution record is reported, not created."""

	step, order = 2, 30
	entity = "Academic Settings"
	source_table = "settings:academic_settings"
	source = {}
	target_doctype = "Academic Settings"

	def rows(self, ctx):
		return [{"id": "institution", "name": _("Academic Settings of the institution")}]

	def key(self, row):
		return row["id"]

	def transform(self, ctx, row):
		found = frappe.db.get_value(
			"Academic Settings", {"scope_level": "Institution", "company": ctx.institution()}, "name"
		)
		if not found:
			raise Skip(
				_(
					"No Academic Settings for the institution: the HEIMS defaults apply. Complete them in HEIMS if they differ."
				)
			)
		return {"name": found}

	def match(self, ctx, row, values):
		return values["name"]

	def update(self, ctx, name, values):
		return False


MAPPERS = [InstitutionMapper, CampusMapper, AcademicSettingsCheck]
