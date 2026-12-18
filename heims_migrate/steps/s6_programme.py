"""Step 6: programmes, versions, levels, courses, credits, curriculum and offerings (SPEC-012 amendment A2,
FR-1249 to FR-1257).

Every row loads, active or not. Versions stay Draft and courses Active, so that curriculum can be added to them;
step 10 sets their real status (INT-012 BR-1211). HiGrade has no credit scheme: one is created from the settings
and used everywhere (OQ-1206). HiGrade's course categories become HEIMS Course Categories; its course *type* is a
different classification and is not loaded (OQ-1207).
"""

import re

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from heims_migrate.engine.mapper import Fail, Mapper, Skip, find_by_name, text
from heims_migrate.engine.settings import norm
from heims_migrate.steps.s4_staff import _unit_department

PROGRAMME = "academic_programme"
VERSION = "academic_programme_version"
CURRICULUM = "academic_programme_curriculum"
COURSE = "academic_course"
CREDITS = "academic_credits_version"
CREDITS_REL = "academic_credits_version_academic_programme_version_rel"
CATEGORY = "hgp_academic_course_category"
BATCH_VERSION = "batch_programme_version"
STRENGTH = "programme_sanctioned_strength"

SOURCE = {
	PROGRAMME: [
		"name",
		"acronym",
		"department_id",
		"degree_id",
		"duration",
		"duration_type",
		"no_of_semester",
		"established_year",
		"term_unit",
		"active",
	],
	VERSION: ["programme_id", "programme_version", "start_date", "credit_score", "active", "create_date"],
	CURRICULUM: [
		"programme_version_id",
		"course_id",
		"semester_from",
		"semester_to",
		"paper_no",
		"course_category_id",
	],
	COURSE: [
		"course_code",
		"name",
		"department_id",
		"course_type",
		"course_category_id",
		"enrollment_method",
		"lecture_hrs",
		"tutorial_hrs",
		"practical_hrs",
		"credit_count",
		"start_year",
		"end_year",
		"active",
	],
	CREDITS: ["course_id", "credits"],
	CATEGORY: ["name", "code"],
	BATCH_VERSION: ["programme_version_id"],
	STRENGTH: ["san_strength", "academic_year_id", "programme_id"],
	"academic_year": ["start_date"],
}
RELATIONS = {CREDITS_REL: ["academic_credits_version_id", "academic_programme_version_id"]}
SCHEME_TABLE = "settings:credit_scheme"
DEFAULT_CATEGORY_TABLE = "settings:course_category"
LEVEL_TABLE = "academic_level"
CREDIT_TABLE = "course_credit"
OFFERING_TABLE = "programme_offering"
YEAR_RE = re.compile(r"(\d{4})")


def year_of(value):
	"""A four-digit year from HiGrade's year text ("2020", "2020-21") or None."""
	m = YEAR_RE.search(str(value or ""))
	return int(m.group(1)) if m and 1900 <= int(m.group(1)) <= 2100 else None


def version_codes(rows):
	"""{version id: code}: HiGrade's version upper case, unique within the programme. A repeated code goes to the
	active row first, and the others get -2, -3 (FR-1251)."""
	groups = {}
	for r in rows:
		code = re.sub(r"\s+", "", (text(r.get("programme_version")) or "V1").upper())
		groups.setdefault((r.get("programme_id"), code), []).append(r)
	out = {}
	for (_pid, code), members in groups.items():
		members.sort(key=lambda r: (not r.get("active"), r["id"]))
		for n, r in enumerate(members):
			out[r["id"]] = code if n == 0 else f"{code}-{n + 1}"
	return out


