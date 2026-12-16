"""Step 5: academic years and terms (SPEC-012 amendment A1, FR-1240 to FR-1243).

Every HiGrade `academic_year` becomes an Academic Year and every `academic_year_term` an Academic Term, active or not.
Years load Open and terms Planned; step 10 moves them to their real status (INT-012 BR-1211), because HEIMS refuses
new terms in a Completed year and changes to a Closed term. Codes and names follow the HEIMS calendar templates:
year `2026-27`, term `ODD` named "Odd Semester 2026".
"""

import re

import frappe
from frappe import _
from frappe.utils import getdate

from heims_migrate.engine.mapper import Fail, Mapper, text

YEAR = {"academic_year": ["name", "start_date", "end_date", "active"]}
TERM = {
	"academic_year_term": [
		"name",
		"code",
		"term_type",
		"start_date",
		"end_date",
		"academic_year_id",
		"term_conf_id",
	],
	"academic_term_conf": ["name"],
}
YEAR_RE = re.compile(r"^\s*(\d{4})\s*-\s*(\d{4})\s*$")


def year_code(name):
	"""HiGrade `2026-2027` → HEIMS `2026-27` (OQ-1204); anything else keeps its own text."""
	m = YEAR_RE.match(name or "")
	return f"{m.group(1)}-{m.group(2)[2:]}" if m else text(name)


def _years(ctx):
	key = ("s5", "years")
	if key not in ctx.cache:
		ctx.cache[key] = sorted(ctx.rows("academic_year"), key=lambda r: (getdate(r["start_date"]), r["id"]))
	return ctx.cache[key]


def _terms_of(ctx, year_id):
	return sorted(
		ctx.index("academic_year_term", "academic_year_id").get(year_id, []),
		key=lambda r: (getdate(r["start_date"]), r["id"]),
	)


def year_bounds(ctx, year):
	"""(start, end, widened) of a year: HiGrade's dates, widened to cover its terms when that does not reach into the
	neighbouring years (FR-1242)."""
	key = ("s5", "bounds", year["id"])
	if key in ctx.cache:
		return ctx.cache[key]
	start, end = getdate(year["start_date"]), getdate(year["end_date"])
	years = _years(ctx)
	i = next(n for n, y in enumerate(years) if y["id"] == year["id"])
	prev_end = getdate(years[i - 1]["end_date"]) if i > 0 else None
	next_start = getdate(years[i + 1]["start_date"]) if i + 1 < len(years) else None
	widened = []
	for t in _terms_of(ctx, year["id"]):
		t_start, t_end = getdate(t["start_date"]), getdate(t["end_date"])
		if t_end > end and (next_start is None or t_end < next_start):
			end = t_end
			widened.append(_("end to {0}").format(t_end))
		if t_start < start and (prev_end is None or t_start > prev_end):
			start = t_start
			widened.append(_("start to {0}").format(t_start))
	ctx.cache[key] = (start, end, widened)
	return ctx.cache[key]


class AcademicYearMapper(Mapper):
	step, order = 5, 10
	entity = "Academic Years"
	source_table = "academic_year"
	source = YEAR
	target_doctype = "Academic Year"
	# Status is not owned: step 10 sets it, and a re-run of step 5 must not undo that.
	owned_fields = ("start_date", "end_date", "sequence")
	sample_fields = (
		("Year", "name", "year_code"),
		("Start", "start_date", "start_date"),
		("End", "end_date", "end_date"),
	)

	def rows(self, ctx):
		return _years(ctx)

	def transform(self, ctx, row):
		code = year_code(row.get("name"))
		if not code:
			raise Fail(_("The academic year has no name"))
		if not row.get("start_date") or not row.get("end_date"):
			raise Fail(_("The academic year has no start or end date"))
		start, end, widened = year_bounds(ctx, row)
		if widened:
			ctx.used_default(_("Widened to cover its terms: {0}").format(", ".join(widened)))
		return {
			"company": ctx.institution(),
			"year_code": code,
			"start_date": start,
			"end_date": end,
			"applies_to_all_campuses": 1,
			"sequence": [y["id"] for y in _years(ctx)].index(row["id"]) + 1,
			"status": "Open",
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Academic Year", {"company": values["company"], "year_code": values["year_code"]}, "name"
		)


