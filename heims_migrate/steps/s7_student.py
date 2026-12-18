"""Step 7: student record (SPEC-012 amendment A3, FR-1258 to FR-1265).

Programme versions that students use are made Active (HEIMS binds a batch only to an Active version), then come
offerings, batches, sections, students with their guardians, and one Programme Enrolment per student. Where HiGrade
lacks a value HEIMS requires, a value is derived by a stated rule and recorded as a Default (Product Owner,
2026-12-15). Placing students in their sections is step 8's work (Term Enrolment).
"""

import re

import frappe
from frappe import _
from frappe.utils import add_years, cint, getdate, nowdate, validate_email_address

from heims_migrate.engine.mapper import Fail, Mapper, Skip, text
from heims_migrate.steps.s6_programme import version_codes, year_of

STUDENT = "hgp_student"
PARTNER = "res_partner"
LOG = "res_partner_life_log"
CLASS = "academic_class"
BATCH = "academic_batch"
FAMILY = "res_family"
RELATION = "hgp_relation"
OCCUPATION = "hgp_occupation"
PROGRAMME = "academic_programme"
VERSION = "academic_programme_version"
YEAR = "academic_year"

SOURCE = {
	STUDENT: [
		"partner_id",
		"state",
		"programme_id",
		"programme_version_id",
		"batch_id",
		"roll_nb",
		"admission_nb",
		"admission_date",
		"date_of_leaving",
		"personal_mail",
		"board_of_examination_id",
	],
	PARTNER: [
		"name",
		"last_name",
		"regional_first_name",
		"regional_last_name",
		"gender",
		"birthday",
		"mobile",
		"email",
		"nationality_id",
		"community_id",
		"street",
		"street2",
		"place_id",
		"taluk_id",
		"district_id",
		"state_id",
		"zip",
		"country_id",
		"res_street",
		"res_street2",
		"res_place_id",
		"res_taluk_id",
		"res_district_id",
		"res_state_id",
		"res_zip",
		"res_country_id",
	],
	LOG: ["student_id", "admitted_academic_year_id", "academic_class_id", "status", "exit_reason"],
	CLASS: ["acronym", "name", "programme_id", "year"],
	BATCH: ["name", "academic_year_id"],
	FAMILY: ["student_id", "relation_id", "name", "mobile", "email", "occupation_id"],
	RELATION: ["name", "acronym"],
	OCCUPATION: ["name"],
	PROGRAMME: ["acronym", "duration", "term_unit"],
	VERSION: ["programme_id", "programme_version", "start_date", "active", "create_date"],
	YEAR: ["name", "start_date", "end_date", "active"],
	"res_country": ["name"],
	"batch_programme_version": ["programme_version_id"],
}
GENDER = {"male": "Male", "female": "Female", "other": "Transgender"}
GUARDIAN = {"FTR": "Father", "MTR": "Mother", "SIS": None, "BTR": None}
SIBLING_NAMES = {"sister", "brother"}
MOBILE_RE = re.compile(r"[0-9+\-\s]{7,15}")
ACTIVATION_TABLE = "version_activation"
OFFERING_TABLE = "student_offering"
BATCH_TABLE = "student_batch"
SECTION_TABLE = "student_section"
ENROLMENT_TABLE = "programme_enrolment"


def _cached(ctx, key, build):
	key = ("s7", key)
	if key not in ctx.cache:
		ctx.cache[key] = build()
	return ctx.cache[key]


def version_start(row):
	"""Start year of a HiGrade version, as step 6 loaded it: its start year, else the year the row was entered."""
	year = year_of(row.get("start_date"))
	if not year and row.get("create_date"):
		year = getdate(row["create_date"]).year
	return year


def pick_version(versions, batch_year):
	"""The version of a programme that started most recently on or before the batch year; for a batch older than
	every version, the first one (FR-1259). `versions`: [(start year, id)]."""
	dated = sorted((y or 0, vid) for y, vid in versions)
	if not dated:
		return None
	before = [v for v in dated if v[0] <= batch_year]
	return (before[-1] if before else dated[0])[1]