def course_groups(rows, in_curriculum):
	"""(canonical, codes) for HiGrade courses (FR-1253, BR-1217).

	canonical: {course id: id of the row that becomes the HEIMS course}. Rows with the same code and name are one
	course; the row in a curriculum wins, then the active row, then the lowest id.
	codes: {canonical id: HEIMS course code}. The same code with a different name gets -2, -3, in the same order.
	"""

	def rank(r):
		return (r["id"] not in in_curriculum, not r.get("active"), r["id"])

	by_code = {}
	for r in rows:
		code = (text(r.get("course_code")) or "").upper()
		if code:
			by_code.setdefault(code, {}).setdefault(norm(r.get("name")), []).append(r)
	canonical, codes = {}, {}
	for code, by_name in by_code.items():
		heads = []
		for members in by_name.values():
			head = min(members, key=rank)
			heads.append(head)
			for r in members:
				canonical[r["id"]] = head["id"]
		heads.sort(key=rank)
		for n, head in enumerate(heads):
			codes[head["id"]] = code if n == 0 else f"{code}-{n + 1}"
	return canonical, codes


# ------------------------------------------------------------------ shared lookups (cached per run)


def _cached(ctx, key, build):
	key = ("s6", key)
	if key not in ctx.cache:
		ctx.cache[key] = build()
	return ctx.cache[key]


def _versions(ctx):
	return _cached(ctx, "version_codes", lambda: version_codes(ctx.rows(VERSION)))


def _courses(ctx):
	def build():
		in_cur = {r.get("course_id") for r in ctx.rows(CURRICULUM)}
		return course_groups(ctx.rows(COURSE), in_cur)

	return _cached(ctx, "courses", build)


def _canon(ctx, course_id):
	return _courses(ctx)[0].get(course_id)


def _curriculum_of(ctx, version_id):
	return ctx.index(CURRICULUM, "programme_version_id").get(version_id, [])


def _credit_pairs(ctx):
	"""{(canonical course id, version id): (credits, how)} (FR-1254).

	how: 'higrade'; for a curriculum pair without HiGrade credits, the cooked 'credit_count', 'other_version',
	'hours' or 'setting' (OQ-1225); 'zero' only for a pair no curriculum uses."""

	def build():
		pairs = {}
		for rel in ctx.relation(CREDITS_REL):
			cv = ctx.row(CREDITS, rel["academic_credits_version_id"])
			vid = rel["academic_programme_version_id"]
			if not cv or not ctx.row(VERSION, vid):
				continue
			canon = _canon(ctx, cv.get("course_id"))
			if not canon:
				continue
			credits = flt(cv.get("credits"))
			key = (canon, vid)
			have = pairs.get(key)
			# The canonical row's own credits win over those of a row merged into it.
			if credits > 0 and (not have or have[1] == "zero" or cv.get("course_id") == canon):
				pairs[key] = (credits, "higrade")
			elif not have:
				pairs[key] = (0, "zero")
		for cur in ctx.rows(CURRICULUM):
			canon = _canon(ctx, cur.get("course_id"))
			vid = cur.get("programme_version_id")
			if not canon or not vid:
				continue
			have = pairs.get((canon, vid))
			if have and have[1] != "zero":
				continue
			count = flt((ctx.row(COURSE, cur["course_id"]) or {}).get("credit_count"))
			if count > 0:
				pairs[(canon, vid)] = (count, "credit_count")
				continue
			other = max(
				[c for (cc, _v), (c, how) in pairs.items() if cc == canon and how == "higrade"] or [0]
			)
			if other > 0:
				pairs[(canon, vid)] = (other, "other_version")
				continue
			course = ctx.row(COURSE, canon) or {}
			hours = sum(cint(course.get(f)) for f in ("lecture_hrs", "tutorial_hrs", "practical_hrs"))
			per = flt(ctx.settings.get("hours_per_credit", 15)) or 15
			if hours > 0:
				pairs[(canon, vid)] = (max(round(hours / per), 1), "hours")
			else:
				pairs[(canon, vid)] = (flt(ctx.settings.get("default_credits", 2)), "setting")
		return pairs

	return _cached(ctx, "credit_pairs", build)


def _curriculum_credits(ctx, version_id):
	pairs = _credit_pairs(ctx)
	seen, total = set(), 0
	for cur in _curriculum_of(ctx, version_id):
		canon = _canon(ctx, cur.get("course_id"))
		if canon and canon not in seen:
			seen.add(canon)
			total += pairs.get((canon, version_id), (0, None))[0]
	return total


