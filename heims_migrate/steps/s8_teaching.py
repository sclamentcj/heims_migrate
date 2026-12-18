"""Step 8: teaching history (SPEC-012 amendment A4, FR-1267 to FR-1274).

For each HiGrade semester with teaching (2020-21 onwards on the pilot) it moves the term to Teaching, activates the
batches whose students sat in its groups, enrols each student in the term, offers the courses, forms the teaching
groups, assigns the faculty and registers the students. Class coordinators become Section Coordinators. Records load
in their normal state; step 10 completes and closes past terms (BR-1211).
"""

from collections import Counter

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

from heims_migrate.engine.mapper import Fail, Mapper, Skip, text
from heims_migrate.steps.s7_student import _division_map

GROUP = "staff_course_allocation"
OFFER = "academic_term"
LINE = "course_allocation_line"
SEAT = "academic_bound_class_student"
CLASS = "academic_class"
YTERM = "academic_year_term"
LOG = "res_partner_life_log"
PROGRAMME = "academic_programme"
COORDINATOR = "academic_class_teacher"
GROUP_CLASS = "academic_class_staff_course_allocation_rel"

SOURCE = {
	GROUP: [
		"cls_type",
		"term_id",
		"year_term_id",
		"course_id",
		"hrs",
		"workload_type",
		"start_date",
		"end_date",
	],
	OFFER: ["course_id", "year_term_id"],
	LINE: ["allocation_id", "staff_id", "hrs", "is_primary", "status", "start_date", "end_date"],
	SEAT: ["student_id", "active_class_id", "student_status"],
	CLASS: ["acronym", "name", "programme_id", "year"],
	YTERM: ["code", "name", "academic_year_id", "start_date", "end_date"],
	LOG: ["student_id", "admitted_academic_year_id", "academic_class_id"],
	PROGRAMME: ["term_unit"],
	COORDINATOR: ["academic_class_id", "staff_id", "start_date", "end_date", "status", "academic_year_id"],
}
RELATIONS = {GROUP_CLASS: ["staff_course_allocation_id", "academic_class_id"]}

IN_SCOPE = {"regular": "Section Based", "course_base": "Course Based"}
OUT_OF_SCOPE = {
	"mentoring": _("Mentoring group: loaded by a later Mentoring step"),
	"addon_based": _("Add-on course group: out of scope (BR-1219)"),
	"group_base": _("Group-based allocation: not loaded (BR-1219)"),
}
WORKLOAD = {"regular": "Single", "split": "Split", "combined": "Combined"}
ACTIVATION_TABLE = "batch_term_activation"
ENROLMENT_TABLE = "term_enrolment"
TERM_COURSE_TABLE = "term_course"
STATUS_TABLE = "term_teaching"


def _cached(ctx, key, build):
	key = ("s8", key)
	if key not in ctx.cache:
		ctx.cache[key] = build()
	return ctx.cache[key]


# ------------------------------------------------------------------ pure rules (unit tested)


def semester_level(year_of_study, term_code, annual=False):
	"""Level number of a class in a term: year y is semester 2y-1 in an ODD term and 2y in an EVEN term; an
	Annual programme counts years (FR-1268)."""
	y = int(year_of_study or 0)
	if y < 1:
		return None
	if annual:
		return y
	return 2 * y if (term_code or "").upper().startswith("EVEN") else 2 * y - 1


def majority(values):
	"""The most common value; ties go to the smallest, so a re-run picks the same one."""
	counts = Counter(v for v in values if v is not None)
	if not counts:
		return None
	return sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))[0][0]


def share_hours(hours, total):
	"""Hours of several teachers scaled to add up to `total` (OQ-1230), two decimals, the rounding left on the last."""
	hours = [flt(h) or 1 for h in hours]
	whole = sum(hours)
	out = [round(h * total / whole, 2) for h in hours]
	if out:
		out[-1] = round(total - sum(out[:-1]), 2)
	return out


# ------------------------------------------------------------------ HiGrade groups, students and placements


def _terms(ctx):
	"""{year-term id: row}, oldest first."""
	return _cached(
		ctx,
		"terms",
		lambda: {
			t["id"]: t
			for t in sorted(ctx.rows(YTERM), key=lambda t: (str(t.get("start_date") or ""), t["id"]))
		},
	)


def _term_order(ctx, term_id):
	return list(_terms(ctx)).index(term_id) if term_id in _terms(ctx) else 10**6


def _course_of(ctx, g):
	"""HiGrade course id of a group: its offering's, else its own."""
	offer = ctx.row(OFFER, g.get("term_id")) or {}
	return offer.get("course_id") or g.get("course_id")


def _classes(ctx):
	def build():
		out = {}
		for r in ctx.relation(GROUP_CLASS):
			out.setdefault(r["staff_course_allocation_id"], []).append(r["academic_class_id"])
		return {k: sorted(v) for k, v in out.items()}

	return _cached(ctx, "classes", build)