def batch_codes(groups, version_code):
	"""{(version id, year): batch code} (FR-1261). `groups`: {(programme acronym, year): {version id: students}}.
	The version with most students keeps `<PROGRAMME>-<YEAR>`; any other gets its version code appended."""
	out = {}
	for (acronym, year), versions in groups.items():
		ranked = sorted(versions.items(), key=lambda kv: (-kv[1], kv[0]))
		for n, (vid, _count) in enumerate(ranked):
			base = f"{acronym}-{year}"
			out[(vid, year)] = base if n == 0 else f"{base}-{version_code(vid)}"
	return out


# ------------------------------------------------------------------ the plan for every student


def _years(ctx):
	return _cached(
		ctx,
		"years",
		lambda: sorted(
			ctx.rows(YEAR),
			key=lambda y: getdate(y["start_date"]) if y.get("start_date") else getdate("1900-01-01"),
		),
	)


def _current_year_id(ctx):
	def build():
		years = _years(ctx)
		active = [y for y in years if y.get("active")]
		return (active or years or [{}])[-1].get("id")

	return _cached(ctx, "current_year", build)


def _history(ctx, student_id):
	"""The student's yearly rows, oldest first."""
	order = {y["id"]: n for n, y in enumerate(_years(ctx))}
	rows = ctx.index(LOG, "student_id").get(student_id, [])
	return sorted(rows, key=lambda r: (order.get(r.get("admitted_academic_year_id"), -1), r["id"]))


def _division_map(ctx):
	"""{class id: division}: the last letter of the class code where its programme has more than one class in the
	same year of study, otherwise A (BR-1216)."""

	def build():
		count = {}
		for c in ctx.rows(CLASS):
			count[(c.get("programme_id"), c.get("year"))] = (
				count.get((c.get("programme_id"), c.get("year")), 0) + 1
			)
		out = {}
		for c in ctx.rows(CLASS):
			code = (text(c.get("acronym")) or text(c.get("name")) or "").upper()
			several = count[(c.get("programme_id"), c.get("year"))] > 1
			last = code[-1:] if code[-1:].isalpha() else "A"
			out[c["id"]] = last if several else "A"
		return out

	return _cached(ctx, "divisions", build)


def _plans(ctx):
	"""{student id: plan dict} with everything the student, batch, section and enrolment mappers need."""

	def build():
		versions_of = {}
		for v in ctx.rows(VERSION):
			versions_of.setdefault(v.get("programme_id"), []).append((version_start(v), v["id"]))
		plans = {}
		for s in sorted(ctx.rows(STUDENT), key=lambda r: r["id"]):
			plans[s["id"]] = _plan(ctx, s, versions_of)
		return plans

	return _cached(ctx, "plans", build)


def _plan(ctx, s, versions_of):
	p = {"skip": None, "defaults": [], "fail": None}
	history = _history(ctx, s["id"])
	programme_id = s.get("programme_id")
	if not programme_id and history:
		programme_id = (ctx.row(CLASS, history[-1].get("academic_class_id")) or {}).get("programme_id")
	if not programme_id and not s.get("batch_id"):
		p["skip"] = _("No programme and no batch in HiGrade (an application that never joined)")
		return p
	if not programme_id:
		p["fail"] = _("The student has a batch but no programme in HiGrade")
		return p
	p["programme_id"] = programme_id

	batch = ctx.row(BATCH, s.get("batch_id"))
	year = year_of((batch or {}).get("name"))
	if not year:
		year = getdate(s["admission_date"]).year if s.get("admission_date") else None
		if not year and history:
			first = ctx.row(YEAR, history[0].get("admitted_academic_year_id")) or {}
			year = getdate(first["start_date"]).year if first.get("start_date") else None
		if not year:
			p["fail"] = _("The student has no batch, admission date or yearly history in HiGrade")
			return p
		p["defaults"].append(
			_("Batch {0} from the admission date or first year: none in HiGrade").format(year)
		)
	p["year"] = year

	vid = s.get("programme_version_id")
	if not vid:
		vid = pick_version(versions_of.get(programme_id, []), year)
		if not vid:
			p["fail"] = _("The student's programme has no version in HiGrade")
			return p
		v = ctx.row(VERSION, vid)
		p["defaults"].append(
			_("Programme version {0}: the latest that started by {1}; none in HiGrade").format(
				text(v.get("programme_version")), year
			)
		)
	p["version_id"] = vid

	divisions = _division_map(ctx)
	seen = [divisions.get(r.get("academic_class_id"), "A") for r in history]
	p["division"] = seen[-1] if seen else "A"
	if len(set(seen)) > 1:
		p["defaults"].append(
			_("Changed division ({0}); placed in {1}").format(" → ".join(seen), p["division"])
		)
	p["history"] = history
	return p