def _scheme(ctx):
	return ctx.need(SCHEME_TABLE, "scheme", _("The credit scheme"))


def _default_category_name(ctx):
	return text(ctx.settings.get("default_course_category", "Core"))


def _default_category(ctx):
	"""The Course Category for a course HiGrade leaves without one: a HiGrade category of that name, or the one made
	from the setting."""
	name = _default_category_name(ctx)
	for r in ctx.rows(CATEGORY):
		if norm(r.get("name")) == norm(name):
			return ctx.need(CATEGORY, r["id"], _("Course category {0}").format(name))
	return ctx.need(DEFAULT_CATEGORY_TABLE, "default", _("Course category {0}").format(name))


def _programme_department(ctx, programme_id):
	"""(Department, is_academic) of a HiGrade programme's department."""
	prog = ctx.row(PROGRAMME, programme_id) or {}
	if not prog.get("department_id"):
		return None, 0
	try:
		return _unit_department(ctx, prog["department_id"])
	except Fail:
		return None, 0


def _level_count(ctx, version):
	prog = ctx.row(PROGRAMME, version.get("programme_id")) or {}
	top = cint(prog.get("no_of_semester"))
	for cur in _curriculum_of(ctx, version["id"]):
		top = max(top, cint(cur.get("semester_from")), cint(cur.get("semester_to")))
	return max(top, 1)


def _is_new(name):
	return not name or name.startswith("(new ")


# ------------------------------------------------------------------ credit scheme and categories


class CreditSchemeMapper(Mapper):
	"""HiGrade has no credit scheme; one is made from the settings (FR-1249, OQ-1206)."""

	step, order = 6, 10
	entity = "Credit Scheme"
	source_table = SCHEME_TABLE
	source = {}
	target_doctype = "Credit Scheme"
	owned_fields = ("hours_per_credit",)

	def rows(self, ctx):
		return [{"id": "scheme", "name": text(ctx.settings.get("credit_scheme", "HiGrade Credits"))}]

	def key(self, row):
		return row["id"]

	def transform(self, ctx, row):
		if not row["name"]:
			raise Fail(_("The setting Credit Scheme is empty"))
		return {
			"scheme_name": row["name"],
			"credit_unit": "Credit",
			"hours_per_credit": flt(ctx.settings.get("hours_per_credit", 15)),
			"rounding": "None",
			"is_active": 1,
		}

	def match(self, ctx, row, values):
		return find_by_name("Credit Scheme", "scheme_name", values["scheme_name"])


class CourseCategoryMapper(Mapper):
	"""Every HiGrade course category, used or not; rows with the same name become one (FR-1249, OQ-1207)."""

	step, order = 6, 20
	entity = "Course Categories"
	source_table = CATEGORY
	source = SOURCE
	target_doctype = "Course Category"
	sample_fields = (("Category", "name", "category_name"),)

	def rows(self, ctx):
		rows = sorted(ctx.rows(CATEGORY), key=lambda r: r["id"])
		name = _default_category_name(ctx)
		if name and not any(norm(r.get("name")) == norm(name) for r in rows):
			rows.append({"id": "default", "name": name, "_default": True})
		return rows

	def map_table(self, row):
		return DEFAULT_CATEGORY_TABLE if row.get("_default") else CATEGORY

	def key(self, row):
		return str(row["id"])

	def transform(self, ctx, row):
		name = text(row.get("name")) or text(row.get("code"))
		if not name:
			raise Fail(_("The course category has no name"))
		if row.get("_default"):
			ctx.used_default(
				_("Made from the setting Default Course Category, for courses HiGrade leaves without one")
			)
		return {"category_name": name[:140]}

	def match(self, ctx, row, values):
		return find_by_name("Course Category", "category_name", values["category_name"])


# ------------------------------------------------------------------ programmes and versions