class AcademicTermMapper(Mapper):
	step, order = 5, 20
	entity = "Academic Terms"
	source_table = "academic_year_term"
	source = TERM
	target_doctype = "Academic Term"
	owned_fields = ("term_name", "term_type", "start_date", "end_date", "sequence")
	sample_fields = (
		("Term", "code", "term_code"),
		("Start", "start_date", "start_date"),
		("End", "end_date", "end_date"),
	)

	def rows(self, ctx):
		out = []
		for y in _years(ctx):
			out.extend(_terms_of(ctx, y["id"]))
		return out

	def _codes(self, ctx, year_id):
		"""Upper-case codes, unique within the year in start-date order."""
		key = ("s5", "codes", year_id)
		if key not in ctx.cache:
			seen, codes = {}, {}
			for t in _terms_of(ctx, year_id):
				base = re.sub(r"\s+", "-", (text(t.get("code")) or text(t.get("name")) or "TERM").upper())
				seen[base] = seen.get(base, 0) + 1
				codes[t["id"]] = base if seen[base] == 1 else f"{base}{seen[base]}"
			ctx.cache[key] = codes
		return ctx.cache[key]

	def transform(self, ctx, row):
		year = ctx.row("academic_year", row.get("academic_year_id"))
		if not year:
			raise Fail(_("The term has no academic year in HiGrade"))
		academic_year = ctx.need("academic_year", row["academic_year_id"], _("Its academic year"))
		if not row.get("start_date") or not row.get("end_date"):
			raise Fail(_("The term has no start or end date"))
		start, end = getdate(row["start_date"]), getdate(row["end_date"])
		y_start, y_end, _widened = year_bounds(ctx, year)
		if start < y_start or end > y_end:
			raise Fail(
				_(
					"The term ({0} to {1}) falls outside its year ({2} to {3}) and overlaps the next year"
				).format(start, end, y_start, y_end)
			)

		conf = (ctx.row("academic_term_conf", row.get("term_conf_id")) or {}).get("name")
		term_type, fallback = ctx.settings.map("term_type", conf) if conf else (None, True)
		if fallback:
			term_type, fallback = ctx.settings.map("term_type", row.get("term_type"))
		if fallback:
			ctx.used_default(_("Term type {0}").format(term_type))
		label, _fb = ctx.settings.map("term_label", conf or row.get("code"))
		if not label or _fb:
			label = text(row.get("name")) or text(row.get("code")) or _("Term")
			if label == label.lower():
				# Same capitalisation as the HEIMS terms ("Odd Semester"): "jan-feb" becomes "Jan-Feb".
				label = label.title()

		siblings = _terms_of(ctx, row["academic_year_id"])
		codes = self._codes(ctx, row["academic_year_id"])
		for other in siblings:
			if (
				other["id"] != row["id"]
				and getdate(other["start_date"]) <= end
				and getdate(other["end_date"]) >= start
			):
				ctx.used_default(_("Overlaps term {0} of the same year").format(codes[other["id"]]))
		return {
			"academic_year": academic_year,
			"term_code": codes[row["id"]],
			"term_name": f"{label} {start.year}",
			"term_type": term_type or "Other",
			"start_date": start,
			"end_date": end,
			"sequence": [t["id"] for t in siblings].index(row["id"]) + 1,
			"status": "Planned",
		}

	def match(self, ctx, row, values):
		return frappe.db.get_value(
			"Academic Term",
			{"academic_year": values["academic_year"], "term_code": values["term_code"]},
			"name",
		)


MAPPERS = [AcademicYearMapper, AcademicTermMapper]