def _batch_codes(ctx):
	def build():
		codes = _cached(ctx, "version_codes", lambda: version_codes(ctx.rows(VERSION)))
		groups = {}
		for plan in _plans(ctx).values():
			if plan.get("version_id"):
				acronym = (
					text((ctx.row(PROGRAMME, plan["programme_id"]) or {}).get("acronym")) or "P"
				).upper()
				g = groups.setdefault((acronym, plan["year"]), {})
				g[plan["version_id"]] = g.get(plan["version_id"], 0) + 1
		return batch_codes(groups, lambda vid: codes.get(vid, str(vid)))

	return _cached(ctx, "batch_codes", build)


def _used_versions(ctx):
	return sorted({p["version_id"] for p in _plans(ctx).values() if p.get("version_id")})


def _plan_of(ctx, row):
	plan = _plans(ctx)[row["id"]]
	if plan["skip"]:
		raise Skip(plan["skip"])
	if plan["fail"]:
		raise Fail(plan["fail"])
	return plan


# ------------------------------------------------------------------ versions and offerings


class VersionActivationMapper(Mapper):
	"""Every version students use becomes Active (FR-1258, OQ-1216)."""

	step, order = 7, 10
	entity = "Version Activation"
	source_table = ACTIVATION_TABLE
	source = SOURCE
	target_doctype = "Programme Version"
	owned_fields = ("status",)

	def rows(self, ctx):
		return [{"id": vid} for vid in _used_versions(ctx)]

	def key(self, row):
		return str(row["id"])

	def label(self, row):
		return f"{VERSION} #{row['id']}"

	def transform(self, ctx, row):
		from heims_core.heims_programme.doctype.programme_version.programme_version import version_checks

		version = ctx.need(VERSION, row["id"], _("The programme version"))
		if not version.startswith("(new "):
			errors = [c["message"] for c in version_checks(version) if c["level"] == "error"]
			if errors:
				ctx.used_default(
					_("Active without passing HEIMS approval: {0}").format("; ".join(errors))[:900]
				)
		return {"programme_version": version, "status": "Active"}

	def match(self, ctx, row, values):
		return values["programme_version"]

	def create(self, ctx, values):
		raise Fail(_("The programme version is not in HEIMS"))

	def update(self, ctx, name, values):
		from heims_core.heims_programme.doctype.programme_version.programme_version import (
			transition_version,
			version_checks,
		)
		from heims_core.utils.audit import log_doc_change

		status = frappe.db.get_value("Programme Version", name, "status")
		if status == "Active":
			return False
		if status != "Draft" and status != "Approved":
			raise Fail(_("The programme version is {0}").format(status))
		if not any(c["level"] == "error" for c in version_checks(name)):
			if status == "Draft":
				transition_version(name, "Approved")
			transition_version(name, "Active")
			return True
		# HiGrade used this version for years, but its data does not pass HEIMS approval: move it through the
		# same statuses with the controller's own flag, and keep the failed checks as Defaults (OQ-1216).
		for to in ("Approved", "Active") if status == "Draft" else ("Active",):
			doc = frappe.get_doc("Programme Version", name)
			old = doc.status
			doc.flags.status_change = True
			doc.status = to
			if to == "Approved":
				doc.approved_by = frappe.session.user
				doc.approved_on = frappe.utils.now_datetime()
			doc.save()
			log_doc_change(
				doc, f"Version {to}", reason=_("Migrated from HiGrade"), old=old, new=to, field="status"
			)
		return True