class ProgrammeMapper(Mapper):
	step, order = 6, 30
	entity = "Programmes"
	source_table = PROGRAMME
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Programme"
	owned_fields = (
		"programme_name",
		"department",
		"degree",
		"duration",
		"duration_unit",
		"term_pattern",
		"credit_scheme",
		"is_active",
	)
	sample_fields = (
		("Code", "acronym", "programme_code"),
		("Name", "name", "programme_name"),
		("Duration", "duration", "duration"),
	)

	def transform(self, ctx, row):
		code = (text(row.get("acronym")) or "").upper()
		if not code:
			raise Fail(_("The programme has no acronym in HiGrade"))
		name = text(row.get("name")) or code
		department, academic = _unit_department(ctx, row.get("department_id"))
		if not department or not academic:
			raise Fail(_("The programme's department is not an academic department in HEIMS"))
		degree = ctx.need("academic_degree", row.get("degree_id"), _("Its degree"))
		duration = flt(row.get("duration"))
		if duration <= 0 and cint(row.get("no_of_semester")) > 0:
			duration = cint(row["no_of_semester"]) / 2
			ctx.used_default(
				_("Duration {0} years from its {1} semesters").format(duration, row["no_of_semester"])
			)
		if duration <= 0:
			raise Fail(_("The programme has no duration in HiGrade"))
		unit, fallback = ctx.settings.map("duration_unit", row.get("duration_type"))
		if fallback:
			ctx.used_default(_("Duration unit {0}").format(unit))
		pattern, fallback = ctx.settings.map("term_pattern", row.get("term_unit"))
		if fallback:
			ctx.used_default(_("Term pattern {0}").format(pattern))
		values = {
			"programme_code": code,
			"programme_name": name,
			"owner_scope": "Institution",
			"company": ctx.institution(),
			"department": department,
			"degree": degree,
			"duration": duration,
			"duration_unit": unit or "Years",
			"term_pattern": pattern or "Semester",
			"credit_scheme": _scheme(ctx),
			"is_active": 1 if row.get("active") else 0,
		}
		if not _is_new(degree):
			values["programme_level"] = frappe.db.get_value("Academic Qualification", degree, "degree_level")
		return values

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Programme", {"programme_code": values["programme_code"], "company": values["company"]}, "name"
		)


class ProgrammeVersionMapper(Mapper):
	step, order = 6, 40
	entity = "Programme Versions"
	source_table = VERSION
	source = SOURCE
	target_doctype = "Programme Version"
	# Status is not owned: it stays Draft here and step 10 moves it (FR-1256).
	owned_fields = ("effective_from_year", "minimum_credits", "credit_scheme")
	sample_fields = (
		("Version", "programme_version", "version_code"),
		("Start year", "start_date", "effective_from_year"),
		("Credits", "credit_score", "minimum_credits"),
	)

	def label(self, row):
		return f"{VERSION} #{row['id']} ({text(row.get('programme_version')) or ''})"

	def rows(self, ctx):
		return sorted(ctx.rows(VERSION), key=lambda r: (r.get("programme_id") or 0, r["id"]))

	def transform(self, ctx, row):
		prog = ctx.row(PROGRAMME, row.get("programme_id"))
		if not prog:
			raise Fail(_("The version has no programme in HiGrade"))
		programme = ctx.need(PROGRAMME, prog["id"], _("Its programme"))
		code = _versions(ctx)[row["id"]]
		if code != re.sub(r"\s+", "", (text(row.get("programme_version")) or "V1").upper()):
			ctx.used_default(_("Version code {0}: the code is used twice in the programme").format(code))

		year = year_of(row.get("start_date"))
		if not year:
			year = year_of(prog.get("established_year"))
			if year:
				ctx.used_default(_("Start year {0} from the programme's established year").format(year))
			else:
				# OQ-1214: the year the row was entered in HiGrade is the best evidence left.
				year = getdate(row["create_date"]).year if row.get("create_date") else None
				if not year:
					raise Fail(_("The version has no start year and the programme no established year"))
				ctx.used_default(
					_("Start year {0}: the year the version was entered in HiGrade").format(year)
				)

		credits = flt(row.get("credit_score"))
		if credits <= 0:
			credits = _curriculum_credits(ctx, row["id"])
			if credits > 0:
				ctx.used_default(_("Minimum credits {0}: the sum of its curriculum").format(credits))
		if credits <= 0:
			others = [
				flt(v.get("credit_score")) for v in ctx.index(VERSION, "programme_id").get(prog["id"], [])
			]
			credits = max(others or [0])
			if credits > 0:
				ctx.used_default(
					_("Minimum credits {0}: the largest of the programme's other versions").format(credits)
				)
		if credits <= 0:
			# OQ-1213: research versions have no credits in HiGrade; HEIMS needs a figure, the college corrects it.
			credits = flt(ctx.settings.get("minimum_credits_fallback", 1))
			if credits <= 0:
				raise Fail(
					_("The version has no credit score, no curriculum and no sibling version with credits")
				)
			ctx.used_default(
				_("Minimum credits {0} from the settings: HiGrade has no credits for the version").format(
					credits
				)
			)
		return {
			"programme": programme,
			"version_code": code,
			"effective_from_year": year,
			"basis": "Credit Based",
			"minimum_credits": credits,
			"credit_scheme": _scheme(ctx),
			"status": "Draft",
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Programme Version",
			{"programme": values["programme"], "version_code": values["version_code"]},
			"name",
		)


