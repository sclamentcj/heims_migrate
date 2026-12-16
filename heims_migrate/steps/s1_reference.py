"""Step 1: reference lists (SPEC-012 FR-1220, §8.4 rows 1.10 to 1.110).

Geography, communities and boards are loaded only when a student or staff member in scope uses them (BD-2); a
place used brings its city, district and state with it. Existing HEIMS records are adopted by name.
"""

import frappe
from frappe import _

from heims_migrate.engine.mapper import Fail, Mapper, find_by_name, text
from heims_migrate.engine.settings import norm

GEO_COLUMNS = [
	"state_id",
	"res_state_id",
	"district_id",
	"res_district_id",
	"taluk_id",
	"res_taluk_id",
	"place_id",
	"res_place_id",
	"community_id",
]
PEOPLE = {
	"hgp_student": ["partner_id", "board_of_examination_id"],
	"res_partner": GEO_COLUMNS,
	"hr_employee": [*GEO_COLUMNS, "job_id", "job_title"],
	"employee_life_log": ["employee_id", "deignation_id", "start_date"],
}


def _used(ctx):
	"""Ids of geography, community and board rows used by students and staff, closed upwards (place → state)."""
	if "used" in ctx.cache:
		return ctx.cache["used"]
	people = [ctx.row("res_partner", s.get("partner_id")) for s in ctx.rows("hgp_student")]
	people = [p for p in people if p] + ctx.rows("hr_employee")
	used = {k: set() for k in ("state", "district", "taluk", "place", "community", "board")}
	for p in people:
		for kind in ("state", "district", "taluk", "place"):
			for col in (f"{kind}_id", f"res_{kind}_id"):
				if p.get(col):
					used[kind].add(p[col])
		if p.get("community_id"):
			used["community"].add(p["community_id"])
	used["board"] = {
		s["board_of_examination_id"] for s in ctx.rows("hgp_student") if s.get("board_of_examination_id")
	}
	for place_id in list(used["place"]):
		post = ctx.row("res_post", (ctx.row("res_place", place_id) or {}).get("post_office_id"))
		if post and post.get("taluk_id"):
			used["taluk"].add(post["taluk_id"])
	for taluk_id in list(used["taluk"]):
		district_id = (ctx.row("res_taluk", taluk_id) or {}).get("district_id")
		if district_id:
			used["district"].add(district_id)
	for district_id in list(used["district"]):
		state_id = (ctx.row("res_district", district_id) or {}).get("state_id")
		if state_id:
			used["state"].add(state_id)
	ctx.cache["used"] = used
	return used


class _Named(Mapper):
	"""A master with one name field, adopted by name when it already exists."""

	step = 1
	name_field = "name"

	def label(self, row):
		return f"{self.map_table(row)} #{self.key(row)} ({row.get('name')})"

	def transform(self, ctx, row):
		name = text(row.get("name"))
		if not name:
			raise Fail(_("The name is empty"))
		return {self.name_field: name}

	def match(self, ctx, row, values):
		return find_by_name(self.target_doctype, self.name_field, values[self.name_field])


class StateMapper(_Named):
	order = 10
	entity = "State"
	source_table = "res_country_state"
	source = {"res_country_state": ["name", "country_id"], "res_country": ["name"], **PEOPLE}
	target_doctype = "State"
	name_field = "state_name"
	sample_fields = (("Name", "name", "state_name"),)

	def rows(self, ctx):
		used = _used(ctx)["state"]
		return [r for r in ctx.rows("res_country_state") if r["id"] in used]

	def transform(self, ctx, row):
		values = super().transform(ctx, row)
		country = text((ctx.row("res_country", row.get("country_id")) or {}).get("name")) or ctx.settings.get(
			"default_country"
		)
		if not frappe.db.exists("Country", country):
			raise Fail(_("Country {0} does not exist in HEIMS").format(country))
		values["country"] = country
		return values

	def match(self, ctx, row, values):
		return find_by_name("State", "state_name", values["state_name"], country=values["country"])


class DistrictMapper(_Named):
	order = 20
	entity = "District"
	source_table = "res_district"
	source = {"res_district": ["name", "state_id"], **PEOPLE}
	target_doctype = "District"
	name_field = "district_name"
	sample_fields = (("Name", "name", "district_name"),)

	def rows(self, ctx):
		used = _used(ctx)["district"]
		return [r for r in ctx.rows("res_district") if r["id"] in used]

	def transform(self, ctx, row):
		values = super().transform(ctx, row)
		values["state"] = ctx.need("res_country_state", row.get("state_id"), _("Its state"))
		values["country"] = frappe.db.get_value("State", values["state"], "country")
		return values

	def match(self, ctx, row, values):
		return find_by_name("District", "district_name", values["district_name"], state=values["state"])


