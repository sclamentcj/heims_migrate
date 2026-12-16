"""Per-college settings: shipped HiGrade 13 India defaults, overridden by the Migration Source (SPEC-012 FR-1203).

A Source stores only what differs: its settings fields, its Value Map rows and its Skip Rule rows. Export never
contains the connection (SPEC-012 §15).
"""

import copy
import json
import os

import frappe
from frappe import _

DEFAULTS_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "defaults", "hgp13_india.json")
SETTING_FIELDS = (
	"campus_code",
	"campus_name",
	"hours_per_credit",
	"credit_scheme",
	"default_course_category",
	"practical_exam_hours",
	"minimum_credits_fallback",
	"default_credits",
	"default_designation",
	"default_joining_date",
	"former_staff_end_date",
	"overwrite_institution_values",
)
FALLBACK = "*"


def norm(value):
	"""Key used to compare names and map values: case, surrounding and repeated spaces ignored (SR-1201)."""
	return " ".join(str(value).lower().split()) if value is not None else ""


def defaults():
	with open(DEFAULTS_FILE) as f:
		data = json.load(f)
	return data["settings"], data["maps"]


class Settings:
	def __init__(self, values, maps, skip_rules):
		self.values = values
		self.maps = {
			name: {(k if k == FALLBACK else norm(k)): v for k, v in m.items()} for name, m in maps.items()
		}
		# Exit reasons keep their spelling: they are names to create, not lookups.
		self.exit_reasons = maps.get("exit_reasons", {})
		self.skip_rules = skip_rules

	def get(self, key, default=None):
		value = self.values.get(key)
		return default if value in (None, "") else value

	def map(self, name, value):
		"""(HEIMS value, used_fallback). (None, False) when the value is not mapped and the map has no fallback."""
		table = self.maps.get(name, {})
		key = norm(value)
		if key and key in table:
			return table[key], False
		if FALLBACK in table:
			return table[FALLBACK], True
		return None, False

	def skip_reason(self, step_no, table, row):
		for rule in self.skip_rules:
			if rule["step"] and int(rule["step"]) != step_no:
				continue
			if rule["source_table"] == table and norm(row.get(rule["field"])) == norm(rule["value"]):
				return rule["reason"] or _("Skip rule {0}.{1} = {2}").format(
					table, rule["field"], rule["value"]
				)
		return None


def load(source_doc):
	values, maps = defaults()
	values = copy.deepcopy(values)
	maps = copy.deepcopy(maps)
	for field in SETTING_FIELDS:
		value = source_doc.get(field)
		if value not in (None, "", 0) or (field == "overwrite_institution_values" and value):
			values[field] = str(value) if field.endswith("_date") and value else value
	for row in source_doc.get("value_maps") or []:
		maps.setdefault(row.map_name.strip(), {})[row.source_value] = row.target_value
	rules = [
		{
			"step": r.step,
			"source_table": r.source_table.strip(),
			"field": r.field.strip(),
			"value": r.value,
			"reason": r.reason,
		}
		for r in source_doc.get("skip_rules") or []
	]
	return Settings(values, maps, rules)


def export(source_doc):
	"""The overrides of a Source as JSON, without any connection detail."""
	return {
		"settings": {f: source_doc.get(f) for f in SETTING_FIELDS if source_doc.get(f) not in (None, "", 0)},
		"value_maps": [
			{"map_name": r.map_name, "source_value": r.source_value, "target_value": r.target_value}
			for r in source_doc.value_maps
		],
		"skip_rules": [
			{
				"step": r.step,
				"source_table": r.source_table,
				"field": r.field,
				"value": r.value,
				"reason": r.reason,
			}
			for r in source_doc.skip_rules
		],
	}


def apply(source_doc, data):
	"""Replace the overrides of a Source with an exported set. Connection fields are never read from `data`."""
	if isinstance(data, str):
		data = json.loads(data)
	for field in SETTING_FIELDS:
		source_doc.set(field, (data.get("settings") or {}).get(field))
	source_doc.set("value_maps", [])
	for r in data.get("value_maps") or []:
		source_doc.append("value_maps", {k: r.get(k) for k in ("map_name", "source_value", "target_value")})
	source_doc.set("skip_rules", [])
	for r in data.get("skip_rules") or []:
		source_doc.append(
			"skip_rules", {k: r.get(k) for k in ("step", "source_table", "field", "value", "reason")}
		)
	return source_doc


def check_targets():
	"""Map values that do not exist in HEIMS (Select options or records). Empty when every default fits (TASK-1205)."""
	_values, maps = defaults()
	problems = []

	def options(doctype, field):
		return [o for o in (frappe.get_meta(doctype).get_field(field).options or "").split("\n") if o]

	checks = {
		"gender": lambda v: frappe.db.exists("Gender", v),
		"institution_nature": lambda v: v in options("Company", "heims_nature"),
		"management_type": lambda v: v in options("Company", "heims_management_type"),
		"unit_category_nature": lambda v: v in options("Unit Category", "nature"),
		"group_category_nature": lambda v: v in options("Group Category", "nature"),
		"qualification_level": lambda v: frappe.db.exists("Academic Qualification Level", v),
		"qualification_type": lambda v: v in options("Academic Qualification", "qualification_type"),
		"faculty_type": lambda v: v in options("Faculty Profile", "faculty_type"),
		"exit_reasons": lambda v: v in options("Exit Reason", "category"),
		"term_type": lambda v: v in options("Academic Term", "term_type"),
		"course_type": lambda v: v in options("Course", "course_type"),
		"enrolment_method": lambda v: v in options("Curriculum Course", "enrolment_method"),
		"term_pattern": lambda v: v in options("Programme", "term_pattern"),
		"duration_unit": lambda v: v in options("Programme", "duration_unit"),
	}
	for name, ok in checks.items():
		for key, value in maps.get(name, {}).items():
			if not ok(value):
				problems.append(f"{name}: {key} -> {value}")
	return problems