class AcademicLevelMapper(Mapper):
	"""One level per semester of each version (FR-1252)."""

	step, order = 6, 50
	entity = "Academic Levels"
	source_table = LEVEL_TABLE
	source = SOURCE
	target_doctype = "Academic Level"
	owned_fields = ("level_name", "sequence", "expected_term_type")

	def rows(self, ctx):
		out = []
		for v in sorted(ctx.rows(VERSION), key=lambda r: r["id"]):
			for n in range(1, _level_count(ctx, v) + 1):
				out.append({"id": f"{v['id']}-{n}", "version_id": v["id"], "level_no": n})
		return out

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("{0} #{1}, semester {2}").format(VERSION, row["version_id"], row["level_no"])

	def transform(self, ctx, row):
		version = ctx.need(VERSION, row["version_id"], _("Its programme version"))
		v = ctx.row(VERSION, row["version_id"])
		prog = ctx.row(PROGRAMME, v.get("programme_id")) or {}
		n = row["level_no"]
		pattern, _fb = ctx.settings.map("term_pattern", prog.get("term_unit"))
		if pattern == "Annual":
			name, term_type = _("Year {0}").format(n), "Any"
		elif pattern == "Semester":
			name, term_type = _("Semester {0}").format(n), "Odd" if n % 2 else "Even"
		else:
			name, term_type = _("{0} {1}").format(pattern or _("Term"), n), "Any"
		return {
			"programme_version": version,
			"level_no": n,
			"level_name": name,
			"sequence": n,
			"expected_term_type": term_type,
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Academic Level",
			{"programme_version": values["programme_version"], "level_no": values["level_no"]},
			"name",
		)


# ------------------------------------------------------------------ courses


