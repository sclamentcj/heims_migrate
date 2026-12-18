"""The steps of a migration and the mappers of each, in load order (INT-012 §9, SPEC-012 §8.4, SR-1205)."""

import importlib

STEPS = [
	{"no": 0, "title": "Source and readiness", "depends": [], "module": None},
	{"no": 1, "title": "Reference lists", "depends": [0], "module": "heims_migrate.steps.s1_reference"},
	{"no": 2, "title": "Institution", "depends": [1], "module": "heims_migrate.steps.s2_institution"},
	{"no": 3, "title": "Structure", "depends": [2], "module": "heims_migrate.steps.s3_structure"},
	{"no": 4, "title": "Staff (minimal)", "depends": [2, 3], "module": "heims_migrate.steps.s4_staff"},
	{"no": 5, "title": "Calendar", "depends": [2], "module": "heims_migrate.steps.s5_calendar"},
	{"no": 6, "title": "Programme", "depends": [3, 5], "module": "heims_migrate.steps.s6_programme"},
	{"no": 7, "title": "Student record", "depends": [1, 6], "module": "heims_migrate.steps.s7_student"},
	{"no": 8, "title": "Teaching history", "depends": [4, 7], "module": "heims_migrate.steps.s8_teaching"},
	{"no": 9, "title": "Workload check", "depends": [8], "module": "heims_migrate.steps.s9_workload"},
	{"no": 10, "title": "Final statuses", "depends": [9], "module": "heims_migrate.steps.s10_final"},
]


def step(no):
	for s in STEPS:
		if s["no"] == no:
			return s
	raise KeyError(no)


def mappers(no):
	"""Mapper instances of a step, in load order. Empty for step 0 and for steps not built yet."""
	module = step(no)["module"]
	if not module:
		return []
	classes = importlib.import_module(module).MAPPERS
	return sorted((cls() for cls in classes), key=lambda m: m.order)


def precondition(no, source_doc):
	"""A step module may refuse to run while HEIMS is set up in a way the load would harm (for example step 8 and
	fee billing, SPEC-012 FR-1274): its `precondition(source_doc)` returns the reason, or None."""
	module = step(no)["module"]
	check = getattr(importlib.import_module(module), "precondition", None) if module else None
	return check(source_doc) if check else None


def is_built(no):
	return no == 0 or bool(step(no)["module"])


def layout(steps=None):
	"""{table: [columns]} that the mappers of the given steps (default: all built) read."""
	out = {}
	for s in STEPS:
		if steps is not None and s["no"] not in steps:
			continue
		for m in mappers(s["no"]):
			for table, columns in m.source.items():
				cols = out.setdefault(table, ["id"])
				for c in columns:
					if c not in cols:
						cols.append(c)
			for table, columns in m.relations.items():
				cols = out.setdefault(table, [])
				for c in columns:
					if c not in cols:
						cols.append(c)
	return out