class StudentOfferingMapper(Mapper):
	"""Versions that students use but no HiGrade batch-version row names get an offering here (FR-1260)."""

	step, order = 7, 20
	entity = "Programme Offerings (students)"
	source_table = OFFERING_TABLE
	source = SOURCE
	target_doctype = "Programme Offering"

	def rows(self, ctx):
		offered = {r.get("programme_version_id") for r in ctx.rows("batch_programme_version")}
		return [{"id": vid} for vid in _used_versions(ctx) if vid not in offered]

	def key(self, row):
		return str(row["id"])

	def label(self, row):
		return _("Offering of {0} #{1}").format(VERSION, row["id"])

	def transform(self, ctx, row):
		campus = ctx.campus()
		if not campus:
			raise Fail(_("The college's campus is not in HEIMS (step 2)"))
		ctx.used_default(_("Offered at the college campus, Full-time: students use the version"))
		return {
			"programme_version": ctx.need(VERSION, row["id"], _("Its programme version")),
			"campus": campus,
			"delivery_mode": "Full-time",
			"is_active": 1,
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Programme Offering",
			{
				"programme_version": values["programme_version"],
				"campus": values["campus"],
				"delivery_mode": "Full-time",
			},
			"name",
		)


def _offering(ctx, vid):
	return ctx.target("programme_offering", vid) or ctx.need(OFFERING_TABLE, vid, _("Its programme offering"))


# ------------------------------------------------------------------ batches and sections


class BatchMapper(Mapper):
	step, order = 7, 30
	entity = "Academic Batches"
	source_table = BATCH_TABLE
	source = SOURCE
	target_doctype = "Academic Batch"
	owned_fields = ()

	def rows(self, ctx):
		return [
			{"id": f"{vid}-{year}", "version_id": vid, "year": year}
			for (vid, year) in sorted(_batch_codes(ctx))
		]

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("Batch of {0} #{1}, intake {2}").format(VERSION, row["version_id"], row["year"])

	def transform(self, ctx, row):
		code = _batch_codes(ctx)[(row["version_id"], row["year"])]
		acronym = code.rsplit(f"-{row['year']}", 1)[0]
		if code != f"{acronym}-{row['year']}":
			ctx.used_default(
				_("Batch code {0}: the programme's {1} intake holds two versions").format(code, row["year"])
			)
		ctx.need(ACTIVATION_TABLE, row["version_id"], _("Its version made Active"))
		return {
			"batch_code": code,
			"programme_offering": _offering(ctx, row["version_id"]),
			"intake_year": row["year"],
			"entry_level": 1,
			# Every batch loads Active; step 10 completes the finished ones (BR-1211, OQ-1221).
			"status": "Active",
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Academic Batch",
			{"programme_offering": values["programme_offering"], "batch_code": values["batch_code"].upper()},
			"name",
		)


class SectionMapper(Mapper):
	step, order = 7, 40
	entity = "Sections"
	source_table = SECTION_TABLE
	source = SOURCE
	target_doctype = "Section"

	def rows(self, ctx):
		keys = set()
		for plan in _plans(ctx).values():
			if plan.get("version_id"):
				keys.add((plan["version_id"], plan["year"], plan["division"]))
		return [{"id": f"{v}-{y}-{d}", "batch": f"{v}-{y}", "division": d} for v, y, d in sorted(keys)]

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("Section {0} of batch {1}").format(row["division"], row["batch"])

	def transform(self, ctx, row):
		return {
			"academic_batch": ctx.need(BATCH_TABLE, row["batch"], _("Its batch")),
			"section_code": row["division"],
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Section",
			{"academic_batch": values["academic_batch"], "section_code": values["section_code"]},
			"name",
		)


# ------------------------------------------------------------------ students


def _rolls(ctx):
	"""{student id: (roll number, default text or None)} (FR-1263, BR-1221, OQ-1220)."""

	def build():
		out, seen = {}, set()
		for s in sorted(ctx.rows(STUDENT), key=lambda r: r["id"]):
			raw = re.sub(r"\s+", "", text(s.get("roll_nb")) or "").upper()
			note = None
			if not raw:
				raw, note = (
					f"MIG-{s['id']}",
					_("Temporary roll number MIG-{0}: none in HiGrade").format(s["id"]),
				)
			roll, n = raw, 2
			while roll in seen:
				roll, n = f"{raw}-{n}", n + 1
			if roll != raw:
				note = _("Roll number {0}: {1} is used by another student").format(roll, raw)
			seen.add(roll)
			out[s["id"]] = (roll, note)
		return out

	return _cached(ctx, "rolls", build)