class CourseMapper(Mapper):
	step, order = 6, 60
	entity = "Courses"
	source_table = COURSE
	source = SOURCE
	target_doctype = "Course"
	# Status is not owned: every course loads Active and step 10 sets the HiGrade-inactive ones (BR-1211).
	owned_fields = (
		"course_name",
		"department",
		"course_type",
		"course_category",
		"lecture_hours",
		"tutorial_hours",
		"practical_hours",
		"exam_hours",
		"introduction_year",
		"closure_year",
	)
	sample_fields = (
		("Code", "course_code", "course_code"),
		("Name", "name", "course_name"),
		("Lecture hours", "lecture_hrs", "lecture_hours"),
	)

	def label(self, row):
		return f"{COURSE} #{row['id']} ({text(row.get('course_code')) or text(row.get('name')) or ''})"

	def rows(self, ctx):
		canonical, _codes = _courses(ctx)
		# Each HEIMS course's own row first, so the rows merged into it find it already loaded.
		return sorted(ctx.rows(COURSE), key=lambda r: (canonical.get(r["id"]) != r["id"], r["id"]))

	def transform(self, ctx, row):
		canonical, codes = _courses(ctx)
		head = canonical.get(row["id"])
		if not head:
			raise Fail(_("The course has no course code in HiGrade"))
		if head != row["id"]:
			values = self._values(ctx, ctx.row(COURSE, head), codes[head])
			# The merged row reports nothing of its own: its course's defaults are on the course's row.
			ctx.defaults = []
			return values
		return self._values(ctx, row, codes[head])

	def _values(self, ctx, row, code):
		if code != (text(row.get("course_code")) or "").upper():
			ctx.used_default(
				_("Course code {0}: code {1} is used for another course with a different name").format(
					code, text(row.get("course_code"))
				)
			)
		department = self._department(ctx, row)
		course_type, fallback = ctx.settings.map("course_type", row.get("course_type"))
		if fallback:
			ctx.used_default(_("Course type {0}").format(course_type))

		if row.get("course_category_id"):
			category = ctx.need(CATEGORY, row["course_category_id"], _("Its course category"))
		else:
			category = _default_category(ctx)
			ctx.used_default(_("Course category {0}: none in HiGrade").format(_default_category_name(ctx)))

		lecture, tutorial, practical = (
			cint(row.get(f)) for f in ("lecture_hrs", "tutorial_hrs", "practical_hrs")
		)
		if not (lecture or tutorial or practical):
			credits = flt(row.get("credit_count")) or max(
				[c for (canon, _v), (c, _how) in _credit_pairs(ctx).items() if canon == row["id"]] or [0]
			)
			per = flt(ctx.settings.get("hours_per_credit", 15))
			if credits > 0:
				lecture = round(credits * per)
				ctx.used_default(
					_("Lecture hours {0}: {1} credits at {2} hours each").format(lecture, credits, per)
				)
			else:
				# HEIMS cannot offer a course without hours (A4 OQ-1234): cook them from the default credits.
				credits = flt(ctx.settings.get("default_credits", 2))
				lecture = round(credits * per)
				ctx.used_default(
					_(
						"Lecture hours {0}: HiGrade has no hours and no credits; {1} default credits at {2} hours"
					).format(lecture, credits, per)
				)

		values = {
			"course_code": code,
			"course_name": (text(row.get("name")) or code)[:140],
			"owner_scope": "Institution",
			"company": ctx.institution(),
			"department": department,
			"course_type": course_type or "Theory",
			"course_category": category,
			"status": "Active",
			"lecture_hours": lecture,
			"tutorial_hours": tutorial,
			"practical_hours": practical,
			"exam_hours": None,
			"introduction_year": year_of(row.get("start_year")),
			"closure_year": year_of(row.get("end_year")),
		}
		if values["course_type"] == "Practical":
			values["exam_hours"] = flt(ctx.settings.get("practical_exam_hours", 3))
			ctx.used_default(_("Exam hours {0} for a practical course").format(values["exam_hours"]))
		if (
			values["introduction_year"]
			and values["closure_year"]
			and values["closure_year"] < values["introduction_year"]
		):
			ctx.used_default(
				_("Closure year {0} dropped: before the introduction year").format(values["closure_year"])
			)
			values["closure_year"] = None
		return values

	def _department(self, ctx, row):
		reason = _("HiGrade has no department for it")
		if row.get("department_id"):
			try:
				department, academic = _unit_department(ctx, row["department_id"])
			except Fail as e:
				department, academic, reason = None, 0, e.reason
			if department and academic:
				return department
			if department:
				reason = _("its HiGrade department is not academic")
		canonical = _courses(ctx)[0]
		members = [cid for cid, head in canonical.items() if head == row["id"]]
		for cid in sorted(members):
			for cur in ctx.index(CURRICULUM, "course_id").get(cid, []):
				version = ctx.row(VERSION, cur.get("programme_version_id")) or {}
				department, academic = _programme_department(ctx, version.get("programme_id"))
				if department and academic:
					prog = ctx.row(PROGRAMME, version["programme_id"])
					ctx.used_default(
						_("Department from programme {0}: {1}").format(text(prog.get("acronym")), reason)
					)
					return department
		raise Fail(
			_("The course has no academic department: {0}, and no programme's curriculum uses it").format(
				reason
			)
		)

	def match(self, ctx, row, values):
		head = _canon(ctx, row["id"])
		if head and head != row["id"]:
			return ctx.target(COURSE, head)
		return frappe.db.get_value(
			"Course", {"course_code": values["course_code"], "company": values["company"]}, "name"
		)


