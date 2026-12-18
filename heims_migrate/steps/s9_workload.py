"""Step 9: workload check (SPEC-012 amendment A5, FR-1275 and FR-1276).

HEIMS works out each teacher's Workload Summary for each migrated term from the assignments step 8 loaded. Step 9
refreshes it through HEIMS's own `refresh_summary` and compares it with HiGrade's "Faculty Workload" figure (the
hours of the teacher's lines in regular and course-based classes, whatever the line's status). Every difference must
be explained by what step 8 listed for those lines; summaries stay Draft for the college to review (OQ-1242).
"""

import frappe
from frappe import _
from frappe.utils import flt

from heims_migrate.engine.mapper import Fail, Mapper, Skip
from heims_migrate.steps.s8_teaching import GROUP, IN_SCOPE, LINE, RELATIONS, YTERM, _groups, _terms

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
	"academic_term": ["course_id", "year_term_id"],
	LINE: ["allocation_id", "staff_id", "hrs", "is_primary", "status", "start_date", "end_date"],
	YTERM: ["code", "name", "academic_year_id", "start_date", "end_date"],
}
TABLE = "workload_summary"


def _cached(ctx, key, build):
	key = ("s9", key)
	if key not in ctx.cache:
		ctx.cache[key] = build()
	return ctx.cache[key]


def explain(lines, loaded):
	"""(HiGrade hours, hours HEIMS took from these lines, {cause: hours}) for one teacher and term.

	`lines`: HiGrade lines (id, hrs). `loaded`: {line id: (outcome, assignment status, planned hours)} from step 8,
	planned hours already weighted as HEIMS counts them. Pure, so it is unit tested."""
	higrade = sum(flt(x.get("hrs")) for x in lines)
	taken, causes = 0.0, {}

	def add(cause, hours):
		if hours:
			causes[cause] = round(causes.get(cause, 0) + hours, 2)

	for x in lines:
		hrs = flt(x.get("hrs"))
		outcome, status, planned = loaded.get(x["id"], ("Missing", None, 0))
		if outcome == "Migrated" and status in ("Approved", "Active"):
			taken += flt(planned)
			gap = hrs - flt(planned)
			if gap > 0:
				add(_("capped at the course's hours or shared among teachers"), gap)
			else:
				add(_("group's hours used where the HiGrade line's hours were blank or short"), -gap)
		elif outcome == "Migrated":
			add(_("inactive line, loaded Ended"), hrs)
		elif outcome == "Skipped":
			add(_("repeated line, loaded once"), hrs)
		else:
			add(_("line not loaded (accepted loss)"), hrs)
	return round(higrade, 2), round(taken, 2), causes


def _lines(ctx):
	"""{(staff id, term id): [line]} for lines of regular and course-based classes."""

	def build():
		out = {}
		groups = _groups(ctx)
		for line in sorted(ctx.rows(LINE), key=lambda r: r["id"]):
			g = groups.get(line.get("allocation_id"))
			if g and g["kind"] in IN_SCOPE and line.get("staff_id") and g["term"]:
				out.setdefault((line["staff_id"], g["term"]), []).append(line)
		return out

	return _cached(ctx, "lines", build)


def _loaded(ctx):
	"""{line id: (outcome, assignment status, planned hours weighted as HEIMS counts them)} from step 8's map."""

	def build():
		from heims_core.heims_workload.workload import get_component_weight, get_policy, weights_of

		maps = frappe.get_all(
			"Migration Map",
			filters={"source": ctx.source, "source_table": LINE},
			fields=["source_id", "outcome", "target_name"],
			limit_page_length=0,
		)
		names = [m.target_name for m in maps if m.outcome == "Migrated" and m.target_name]
		tas = {
			t.name: t
			for t in frappe.get_all(
				"Teaching Assignment",
				filters={"name": ["in", names or ["-"]]},
				fields=[
					"name",
					"status",
					"planned_hours",
					"component",
					"teaching_group",
					"employee",
					"academic_term",
				],
				limit_page_length=0,
			)
		}
		weights = {}
		out = {}
		for m in maps:
			t = tas.get(m.target_name)
			if m.outcome == "Migrated" and t:
				key = (t.employee, t.academic_term)
				if key not in weights:
					weights[key] = weights_of(get_policy(t.employee, t.academic_term))
				planned = flt(t.planned_hours) * get_component_weight(
					t.component, weights[key], t.teaching_group
				)
				out[int(m.source_id)] = ("Migrated", t.status, planned)
			else:
				out[int(m.source_id)] = (m.outcome, None, 0)
		return out

	return _cached(ctx, "loaded", build)


class WorkloadSummaryMapper(Mapper):
	"""One Workload Summary per teacher and migrated term, compared with HiGrade's report (FR-1275, FR-1276)."""

	step, order = 9, 10
	entity = "Workload summaries"
	source_table = TABLE
	source = SOURCE
	relations = RELATIONS
	target_doctype = "Workload Summary"
	owned_fields = ("planned_teaching_load",)

	def rows(self, ctx):
		order = list(_terms(ctx))
		keys = sorted(_lines(ctx), key=lambda k: (order.index(k[1]) if k[1] in order else 10**6, k[0]))
		return [{"id": f"{staff}-{term}", "staff": staff, "term": term} for staff, term in keys]

	def key(self, row):
		return row["id"]

	def label(self, row):
		return _("hr_employee #{0} in {1} #{2}").format(row["staff"], YTERM, row["term"])

	def transform(self, ctx, row):
		from heims_core.heims_workload.workload import compute_load

		employee = ctx.target("hr_employee", row["staff"])
		if not employee:
			raise Skip(_("The teacher was not migrated in step 4, so step 8 loaded none of their lines"))
		term = ctx.need(YTERM, row["term"], _("The term"))
		higrade, taken, causes = explain(_lines(ctx)[(row["staff"], row["term"])], _loaded(ctx))
		heims = round(flt(compute_load(employee, term)["teaching"]), 2)
		listed = "; ".join(f"{h} h {c}" for c, h in causes.items())
		if not heims and not taken:
			raise Skip(
				_("No assignment counts in HEIMS: HiGrade {0} h ({1})").format(
					higrade, listed or _("no hours")
				)
			)
		if abs(heims - taken) > 0.01:
			raise Fail(
				_("HEIMS counts {0} h but step 8 loaded {1} h from this teacher's HiGrade lines").format(
					heims, taken
				)
			)
		if abs(higrade - heims) > 0.01:
			ctx.used_default(_("HiGrade {0} h, HEIMS {1} h: {2}").format(higrade, heims, listed)[:900])
		return {"employee": employee, "academic_term": term, "planned_teaching_load": heims}

	def match(self, ctx, row, values):
		return frappe.db.exists("Workload Summary", f"{values['employee']}-{values['academic_term']}")

	def create(self, ctx, values):
		from heims_core.heims_workload.workload import refresh_summary

		return refresh_summary(values["employee"], values["academic_term"])

	def update(self, ctx, name, values):
		from heims_core.heims_workload.workload import refresh_summary

		if (
			abs(
				flt(frappe.db.get_value("Workload Summary", name, "planned_teaching_load"))
				- values["planned_teaching_load"]
			)
			<= 0.01
		):
			return False
		refresh_summary(values["employee"], values["academic_term"])
		return True


MAPPERS = [WorkloadSummaryMapper]