def _admission_numbers(ctx):
	def build():
		out, seen = {}, set()
		for s in sorted(ctx.rows(STUDENT), key=lambda r: r["id"]):
			value = text(s.get("admission_nb"))
			if value and value.upper() not in seen:
				seen.add(value.upper())
				out[s["id"]] = value
		return out

	return _cached(ctx, "admission_numbers", build)


def _email(value):
	value = text(value)
	return value if value and validate_email_address(value) else None


class StudentMapper(Mapper):
	step, order = 7, 50
	entity = "Students"
	source_table = STUDENT
	source = SOURCE
	target_doctype = "Student"
	# Status and current programme are HEIMS's own (synced from the enrolment).
	owned_fields = (
		"first_name",
		"last_name",
		"regional_name",
		"date_of_birth",
		"gender",
		"nationality",
		"community",
		"qualifying_board",
		"admission_number",
		"mobile_number",
		"personal_email",
		"same_as_permanent",
		"permanent_address_line_1",
		"permanent_address_line_2",
		"permanent_place",
		"permanent_city",
		"permanent_district",
		"permanent_state",
		"permanent_pincode",
		"permanent_country",
		"residential_address_line_1",
		"residential_address_line_2",
		"residential_place",
		"residential_city",
		"residential_district",
		"residential_state",
		"residential_pincode",
		"residential_country",
		"guardians",
	)
	sample_fields = (
		("Roll number", "roll_nb", "roll_number"),
		("Admission number", "admission_nb", "admission_number"),
	)

	def label(self, row):
		return f"{STUDENT} #{row['id']} ({text(row.get('roll_nb')) or 'no roll number'})"

	def transform(self, ctx, row):
		plan = _plan_of(ctx, row)
		for what in plan["defaults"]:
			ctx.used_default(what)
		partner = ctx.row(PARTNER, row.get("partner_id")) or {}
		roll, note = _rolls(ctx)[row["id"]]
		if note:
			ctx.used_default(note)
		first = text(partner.get("name"))
		if not first:
			raise Fail(_("The student has no name in HiGrade"))
		gender = GENDER.get((text(partner.get("gender")) or "").lower())
		if not gender:
			raise Fail(_("The student has no gender in HiGrade"))

		values = {
			"roll_number": roll,
			"company": ctx.institution(),
			"is_enabled": 1,
			"first_name": first[:140],
			"last_name": text(partner.get("last_name")),
			"regional_name": " ".join(
				x
				for x in (text(partner.get("regional_first_name")), text(partner.get("regional_last_name")))
				if x
			)
			or None,
			"date_of_birth": self._birth_date(ctx, partner, plan),
			"gender": gender,
			"nationality": self._country(ctx, partner.get("nationality_id")),
			"community": ctx.target("hgp_community", partner.get("community_id")),
			"qualifying_board": ctx.target("admission_board_study_list", row.get("board_of_examination_id")),
			"admission_number": _admission_numbers(ctx).get(row["id"]),
			"mobile_number": self._mobile(ctx, partner.get("mobile")),
			"personal_email": _email(row.get("personal_mail")) or _email(partner.get("email")),
			"guardians": self._guardians(ctx, row),
		}
		if text(row.get("admission_nb")) and not values["admission_number"]:
			ctx.used_default(_("Admission number left empty: it is used by another student"))
		values.update(self._addresses(ctx, partner))
		return values

	def _birth_date(self, ctx, partner, plan):
		from heims_core.utils.settings import get_setting

		dob = getdate(partner["birthday"]) if partner.get("birthday") else None
		min_age = cint(get_setting("minimum_student_age", ctx.institution()) or 0)
		if (
			dob
			and dob <= getdate(nowdate())
			and (not min_age or add_years(dob, min_age) <= getdate(nowdate()))
		):
			return dob
		cooked = getdate(f"{plan['year'] - 18}-06-01")
		ctx.used_default(
			_("Date of birth {0}: {1} in HiGrade").format(cooked, _("not valid") if dob else _("none"))
		)
		return cooked

	def _mobile(self, ctx, value):
		value = text(value)
		if value and not MOBILE_RE.fullmatch(value):
			ctx.used_default(_("Mobile number left empty: HiGrade's is not a phone number"))
			return None
		return value

	def _country(self, ctx, country_id):
		name = text((ctx.row("res_country", country_id) or {}).get("name"))
		return name if name and frappe.db.exists("Country", name) else None

	def _address(self, ctx, partner, prefix):
		p = "res_" if prefix == "residential" else ""
		return {
			f"{prefix}_address_line_1": text(partner.get(f"{p}street")),
			f"{prefix}_address_line_2": text(partner.get(f"{p}street2")),
			f"{prefix}_place": ctx.target("res_place", partner.get(f"{p}place_id")),
			f"{prefix}_city": ctx.target("res_taluk", partner.get(f"{p}taluk_id")),
			f"{prefix}_district": ctx.target("res_district", partner.get(f"{p}district_id")),
			f"{prefix}_state": ctx.target("res_country_state", partner.get(f"{p}state_id")),
			f"{prefix}_pincode": text(partner.get(f"{p}zip")),
			f"{prefix}_country": self._country(ctx, partner.get(f"{p}country_id")),
		}

	def _addresses(self, ctx, partner):
		permanent = self._address(ctx, partner, "permanent")
		residential = self._address(ctx, partner, "residential")
		same = not any(residential.values()) or [*residential.values()] == [*permanent.values()]
		out = {**permanent, "same_as_permanent": 1 if same else 0}
		if not same:
			out.update(residential)
		return out

	def _guardians(self, ctx, row):
		out, seen = [], set()
		for f in sorted(ctx.index(FAMILY, "student_id").get(row["id"], []), key=lambda r: r["id"]):
			rel = ctx.row(RELATION, f.get("relation_id")) or {}
			code = (text(rel.get("acronym")) or "").upper()
			if code in GUARDIAN:
				relation = GUARDIAN[code]
			elif (text(rel.get("name")) or "").lower() in SIBLING_NAMES:
				relation = None
			else:
				relation = "Guardian"
			name = text(f.get("name"))
			if not relation or not name or (relation, name.lower()) in seen:
				continue
			seen.add((relation, name.lower()))
			mobile = text(f.get("mobile"))
			out.append(
				{
					"relation": relation,
					"guardian_name": name[:140],
					"mobile_number": mobile if mobile and MOBILE_RE.fullmatch(mobile) else None,
					"email": _email(f.get("email")),
					"occupation": text((ctx.row(OCCUPATION, f.get("occupation_id")) or {}).get("name")),
				}
			)
		return out

	def match(self, ctx, row, values):
		return frappe.db.exists("Student", values["roll_number"])

	def update(self, ctx, name, values):
		doc = frappe.get_doc("Student", name)
		changed = False
		for field in self.owned_fields:
			if field == "guardians":
				have = [
					(g.relation, g.guardian_name, g.mobile_number, g.email, g.occupation)
					for g in doc.guardians
				]
				want = [
					(g["relation"], g["guardian_name"], g["mobile_number"], g["email"], g["occupation"])
					for g in values["guardians"]
				]
				if [tuple(x or None for x in t) for t in have] != [tuple(x or None for x in t) for t in want]:
					doc.set("guardians", values["guardians"])
					changed = True
			elif field in values and str(doc.get(field) or "") != str(values[field] or ""):
				doc.set(field, values[field])
				changed = True
		if changed:
			doc.save()
		return changed