class CourseCreditMapper(Mapper):
	"""Credits of a course in a version: a Course Credit row on the course (FR-1254)."""

	step, order = 6, 70
	entity = "Course Credits"
	source_table = CREDIT_TABLE
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Course Credit"
	owned_fields = ("credits",)

	def rows(self, ctx):
		return [
			{"id": f"{canon}-{vid}", "course_id": canon, "version_id": vid, "credits": credits, "how": how}
			for (canon, vid), (credits, how) in sorted(_credit_pairs(ctx).items())
		]

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("{0} #{1} in {2} #{3}").format(COURSE, row["course_id"], VERSION, row["version_id"])

	def transform(self, ctx, row):
		if row["how"] == "zero":
			in_cur = any(
				_canon(ctx, c.get("course_id")) == row["course_id"]
				for c in _curriculum_of(ctx, row["version_id"])
			)
			if not in_cur:
				raise Skip(_("Zero credits in HiGrade and not in the version's curriculum"))
			# HEIMS needs credits above 0; the curriculum row fails with the same reason.
			raise Fail(_("Zero credits in HiGrade for this version and the course has no credit count"))
		cooked = {
			"other_version": _("Credits {0} from the same course in another version: none for this version"),
			"hours": _("Credits {0} from the course's hours: none for this version"),
			"setting": _("Credits {0} from the setting Default Credits: HiGrade has none for the course"),
		}
		if row["how"] in cooked:
			ctx.used_default(cooked[row["how"]].format(row["credits"]))
		if row["how"] == "credit_count":
			ctx.used_default(
				_("Credits {0} from the course's credit count: none for this version").format(row["credits"])
			)
		return {
			"course": ctx.need(COURSE, row["course_id"], _("Its course")),
			"programme_version": ctx.need(VERSION, row["version_id"], _("Its programme version")),
			"credits": row["credits"],
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Course Credit",
			{
				"parenttype": "Course",
				"parent": values["course"],
				"programme_version": values["programme_version"],
			},
			"name",
		)

	def create(self, ctx, values):
		course = frappe.get_doc("Course", values["course"])
		course.append(
			"credits", {"programme_version": values["programme_version"], "credits": values["credits"]}
		)
		course.save()
		return course.credits[-1].name

	def update(self, ctx, name, values):
		course = frappe.get_doc("Course", values["course"])
		for r in course.credits:
			if r.name == name:
				if flt(r.credits) == flt(values["credits"]):
					return False
				r.credits = values["credits"]
				course.save()
				return True
		return False


# ------------------------------------------------------------------ curriculum and offerings