def _groups(ctx):
	"""{group id: dict} for every HiGrade allocation, with the term, course and classes step 8 uses."""

	def build():
		out = {}
		classes = _classes(ctx)
		for g in sorted(ctx.rows(GROUP), key=lambda r: r["id"]):
			kind = (text(g.get("cls_type")) or "").lower()
			course_hid = _course_of(ctx, g)
			out[g["id"]] = {
				"id": g["id"],
				"kind": kind,
				"term": g.get("year_term_id"),
				"course_hid": course_hid,
				"course": ctx.target("academic_course", course_hid),
				"classes": classes.get(g["id"], []),
				"workload": WORKLOAD.get((text(g.get("workload_type")) or "regular").lower(), "Single"),
				"hrs": flt(g.get("hrs")),
			}
		return out

	return _cached(ctx, "groups", build)


def _kept(ctx):
	"""{group id: the group it loads as}. A second regular group of the same term, course and classes (a twin from a
	repeated HiGrade offering) loads as the first (OQ-1229)."""

	def build():
		first, out = {}, {}
		for gid, g in _groups(ctx).items():
			if g["kind"] not in IN_SCOPE:
				continue
			key = (g["term"], g["course"] or f"#{g['course_hid']}", tuple(g["classes"]))
			if g["kind"] == "regular" and g["classes"]:
				out[gid] = first.setdefault(key, gid)
			else:
				out[gid] = gid
		return out

	return _cached(ctx, "kept", build)


def _seats(ctx):
	"""HiGrade student rows of the in-scope groups, by group."""

	def build():
		out = {}
		groups = _groups(ctx)
		for s in ctx.rows(SEAT):
			g = groups.get(s.get("active_class_id"))
			if g and g["kind"] in IN_SCOPE and s.get("student_id"):
				out.setdefault(g["id"], []).append(s)
		return out

	return _cached(ctx, "seats", build)


def _active(seat):
	return (text(seat.get("student_status")) or "active").lower() != "inactive"


def _pe_info(ctx):
	"""{HiGrade student id: (programme enrolment, batch, version)} from what step 7 loaded."""

	def build():
		rows = frappe.get_all(
			"Programme Enrolment", fields=["name", "academic_batch", "programme_version"], limit_page_length=0
		)
		by_name = {r.name: r for r in rows}
		out = {}
		for sid in {s["student_id"] for seats in _seats(ctx).values() for s in seats} | {
			r.get("student_id") for r in ctx.rows(LOG)
		}:
			pe = by_name.get(ctx.target("programme_enrolment", sid))
			if pe:
				out[sid] = (pe.name, pe.academic_batch, pe.programme_version)
		return out

	return _cached(ctx, "pe_info", build)


def _life_class(ctx, student_id, year_id):
	for r in ctx.index(LOG, "student_id").get(student_id, []):
		if r.get("admitted_academic_year_id") == year_id and r.get("academic_class_id"):
			return r["academic_class_id"]
	return None


def _annual(ctx, class_id):
	prog = ctx.row(PROGRAMME, (ctx.row(CLASS, class_id) or {}).get("programme_id")) or {}
	pattern, _fb = ctx.settings.map("term_pattern", prog.get("term_unit"))
	return pattern == "Annual"