class CityMapper(_Named):
	"""HiGrade taluk → HEIMS City."""

	order = 30
	entity = "City (taluk)"
	source_table = "res_taluk"
	source = {"res_taluk": ["name", "district_id"], **PEOPLE}
	target_doctype = "City"
	name_field = "city_name"
	sample_fields = (("Name", "name", "city_name"),)

	def rows(self, ctx):
		used = _used(ctx)["taluk"]
		return [r for r in ctx.rows("res_taluk") if r["id"] in used]

	def transform(self, ctx, row):
		values = super().transform(ctx, row)
		values["district"] = (
			ctx.need("res_district", row.get("district_id"), _("Its district"))
			if row.get("district_id")
			else None
		)
		return values

	def match(self, ctx, row, values):
		return find_by_name("City", "city_name", values["city_name"], district=values["district"])


class PlaceMapper(_Named):
	order = 40
	entity = "Place"
	source_table = "res_place"
	source = {"res_place": ["name", "post_office_id"], "res_post": ["taluk_id"], **PEOPLE}
	target_doctype = "Place"
	name_field = "place_name"
	sample_fields = (("Name", "name", "place_name"),)

	def rows(self, ctx):
		used = _used(ctx)["place"]
		return [r for r in ctx.rows("res_place") if r["id"] in used]

	def transform(self, ctx, row):
		values = super().transform(ctx, row)
		taluk = (ctx.row("res_post", row.get("post_office_id")) or {}).get("taluk_id")
		values["city"] = ctx.need("res_taluk", taluk, _("Its taluk")) if taluk else None
		if not taluk:
			ctx.used_default(_("Place without a taluk: loaded without a city"))
		return values

	def match(self, ctx, row, values):
		return find_by_name("Place", "place_name", values["place_name"], city=values["city"])


class CommunityMapper(_Named):
	order = 50
	entity = "Community"
	source_table = "hgp_community"
	source = {"hgp_community": ["name"], **PEOPLE}
	target_doctype = "Community"
	name_field = "title"
	sample_fields = (("Name", "name", "title"),)

	def rows(self, ctx):
		used = _used(ctx)["community"]
		return [r for r in ctx.rows("hgp_community") if r["id"] in used]


class QualifyingBoardMapper(_Named):
	order = 60
	entity = "Qualifying Board"
	source_table = "admission_board_study_list"
	source = {"admission_board_study_list": ["name"], **PEOPLE}
	target_doctype = "Qualifying Board"
	name_field = "title"
	sample_fields = (("Name", "name", "title"),)

	def rows(self, ctx):
		used = _used(ctx)["board"]
		return [r for r in ctx.rows("admission_board_study_list") if r["id"] in used]


class DesignationMapper(_Named):
	"""Designations from the staff history, the job positions and the free-text job titles, plus the default one."""

	order = 70
	entity = "Designation"
	source_table = "hgp_designation"
	source = {"hgp_designation": ["name"], "hr_job": ["name"], **PEOPLE}
	target_doctype = "Designation"
	name_field = "designation_name"
	sample_fields = (("Name", "name", "designation_name"),)

	def rows(self, ctx):
		out = []
		used_designations = {r.get("deignation_id") for r in ctx.rows("employee_life_log")}
		out += [
			{**r, "_table": "hgp_designation"}
			for r in ctx.rows("hgp_designation")
			if r["id"] in used_designations
		]
		used_jobs = {e.get("job_id") for e in ctx.rows("hr_employee")}
		out += [{**r, "_table": "hr_job"} for r in ctx.rows("hr_job") if r["id"] in used_jobs]
		titles = {}
		for e in ctx.rows("hr_employee"):
			if text(e.get("job_title")):
				titles.setdefault(norm(e["job_title"]), text(e["job_title"]))
		out += [
			{"id": key, "name": name, "_table": "hr_employee:job_title"}
			for key, name in sorted(titles.items())
		]
		out.append(
			{
				"id": "default",
				"name": ctx.settings.get("default_designation"),
				"_table": "settings:designation",
			}
		)
		return out

	def map_table(self, row):
		return row["_table"]


class DivisionMapper(_Named):
	order = 80
	entity = "Academic Division"
	source_table = "academic_division"
	source = {"academic_division": ["name"]}
	target_doctype = "Academic Division"
	name_field = "division_name"
	sample_fields = (("Name", "name", "division_name"),)