class CurriculumCourseMapper(Mapper):
	step, order = 6, 80
	entity = "Curriculum Courses"
	source_table = CURRICULUM
	source = SOURCE
	target_doctype = "Curriculum Course"
	owned_fields = ("academic_level", "end_level", "course_category", "paper_number", "enrolment_method")
	sample_fields = (("Semester", "semester_from", "academic_level"), ("Paper", "paper_no", "paper_number"))

	def rows(self, ctx):
		return sorted(ctx.rows(CURRICULUM), key=lambda r: r["id"])

	def _first(self, ctx):
		def build():
			first = {}
			for r in self.rows(ctx):
				first.setdefault((r.get("programme_version_id"), _canon(ctx, r.get("course_id"))), r["id"])
			return first

		return _cached(ctx, "curriculum_first", build)

	def transform(self, ctx, row):
		vid = row.get("programme_version_id")
		if not vid:
			raise Fail(_("The curriculum row has no programme version in HiGrade"))
		canon = _canon(ctx, row.get("course_id"))
		if not row.get("course_id"):
			raise Fail(_("The curriculum row has no course in HiGrade"))
		first = self._first(ctx).get((vid, canon))
		if first != row["id"]:
			raise Skip(
				_(
					"The course is in this version twice in HiGrade; loaded once, as curriculum row #{0}"
				).format(first)
			)
		version = ctx.need(VERSION, vid, _("Its programme version"))
		course = ctx.need(COURSE, row["course_id"], _("Its course"))
		if (canon, vid) not in _credit_pairs(ctx) or _credit_pairs(ctx)[(canon, vid)][1] == "zero":
			raise Fail(
				_("HiGrade has no credits for the course in this version and the course has no credit count")
			)
		ctx.need(CREDIT_TABLE, f"{canon}-{vid}", _("Its course credit"))
		start = cint(row.get("semester_from"))
		if start < 1:
			raise Fail(_("The curriculum row has no semester in HiGrade"))
		end = cint(row.get("semester_to"))
		level = ctx.need(LEVEL_TABLE, f"{vid}-{start}", _("Its semester"))
		end_level = ctx.need(LEVEL_TABLE, f"{vid}-{end}", _("Its last semester")) if end > start else None

		course_row = ctx.row(COURSE, row["course_id"]) or {}
		method, fallback = ctx.settings.map("enrolment_method", course_row.get("enrollment_method"))
		if fallback:
			ctx.used_default(_("Enrolment method {0}").format(method))
		category = None
		if row.get("course_category_id"):
			category = ctx.need(CATEGORY, row["course_category_id"], _("Its course category"))
		return {
			"programme_version": version,
			"course": course,
			"academic_level": level,
			"end_level": end_level,
			"course_category": category,
			"paper_number": text(row.get("paper_no")),
			"enrolment_method": method or "Direct",
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Curriculum Course",
			{"programme_version": values["programme_version"], "course": values["course"]},
			"name",
		)

	def update(self, ctx, name, values):
		# The category falls back to the course's when HiGrade has none for the row: keep what HEIMS filled in.
		if not values.get("course_category"):
			values = {k: v for k, v in values.items() if k != "course_category"}
		return super().update(ctx, name, values)


class ProgrammeOfferingMapper(Mapper):
	"""Versions that HiGrade batches use are offered at the college's campus (FR-1257)."""

	step, order = 6, 90
	entity = "Programme Offerings"
	source_table = OFFERING_TABLE
	source = SOURCE
	target_doctype = "Programme Offering"
	owned_fields = ("sanctioned_intake",)

	def rows(self, ctx):
		ids = sorted(
			{r.get("programme_version_id") for r in ctx.rows(BATCH_VERSION) if r.get("programme_version_id")}
		)
		return [{"id": vid} for vid in ids]

	def key(self, row):
		return str(row["id"])

	def label(self, row):
		return _("Offering of {0} #{1}").format(VERSION, row["id"])

	def transform(self, ctx, row):
		version = ctx.need(VERSION, row["id"], _("Its programme version"))
		campus = ctx.campus()
		if not campus:
			raise Fail(_("The college's campus is not in HEIMS (step 2)"))
		v = ctx.row(VERSION, row["id"]) or {}
		intake = self._intake(ctx, v.get("programme_id"))
		return {
			"programme_version": version,
			"campus": campus,
			"delivery_mode": "Full-time",
			"sanctioned_intake": intake,
			"is_active": 1,
		}

	def _intake(self, ctx, programme_id):
		best = None
		for r in ctx.index(STRENGTH, "programme_id").get(programme_id, []):
			year = ctx.row("academic_year", r.get("academic_year_id"))
			if not year or not cint(r.get("san_strength")):
				continue
			start = getdate(year["start_date"]) if year.get("start_date") else None
			if start and (best is None or start > best[0]):
				best = (start, cint(r["san_strength"]))
		return best[1] if best else None

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Programme Offering",
			{
				"programme_version": values["programme_version"],
				"campus": values["campus"],
				"delivery_mode": values["delivery_mode"],
			},
			"name",
		)


MAPPERS = [
	CreditSchemeMapper,
	CourseCategoryMapper,
	ProgrammeMapper,
	ProgrammeVersionMapper,
	AcademicLevelMapper,
	CourseMapper,
	CourseCreditMapper,
	CurriculumCourseMapper,
	ProgrammeOfferingMapper,
]