# ------------------------------------------------------------------ enrolments

EXIT = {
	"discontinued": ("Discontinued", "Discontinued"),
	"dismissed": ("Dismissed", "Dismissed"),
	"absent": ("Discontinued", "Did not return"),
}


def enrolment_status(last_status, in_current_year, final_year):
	"""(status, exit reason, cooked) from the student's last yearly row (BR-1224, OQ-1219)."""
	last_status = (last_status or "").lower()
	if last_status == "inprogress":
		return ("Active", None, False) if in_current_year else ("Discontinued", "Did not return", True)
	if last_status == "completed":
		return ("Completed", None, False) if final_year else ("Discontinued", "Did not return", True)
	if last_status in EXIT:
		return (*EXIT[last_status], False)
	return ("Active", None, True)


class EnrolmentMapper(Mapper):
	step, order = 7, 60
	entity = "Programme Enrolments"
	source_table = STUDENT
	source = SOURCE
	target_doctype = "Programme Enrolment"
	# Status is not owned: it loads Active and step 10 sets the final one through HEIMS's status action.
	owned_fields = ("admission_date", "remarks")

	def map_table(self, row):
		return ENROLMENT_TABLE

	def label(self, row):
		return _("Enrolment of {0} #{1}").format(STUDENT, row["id"])

	def transform(self, ctx, row):
		plan = _plan_of(ctx, row)
		student = ctx.need(STUDENT, row["id"], _("The student"))
		batch = ctx.need(BATCH_TABLE, f"{plan['version_id']}-{plan['year']}", _("Its batch"))
		prog = ctx.row(PROGRAMME, plan["programme_id"]) or {}
		history = plan["history"]
		return {
			"student": student,
			"academic_batch": batch,
			"entry_type": "Regular",
			"entry_level": self._entry_level(ctx, plan, prog),
			"admission_date": self._admission_date(ctx, row, plan),
			# Every enrolment loads Active so that step 8 can record its terms; step 10 sets the final status
			# from final_outcome() (SPEC-012 A4 FR-1266, OQ-1226).
			"status": "Active",
			"remarks": text((history[-1] if history else {}).get("exit_reason")),
		}

	def final_outcome(self, ctx, row):
		"""(status, exit reason, exit date, cooked) from the student's last yearly row (A3 FR-1265), for step 10."""
		plan = _plan_of(ctx, row)
		history = plan["history"]
		last = history[-1] if history else {}
		cls = ctx.row(CLASS, last.get("academic_class_id")) or {}
		prog = ctx.row(PROGRAMME, plan["programme_id"]) or {}
		years = cint(prog.get("duration")) or 0
		final = not cls.get("year") or not years or cint(cls.get("year")) >= years
		current = last.get("admitted_academic_year_id") == _current_year_id(ctx)
		status, reason, cooked = enrolment_status(last.get("status"), current, final)
		exit_date = None
		if status != "Active":
			exit_date = self._exit_date(ctx, row, last, self._admission_date(ctx, row, plan))
		return status, reason, exit_date, cooked

	def _entry_level(self, ctx, plan, prog):
		history = plan["history"]
		first = (
			cint((ctx.row(CLASS, history[0].get("academic_class_id")) or {}).get("year")) if history else 0
		)
		if first <= 1:
			return 1
		pattern, _fb = ctx.settings.map("term_pattern", prog.get("term_unit"))
		level = first if pattern == "Annual" else 2 * first - 1
		ctx.used_default(_("Entry level {0}: joined in year {1}").format(level, first))
		return level

	def _admission_date(self, ctx, row, plan):
		if row.get("admission_date"):
			return getdate(row["admission_date"])
		first = plan["history"][0].get("admitted_academic_year_id") if plan["history"] else None
		year = ctx.row(YEAR, first) or next(
			(y for y in _years(ctx) if y.get("start_date") and getdate(y["start_date"]).year == plan["year"]),
			{},
		)
		date = getdate(year["start_date"]) if year.get("start_date") else getdate(f"{plan['year']}-06-01")
		ctx.used_default(_("Admission date {0}: none in HiGrade").format(date))
		return date

	def _exit_date(self, ctx, row, last, admitted):
		if row.get("date_of_leaving"):
			date = getdate(row["date_of_leaving"])
		else:
			year = ctx.row(YEAR, last.get("admitted_academic_year_id")) or {}
			date = getdate(year["end_date"]) if year.get("end_date") else getdate(nowdate())
		return max(date, admitted)

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Programme Enrolment",
			{"student": values["student"], "academic_batch": values["academic_batch"]},
			"name",
		)


MAPPERS = [
	VersionActivationMapper,
	StudentOfferingMapper,
	BatchMapper,
	SectionMapper,
	StudentMapper,
	EnrolmentMapper,
]