class SubDivisionMapper(_Named):
	order = 81
	entity = "Academic Sub Division"
	source_table = "academic_sub_division"
	source = {"academic_sub_division": ["name", "division_id"]}
	target_doctype = "Academic Sub Division"
	name_field = "sub_division_name"
	sample_fields = (("Name", "name", "sub_division_name"),)

	def transform(self, ctx, row):
		values = super().transform(ctx, row)
		values["division"] = (
			ctx.need("academic_division", row["division_id"], _("Its division"))
			if row.get("division_id")
			else None
		)
		return values


class DisciplineMapper(SubDivisionMapper):
	order = 82
	entity = "Academic Discipline"
	source_table = "academic_discipline"
	source = {"academic_discipline": ["name", "division_id"]}
	target_doctype = "Academic Discipline"
	name_field = "discipline_name"
	sample_fields = (("Name", "name", "discipline_name"),)


class QualificationLevelMapper(_Named):
	"""HEIMS ships the qualification levels; HiGrade's are matched to them through the value map, never created."""

	order = 90
	entity = "Academic Qualification Level"
	source_table = "academic_program_level"
	source = {"academic_program_level": ["name", "code"]}
	target_doctype = "Academic Qualification Level"

	def transform(self, ctx, row):
		level, _fallback = ctx.settings.map("qualification_level", row.get("name"))
		if not level:
			level, _fallback = ctx.settings.map("qualification_level", row.get("code"))
		if not level or not frappe.db.exists("Academic Qualification Level", level):
			raise Fail(
				_(
					"Level {0} has no HEIMS qualification level; add it to the value map qualification_level"
				).format(row.get("name"))
			)
		return {"level": level}

	def match(self, ctx, row, values):
		return values["level"]

	def update(self, ctx, name, values):
		return False


class QualificationMapper(_Named):
	order = 100
	entity = "Academic Qualification"
	source_table = "academic_degree"
	source = {"academic_degree": ["name", "acronym", "level", "programme_level"]}
	target_doctype = "Academic Qualification"
	owned_fields = ("degree_name", "qualification_type", "degree_level")
	mapping_version = 2
	sample_fields = (("Name", "name", "degree_name"), ("Code", "acronym", "degree_code"))

	def transform(self, ctx, row):
		name = text(row.get("name"))
		if not name:
			raise Fail(_("The degree has no name"))
		code = (text(row.get("acronym")) or name).upper().replace(" ", "")
		# `level` first: `programme_level` is stale in HiGrade ("ug" for M.Phil. and Ph.D., whose level is "Doctrate").
		level, _f = ctx.settings.map("qualification_level", row.get("level"))
		if not level:
			level, _f = ctx.settings.map("qualification_level", row.get("programme_level"))
		if not level:
			raise Fail(
				_("Degree level {0} is not in the value map qualification_level").format(
					row.get("programme_level") or row.get("level")
				)
			)
		qtype, fallback = ctx.settings.map("qualification_type", name.split()[0] if name else None)
		if fallback:
			ctx.used_default(_("Qualification type {0}").format(qtype))
		return {
			"degree_code": code[:140],
			"degree_name": name,
			"qualification_type": qtype,
			"degree_level": level,
		}

	def match(self, ctx, row, values):
		return frappe.db.exists("Academic Qualification", values["degree_code"]) or find_by_name(
			"Academic Qualification", "degree_name", values["degree_name"]
		)


class ExitReasonMapper(_Named):
	"""Exit Reasons come from the settings, for the student record of step 7 (INT-012 BR-1224)."""

	order = 110
	entity = "Exit Reason"
	source_table = "settings:exit_reason"
	source = {}
	target_doctype = "Exit Reason"
	name_field = "reason"

	def rows(self, ctx):
		return [
			{"id": reason, "name": reason, "category": category}
			for reason, category in ctx.settings.exit_reasons.items()
		]

	def key(self, row):
		return row["id"]

	def transform(self, ctx, row):
		return {"reason": row["name"], "category": row["category"]}


MAPPERS = [
	StateMapper,
	DistrictMapper,
	CityMapper,
	PlaceMapper,
	CommunityMapper,
	QualifyingBoardMapper,
	DesignationMapper,
	DivisionMapper,
	SubDivisionMapper,
	DisciplineMapper,
	QualificationLevelMapper,
	QualificationMapper,
	ExitReasonMapper,
]