def _placements(ctx):
	"""{(student id, term id): placement}: the class the student sat in that term (their regular group's, else
	their yearly class), its level number and division, and their batch."""

	def build():
		groups, terms, info = _groups(ctx), _terms(ctx), _pe_info(ctx)
		votes = {}
		for gid, seats in _seats(ctx).items():
			g = groups[gid]
			for s in seats:
				key = (s["student_id"], g["term"])
				v = votes.setdefault(key, Counter())
				if g["kind"] == "regular":
					for c in g["classes"]:
						# Active rows count more, so a student moved to another class lands in the new one.
						v[c] += 1000 if _active(s) else 1
		out = {}
		divisions = _division_map(ctx)
		for (sid, term_id), v in sorted(votes.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
			term = terms.get(term_id) or {}
			cls = sorted(v.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if v else None
			how = "group"
			if not cls:
				cls, how = _life_class(ctx, sid, term.get("academic_year_id")), "year"
			cls_row = ctx.row(CLASS, cls) or {}
			level = (
				semester_level(cls_row.get("year"), text(term.get("code")), _annual(ctx, cls))
				if cls
				else None
			)
			pe = info.get(sid)
			out[(sid, term_id)] = {
				"student": sid,
				"term": term_id,
				"class": cls,
				"how": how,
				"level_no": level,
				"division": divisions.get(cls, "A") if cls else None,
				"pe": pe[0] if pe else None,
				"batch": pe[1] if pe else None,
				"version": pe[2] if pe else None,
			}
		return out

	return _cached(ctx, "placements", build)


def _activation_levels(ctx):
	"""{(batch, term id): level number}: the level most of the batch's students sat at in the term."""

	def build():
		votes = {}
		for p in _placements(ctx).values():
			if p["batch"] and p["level_no"]:
				votes.setdefault((p["batch"], p["term"]), []).append(p["level_no"])
		return {k: majority(v) for k, v in votes.items()}

	return _cached(ctx, "activation_levels", build)


def _class_batch(ctx):
	"""{(class id, term id): batch} that most of a class's students belong to in a term."""

	def build():
		votes = {}
		for p in _placements(ctx).values():
			if p["class"] and p["batch"]:
				votes.setdefault((p["class"], p["term"]), []).append(p["batch"])
		return {k: majority(v) for k, v in votes.items()}

	return _cached(ctx, "class_batch", build)


# ------------------------------------------------------------------ HEIMS lookups


def _levels(ctx):
	return _cached(
		ctx,
		"levels",
		lambda: {
			(r.programme_version, r.level_no): r.name
			for r in frappe.get_all(
				"Academic Level", fields=["name", "programme_version", "level_no"], limit_page_length=0
			)
		},
	)


def _sections(ctx):
	def build():
		out = {}
		for r in frappe.get_all(
			"Section",
			fields=["name", "academic_batch", "section_code"],
			order_by="section_code",
			limit_page_length=0,
		):
			out.setdefault(r.academic_batch, {})[(r.section_code or "").upper()] = r.name
		return out

	return _cached(ctx, "sections", build)


def _section_for(ctx, batch, division):
	"""(section, default text or None) of a batch for a class division."""
	have = _sections(ctx).get(batch, {})
	if division and division.upper() in have:
		return have[division.upper()], None
	if not have:
		return None, None
	code = sorted(have)[0]
	return have[code], _("Placed in section {0}: batch {1} has no section {2}").format(code, batch, division)


def _courses(ctx):
	return _cached(
		ctx,
		"courses",
		lambda: {
			r.name: r
			for r in frappe.get_all("Course", fields=["name", "status", "total_hours"], limit_page_length=0)
		},
	)


def _curriculum(ctx):
	return _cached(
		ctx,
		"curriculum",
		lambda: {
			(r.programme_version, r.course): r.enrolment_method
			for r in frappe.get_all(
				"Curriculum Course",
				fields=["programme_version", "course", "enrolment_method"],
				limit_page_length=0,
			)
		},
	)


def _term_dates(ctx, term):
	return _cached(
		ctx,
		("term_dates", term),
		lambda: frappe.db.get_value("Academic Term", term, ["start_date", "end_date"]),
	)


def _clamp(value, low, high):
	value = getdate(value) if value else None
	if not value:
		return None
	return min(max(value, getdate(low)), getdate(high))


def _level_name(ctx, version, level_no):
	return _levels(ctx).get((version, level_no))


def _in_scope(ctx, gid):
	"""The group a row of group `gid` loads into, or raise Skip/Fail."""
	g = _groups(ctx).get(gid)
	if not g:
		raise Fail(_("The teaching group is not in HiGrade"))
	if g["kind"] not in IN_SCOPE:
		raise Skip(OUT_OF_SCOPE.get(g["kind"], _("Group type {0} is not loaded").format(g["kind"] or "?")))
	return _kept(ctx)[gid]


# ------------------------------------------------------------------ terms


class TermTeachingMapper(Mapper):
	"""Terms with HiGrade teaching move Planned → Registration Open → Teaching (FR-1267)."""

	step, order = 8, 10
	entity = "Terms in teaching"
	source_table = STATUS_TABLE
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Academic Term"
	owned_fields = ("status",)

	def rows(self, ctx):
		used = {_groups(ctx)[k]["term"] for k in set(_kept(ctx).values())}
		return [{"id": t} for t in _terms(ctx) if t in used]

	def label(self, row):
		return f"{YTERM} #{row['id']}"

	def transform(self, ctx, row):
		term = ctx.need(YTERM, row["id"], _("The term"))
		return {"academic_term": term, "status": "Teaching"}

	def match(self, ctx, row, values):
		return values["academic_term"]

	def create(self, ctx, values):
		raise Fail(_("The term is not in HEIMS"))

	def update(self, ctx, name, values):
		doc = frappe.get_doc("Academic Term", name)
		path = {"Planned": ("Registration Open", "Teaching"), "Registration Open": ("Teaching",)}.get(
			doc.status
		)
		if not path:
			# Teaching or later (step 10 closes past terms): nothing to move.
			return False
		for status in path:
			doc = frappe.get_doc("Academic Term", name)
			doc.status = status
			doc.flags.reason = _("Migrated from HiGrade: the term has teaching history")
			doc.save()
		return True


# ------------------------------------------------------------------ batch activations and term enrolments


class ActivationMapper(Mapper):
	"""One activation per batch and term whose students sat in its groups, Active (FR-1268)."""

	step, order = 8, 20
	entity = "Batch term activations"
	source_table = ACTIVATION_TABLE
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Academic Batch Term Activation"

	def rows(self, ctx):
		keys = sorted(_activation_levels(ctx), key=lambda k: (_term_order(ctx, k[1]), k[0]))
		return [{"id": f"{batch}|{term}", "batch": batch, "term": term} for batch, term in keys]

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("Batch {0} in {1} #{2}").format(row["batch"], YTERM, row["term"])

	def transform(self, ctx, row):
		term = ctx.need(YTERM, row["term"], _("The term"))
		ctx.need(STATUS_TABLE, row["term"], _("The term moved to Teaching"))
		version = frappe.db.get_value("Academic Batch", row["batch"], "programme_version")
		level_no = _activation_levels(ctx)[(row["batch"], row["term"])]
		level = _level_name(ctx, version, level_no)
		if not level:
			raise Fail(_("Semester {0} is not a level of {1}").format(level_no, version))
		return {
			"academic_batch": row["batch"],
			"academic_term": term,
			"academic_level": level,
			"status": "Active",
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Academic Batch Term Activation",
			{"academic_batch": values["academic_batch"], "academic_term": values["academic_term"]},
			"name",
		)

	def create(self, ctx, values):
		doc = frappe.get_doc({"doctype": self.target_doctype, **values, "status": "Registration Open"})
		# History is loaded long after HiGrade's windows closed (OQ-1226).
		doc.flags.ignore_window = True
		doc.insert()
		doc.status = "Active"
		doc.save()
		return doc.name

	def update(self, ctx, name, values):
		return False


class TermEnrolmentMapper(Mapper):
	"""Each student in a term's groups is enrolled in the term, in the section of their class (FR-1268)."""

	step, order = 8, 30
	entity = "Term enrolments"
	source_table = ENROLMENT_TABLE
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Term Enrolment"

	def rows(self, ctx):
		keys = sorted(_placements(ctx), key=lambda k: (_term_order(ctx, k[1]), k[0]))
		return [{"id": f"{sid}-{term}", "student": sid, "term": term} for sid, term in keys]

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("hgp_student #{0} in {1} #{2}").format(row["student"], YTERM, row["term"])

	def transform(self, ctx, row):
		p = _placements(ctx)[(row["student"], row["term"])]
		pe = ctx.need("programme_enrolment", row["student"], _("The student's programme enrolment"))
		if not p["batch"]:
			raise Fail(
				_("The student's programme enrolment is not in HEIMS"),
				waits_for=f"hgp_student #{row['student']}",
			)
		if not p["class"]:
			raise Fail(_("The student has no class in HiGrade for this term"))
		if p["how"] == "year":
			ctx.used_default(_("Class from the student's yearly record: no regular group in the term"))
		act = ctx.need(ACTIVATION_TABLE, f"{p['batch']}|{row['term']}", _("The batch's activation"))
		level = _level_name(ctx, p["version"], p["level_no"])
		if not level:
			raise Fail(_("Semester {0} is not a level of {1}").format(p["level_no"], p["version"]))
		section, note = _section_for(ctx, p["batch"], p["division"])
		if note:
			ctx.used_default(note)
		term = ctx.need(YTERM, row["term"], _("The term"))
		start, _end = _term_dates(ctx, term)
		return {
			"programme_enrolment": pe,
			"academic_batch": p["batch"],
			"batch_term_activation": act,
			"academic_level": level,
			"section": section,
			"status": "Enrolled",
			"enrolled_on": start,
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Term Enrolment",
			{
				"programme_enrolment": values["programme_enrolment"],
				"batch_term_activation": values["batch_term_activation"],
			},
			"name",
		)

	def create(self, ctx, values):
		doc = frappe.get_doc({"doctype": self.target_doctype, **values})
		doc.insert(ignore_permissions=True)
		return doc.name

	def update(self, ctx, name, values):
		# Section and status change only through HEIMS's own actions (Change Section, step 10).
		return False


# ------------------------------------------------------------------ term courses and teaching groups


def _term_course_key(ctx, gid):
	g = _groups(ctx)[gid]
	return f"{g['term']}-{g['course']}" if g["course"] else None


class TermCourseMapper(Mapper):
	"""One Term Course per term and course, at the college campus (FR-1269)."""

	step, order = 8, 40
	entity = "Term courses"
	source_table = TERM_COURSE_TABLE
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Term Course"

	def rows(self, ctx):
		out = {}
		for gid in sorted(set(_kept(ctx).values())):
			key = _term_course_key(ctx, gid)
			if key:
				out.setdefault(
					key,
					{
						"id": key,
						"term": _groups(ctx)[gid]["term"],
						"course": _groups(ctx)[gid]["course"],
						"groups": [],
					},
				)
		for gid, kept in _kept(ctx).items():
			key = _term_course_key(ctx, kept)
			if key:
				out[key]["groups"].append(gid)
		return sorted(out.values(), key=lambda r: (_term_order(ctx, r["term"]), r["course"]))

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("{0} in {1} #{2}").format(row["course"], YTERM, row["term"])

	def transform(self, ctx, row):
		term = ctx.need(YTERM, row["term"], _("The term"))
		course = _courses(ctx).get(row["course"])
		if not course:
			raise Fail(_("The course is not in HEIMS"))
		if course.status != "Active":
			raise Fail(_("Course {0} is {1}").format(row["course"], course.status))
		if not flt(course.total_hours):
			raise Fail(_("Course {0} has no hours, so HEIMS cannot offer it").format(row["course"]))
		campus = ctx.campus()
		if not campus:
			raise Fail(_("The college's campus is not in HEIMS (step 2)"))
		placements = _placements(ctx)
		batches = set()
		for gid in row["groups"]:
			for s in _seats(ctx).get(gid, []):
				p = placements.get((s["student_id"], row["term"]))
				if p and p["batch"]:
					batches.add(p["batch"])
		audience, outside = [], []
		for batch in sorted(batches):
			level_no = _activation_levels(ctx).get((batch, row["term"]))
			version = frappe.db.get_value("Academic Batch", batch, "programme_version")
			method = _curriculum(ctx).get((version, row["course"]))
			level = _level_name(ctx, version, level_no)
			if not method or not level:
				outside.append(batch)
				continue
			ctx.need(ACTIVATION_TABLE, f"{batch}|{row['term']}", _("The batch's activation"))
			audience.append({"academic_batch": batch, "academic_level": level, "enrolment_method": method})
		if outside:
			# Their students are still registered; HEIMS needs the course in a batch's curriculum for a row (OQ-1232).
			ctx.used_default(
				_("No audience row for {0}: the course is not in the batch's curriculum").format(
					", ".join(outside)
				)[:900]
			)
		return {
			"academic_term": term,
			"course": row["course"],
			"company": ctx.institution(),
			"campus": campus,
			"status": "Planned",
			"enrolment_method": audience[0]["enrolment_method"] if audience else "Direct",
			"audience": audience,
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Term Course",
			{
				"academic_term": values["academic_term"],
				"course": values["course"],
				"campus": values["campus"],
			},
			"name",
		)

	def update(self, ctx, name, values):
		# Audience rows are fixed once students are registered; HEIMS's own screens change them after.
		return False


def _active_lines(ctx, kept):
	"""Active HiGrade faculty lines of a group and its twins, one per teacher, oldest first."""

	def build():
		out = {}
		for line in sorted(ctx.rows(LINE), key=lambda r: r["id"]):
			k = _kept(ctx).get(line.get("allocation_id"))
			if k and (text(line.get("status")) or "active").lower() == "active" and line.get("staff_id"):
				lines = out.setdefault(k, [])
				if all(x["staff_id"] != line["staff_id"] for x in lines):
					lines.append(line)
		return out

	return _cached(ctx, "active_lines", build).get(kept, [])


def _group_workload(ctx, kept):
	g = _groups(ctx)[kept]
	if g["workload"] == "Single" and len(_active_lines(ctx, kept)) > 1:
		return "Split", True
	return g["workload"], False


def _group_hours(ctx, kept):
	"""(hours a week, default text or None): HiGrade's, capped at the course's (FR-1270)."""
	g = _groups(ctx)[kept]
	course_hours = flt((_courses(ctx).get(g["course"]) or {}).get("total_hours"))
	if not g["hrs"]:
		return course_hours, None
	if course_hours and g["hrs"] > course_hours:
		return course_hours, _("{0} hours a week capped at the course's {1}").format(g["hrs"], course_hours)
	return g["hrs"], None


def _group_codes(ctx):
	"""{kept group id: code}: the section letter for a regular group; G1, G2… for the course-based groups of a
	term course, in HiGrade order."""

	def build():
		out, n = {}, Counter()
		for gid in sorted(set(_kept(ctx).values())):
			g = _groups(ctx)[gid]
			if g["kind"] == "course_base":
				n[_term_course_key(ctx, gid)] += 1
				out[gid] = f"G{n[_term_course_key(ctx, gid)]}"
			else:
				divisions = _division_map(ctx)
				out[gid] = "".join(sorted({divisions.get(c, "A") for c in g["classes"]})) or "A"
		return out

	return _cached(ctx, "group_codes", build)


class TeachingGroupMapper(Mapper):
	"""One Teaching Group per HiGrade regular or course-based group (FR-1270)."""

	step, order = 8, 50
	entity = "Teaching groups"
	source_table = GROUP
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Teaching Group"

	def rows(self, ctx):
		groups = _groups(ctx)
		return sorted(ctx.rows(GROUP), key=lambda r: (_term_order(ctx, groups[r["id"]]["term"]), r["id"]))

	def label(self, row):
		return f"{GROUP} #{row['id']} ({text(row.get('cls_type')) or '?'})"

	def transform(self, ctx, row):
		kept = _in_scope(ctx, row["id"])
		g = _groups(ctx)[row["id"]]
		if kept != row["id"]:
			raise Skip(
				_(
					"Repeated HiGrade group of the same course, term and class: its students and faculty load into group #{0}"
				).format(kept)
			)
		if not g["course"]:
			raise Fail(
				_("The group's course is not migrated"), waits_for=f"academic_course #{g['course_hid']}"
			)
		term_course = ctx.need(TERM_COURSE_TABLE, _term_course_key(ctx, kept), _("Its term course"))
		workload, split = _group_workload(ctx, kept)
		if split:
			ctx.used_default(
				_("Single workload with {0} teachers: loaded as Split").format(len(_active_lines(ctx, kept)))
			)
		hours, note = _group_hours(ctx, kept)
		if note:
			ctx.used_default(note)
		group_type = IN_SCOPE[g["kind"]]
		sections = []
		if group_type == "Section Based":
			year_id = (_terms(ctx).get(g["term"]) or {}).get("academic_year_id")
			for c in g["classes"]:
				batch = _class_batch(ctx).get((c, g["term"])) or _year_class_batch(ctx).get((c, year_id))
				section, snote = (
					_section_for(ctx, batch, _division_map(ctx).get(c, "A")) if batch else (None, None)
				)
				if snote:
					ctx.used_default(snote)
				if section and section not in sections:
					sections.append(section)
			if not sections:
				# A HiGrade group nobody sat in, whose class has no students in HEIMS that term or year: keep its faculty
				# and hours as a course-based group (Product Owner: cook rather than lose, 2026-12-15).
				group_type = "Course Based"
				ctx.used_default(
					_(
						"Loaded as a course-based group without a section: no student of its class is in HEIMS that term"
					)
				)
		values = {
			"term_course": term_course,
			"group_code": self._free_code(ctx, row, term_course, _group_codes(ctx)[kept], sections),
			"group_type": group_type,
			"workload_type": workload,
			"status": "Open",
			"sections": [{"section": s} for s in sections],
		}
		if g["hrs"]:
			values["components"] = [{"component": "Lecture", "hours_per_week": hours}]
		return values

	def _free_code(self, ctx, row, term_course, code, sections):
		"""HEIMS names a group <course>-<code>-<term code> and the term code (ODD, EVEN) carries no year, adding the
		batch once on a clash. The same course taught to the same batch in a third year would clash again, so the
		code gets a number (A2, A3…), listed as a Default. A group already migrated keeps its code."""
		existing = ctx.target(GROUP, row["id"])
		if existing and not existing.startswith("(new "):
			return frappe.db.get_value("Teaching Group", existing, "group_code") or code
		if ctx.mode == "Check":
			return code
		course, term = frappe.db.get_value("Term Course", term_course, ["course", "academic_term"])
		term_code = frappe.db.get_value("Academic Term", term, "term_code")
		own = frappe.db.get_value("Section", sections[0], "academic_batch") if sections else None
		own = own or frappe.db.get_value(
			"Term Course Audience", {"parent": term_course, "parenttype": "Term Course"}, "academic_batch"
		)
		candidate, n = code, 1
		while True:
			name = f"{course}-{candidate.upper()}-{term_code}"
			if not frappe.db.exists("Teaching Group", name) or not frappe.db.exists(
				"Teaching Group", f"{name}-{own or term_course}"
			):
				break
			n += 1
			candidate = f"{code}{n}"
		if candidate != code:
			ctx.used_default(
				_("Group code {0}: {1} is taken by the same course in another year's {2} term").format(
					candidate, code, term_code
				)
			)
		return candidate

	def match(self, ctx, row, values):
		names = frappe.get_all(
			"Teaching Group",
			{"term_course": values["term_course"], "group_code": values["group_code"].upper()},
			pluck="name",
		)
		want = {s["section"] for s in values["sections"]}
		for name in names:
			have = set(frappe.get_all("Teaching Group Section", {"parent": name}, pluck="section"))
			if have == want:
				return name
		return None

	def update(self, ctx, name, values):
		return False


# ------------------------------------------------------------------ faculty


class TeachingAssignmentMapper(Mapper):
	"""Each HiGrade faculty line becomes a Teaching Assignment (FR-1271, BR-1220)."""

	step, order = 8, 60
	entity = "Teaching assignments"
	source_table = LINE
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Teaching Assignment"

	def rows(self, ctx):
		groups = _groups(ctx)
		return sorted(
			ctx.rows(LINE),
			key=lambda r: (_term_order(ctx, (groups.get(r.get("allocation_id")) or {}).get("term")), r["id"]),
		)

	def label(self, row):
		return f"{LINE} #{row['id']} ({GROUP} #{row.get('allocation_id')})"

	def transform(self, ctx, row):
		kept = _in_scope(ctx, row.get("allocation_id"))
		group = ctx.need(GROUP, kept, _("Its teaching group"))
		g = _groups(ctx)[kept]
		staff = row.get("staff_id")
		employee = ctx.need("hr_employee", staff, _("The teacher"))
		if not ctx.target("hr_employee:faculty", staff):
			raise Fail(_("The teacher is not Faculty in HEIMS (no Faculty Profile)"))
		active = (text(row.get("status")) or "active").lower() == "active"
		lines = _active_lines(ctx, kept)
		if active and not any(x["id"] == row["id"] for x in lines):
			raise Skip(_("The teacher already teaches this group (repeated HiGrade line)"))
		term = ctx.need(YTERM, g["term"], _("The term"))
		start, end = _term_dates(ctx, term)
		hours, _note = _group_hours(ctx, kept)
		mine = flt(row.get("hrs")) or hours
		workload, split = _group_workload(ctx, kept)
		if active:
			primary = next((x["id"] for x in lines if x.get("is_primary")), None)
			if not primary:
				primary = lines[0]["id"]
				if row["id"] == primary:
					ctx.used_default(_("Primary: HiGrade marks no teacher of the group as primary"))
			role = "Primary" if row["id"] == primary else "Co-teacher"
			if split:
				mine = share_hours([flt(x.get("hrs")) or hours for x in lines], hours)[
					[x["id"] for x in lines].index(row["id"])
				]
				ctx.used_default(
					_("{0} of the group's {1} hours a week: shared among its teachers").format(mine, hours)
				)
			elif workload == "Split":
				total = sum(flt(x.get("hrs")) or hours for x in lines)
				if total > hours:
					mine = share_hours([flt(x.get("hrs")) or hours for x in lines], hours)[
						[x["id"] for x in lines].index(row["id"])
					]
					ctx.used_default(
						_("{0} hours a week: the teachers' hours were above the group's").format(mine)
					)
			elif mine > hours:
				ctx.used_default(_("{0} hours a week capped at the group's {1}").format(mine, hours))
				mine = hours
			from_date, to_date, status = start, end, "Active"
		else:
			role = "Primary" if row.get("is_primary") else "Co-teacher"
			mine = min(mine, hours) if hours else mine
			from_date = _clamp(row.get("start_date"), start, end) or getdate(start)
			to_date = max(_clamp(row.get("end_date"), start, end) or getdate(end), from_date)
			status = "Ended"
		if not mine:
			raise Fail(_("The line and its group have no hours"))
		return {
			"teaching_group": group,
			"employee": employee,
			"academic_term": term,
			"role": role,
			"component": "Lecture",
			"planned_hours": mine,
			"from_date": from_date,
			"to_date": to_date,
			"status": status,
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Teaching Assignment",
			{
				"teaching_group": values["teaching_group"],
				"employee": values["employee"],
				"status": values["status"],
			},
			"name",
		)

	def create(self, ctx, values):
		doc = frappe.get_doc({"doctype": self.target_doctype, **values})
		# History, not a new allocation: no approval, no workload cap (BR-1220).
		doc.flags.system = True
		doc.insert()
		return doc.name

	def update(self, ctx, name, values):
		return False


# ------------------------------------------------------------------ registrations


def _first_seat(ctx):
	"""{(term course key, student id): seat id}: the row that registers a student in a course for a term. Active
	rows first, then HiGrade order (FR-1272: a repeated pair loads once; HEIMS allows one registration per course)."""

	def build():
		out = {}
		seats = [(s, gid) for gid, rows in _seats(ctx).items() for s in rows]
		for s, gid in sorted(seats, key=lambda x: (not _active(x[0]), x[0]["id"])):
			key = _term_course_key(ctx, _kept(ctx)[gid])
			if key:
				out.setdefault((key, s["student_id"]), s["id"])
		return out

	return _cached(ctx, "first_seat", build)


class CourseRegistrationMapper(Mapper):
	"""Each student row of a regular or course-based group becomes a Course Registration (FR-1272)."""

	step, order = 8, 70
	entity = "Course registrations"
	source_table = SEAT
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Course Registration"

	def rows(self, ctx):
		groups = _groups(ctx)
		return sorted(
			ctx.rows(SEAT),
			key=lambda r: (
				_term_order(ctx, (groups.get(r.get("active_class_id")) or {}).get("term")),
				r["id"],
			),
		)

	def label(self, row):
		return f"{SEAT} #{row['id']} (hgp_student #{row.get('student_id')})"

	def transform(self, ctx, row):
		kept = _in_scope(ctx, row.get("active_class_id"))
		g = _groups(ctx)[kept]
		key = _term_course_key(ctx, kept)
		if not key:
			raise Fail(
				_("The group's course is not migrated"), waits_for=f"academic_course #{g['course_hid']}"
			)
		first = _first_seat(ctx).get((key, row["student_id"]))
		if first != row["id"]:
			raise Skip(_("Already registered in this course for the term, by HiGrade row #{0}").format(first))
		values = {
			"term_enrolment": ctx.need(
				ENROLMENT_TABLE, f"{row['student_id']}-{g['term']}", _("The student's term enrolment")
			),
			"term_course": ctx.need(TERM_COURSE_TABLE, key, _("Its term course")),
			"teaching_group": ctx.need(GROUP, kept, _("Its teaching group")),
			"attempt_type": "Regular",
			"status": "Registered",
		}
		if not _active(row):
			values.update(status="Dropped", drop_reason=_("Inactive in HiGrade"))
		return values

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Course Registration",
			{"term_enrolment": values["term_enrolment"], "term_course": values["term_course"]},
			"name",
		)

	def create(self, ctx, values):
		doc = frappe.get_doc({"doctype": self.target_doctype, **values})
		# History: no registration window, prerequisite or elective-pool rule applies (seat limits still do).
		doc.flags.system = True
		doc.flags.ignore_prerequisites = True
		doc.insert(ignore_permissions=True)
		return doc.name

	def update(self, ctx, name, values):
		return False


# ------------------------------------------------------------------ section coordinators


def _year_class_batch(ctx):
	"""{(class id, year id): batch} that most students of a class belong to in a year (from yearly records)."""

	def build():
		votes, info = {}, _pe_info(ctx)
		for r in ctx.rows(LOG):
			pe = info.get(r.get("student_id"))
			if pe and r.get("academic_class_id"):
				votes.setdefault((r["academic_class_id"], r.get("admitted_academic_year_id")), []).append(
					pe[1]
				)
		return {k: majority(v) for k, v in votes.items()}

	return _cached(ctx, "year_class_batch", build)


def coordinator_periods(rows):
	"""{row id: (from, to, how)} for class-coordinator rows: HEIMS lets nobody coordinate two sections, or one
	section twice, at the same time, while HiGrade handovers overlap. A row that overlaps the same person's next one
	ends the day before it starts (how "trimmed"); a row lying inside a longer one of the same person is "inside"
	(skipped). `rows`: dicts with id, staff_id, start_date, end_date."""
	far = getdate("9999-12-31")
	out, by_staff = {}, {}
	for r in rows:
		if r.get("start_date"):
			by_staff.setdefault(r.get("staff_id"), []).append(r)
	for staff_rows in by_staff.values():
		spans = sorted(
			(getdate(r["start_date"]), getdate(r["end_date"]) if r.get("end_date") else far, r["id"])
			for r in staff_rows
		)
		inside = set()
		for a in spans:
			for b in spans:
				if (
					b[2] != a[2]
					and b[0] <= a[0]
					and b[1] >= a[1]
					and (b[0], -b[1].toordinal(), b[2]) < (a[0], -a[1].toordinal(), a[2])
				):
					inside.add(a[2])
					break
		kept = [x for x in spans if x[2] not in inside]
		for i, (start, end, rid) in enumerate(kept):
			how = None
			if i + 1 < len(kept) and end >= kept[i + 1][0]:
				end, how = add_days(kept[i + 1][0], -1), "trimmed"
			out[rid] = (start, None if end == far else end, how)
		for start, end, rid in spans:
			if rid in inside:
				out[rid] = (start, None if end == far else end, "inside")
	return out


class SectionCoordinatorMapper(Mapper):
	"""Class coordinators become Section Coordinators of their batch's section (FR-1273, BR-1223)."""

	step, order = 8, 80
	entity = "Section coordinators"
	source_table = COORDINATOR
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Section Coordinator"

	def label(self, row):
		return f"{COORDINATOR} #{row['id']}"

	def transform(self, ctx, row):
		cls = row.get("academic_class_id")
		if not cls:
			raise Fail(_("The coordinator row has no class in HiGrade"))
		batch = _year_class_batch(ctx).get((cls, row.get("academic_year_id")))
		if not batch:
			batch = majority(
				b
				for (c, term), b in _class_batch(ctx).items()
				if c == cls
				and (_terms(ctx).get(term) or {}).get("academic_year_id") == row.get("academic_year_id")
			)
			if batch:
				ctx.used_default(_("Batch {0} from the class's teaching groups that year").format(batch))
		if not batch:
			raise Fail(_("No student of the class that year is in HEIMS, so its batch is unknown"))
		section, note = _section_for(ctx, batch, _division_map(ctx).get(cls, "A"))
		if note:
			ctx.used_default(note)
		if not section:
			raise Fail(_("Batch {0} has no section").format(batch))
		employee = ctx.need("hr_employee", row.get("staff_id"), _("The coordinator"))
		if not row.get("start_date"):
			raise Fail(_("The coordinator row has no start date"))
		start, end, how = _cached(
			ctx, "coordinator_periods", lambda: coordinator_periods(ctx.rows(COORDINATOR))
		)[row["id"]]
		if how == "inside":
			raise Skip(_("A short coordination inside a longer one of the same staff member"))
		if how == "trimmed":
			ctx.used_default(
				_(
					"Ends {0}, the day before the same staff member's next coordination starts ({1} in HiGrade)"
				).format(end, row.get("end_date") or _("no end date"))
			)
		# HEIMS works out "active" from the dates.
		return {"section": section, "employee": employee, "from_date": start, "to_date": end}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Section Coordinator",
			{
				"parenttype": "Section",
				"parent": values["section"],
				"employee": values["employee"],
				"from_date": values["from_date"],
			},
			"name",
		)

	def create(self, ctx, values):
		section = frappe.get_doc("Section", values["section"])
		section.append("coordinators", {k: v for k, v in values.items() if k != "section"})
		section.save()
		return section.coordinators[-1].name

	def update(self, ctx, name, values):
		section = frappe.get_doc("Section", values["section"])
		for r in section.coordinators:
			if r.name == name:
				want = {k: v for k, v in values.items() if k != "section"}
				if all(str(r.get(k) or "") == str(v or "") for k, v in want.items()):
					return False
				r.update(want)
				section.save()
				return True
		return False


# ------------------------------------------------------------------ precondition


def precondition(source_doc):
	"""FR-1274: refuse while HEIMS would bill students for a late term enrolment (OQ-1235)."""
	from heims_core.utils import entitlement
	from heims_core.utils.settings import is_yes

	company = frappe.get_all("Company", filters={"heims_is_institution": 1}, pluck="name")
	if not company:
		return None
	if entitlement.is_module_enabled("Fees") and is_yes("fee_auto_bill_late_enrolment", company=company[0]):
		return _(
			"Fees would bill students for every term enrolment step 8 loads. In Fee Settings, set Bill Students "
			"Who Enrol After a Run to No for the migration, then run again."
		)
	return None


MAPPERS = [
	TermTeachingMapper,
	ActivationMapper,
	TermEnrolmentMapper,
	TermCourseMapper,
	TeachingGroupMapper,
	TeachingAssignmentMapper,
	CourseRegistrationMapper,
	SectionCoordinatorMapper,
]
