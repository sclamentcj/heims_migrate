"""Counts per entity, the difference, rows gone from HiGrade, and side-by-side samples (SPEC-012 FR-1211)."""

import random

import frappe
from frappe import _

from heims_migrate.engine import issues, mapmap, registry
from heims_migrate.engine import settings as settings_mod
from heims_migrate.engine import source as src
from heims_migrate.engine.context import Context

SAMPLE_SIZE = 5


def entities(ctx, step_no, counts, seen=None):
	"""One row per entity. With `seen` (after Migrate) the difference is measured against the Migration Map: a row in
	scope with no map row, or a migrated row whose HEIMS record is gone, is a difference."""
	maps = mapmap.load(ctx.source, step_no) if seen is not None else {}
	out = []
	for mapper in registry.mappers(step_no):
		c = counts.get(mapper.entity, {})
		row = {
			"entity": mapper.entity,
			"in_scope": c.get("in_scope", 0),
			"created": c.get("created", 0),
			"updated": c.get("updated", 0),
			"unchanged": c.get("unchanged", 0),
			"skipped": c.get("skipped", 0),
			"exceptions": c.get("exceptions", 0),
			"defaults": c.get("defaults", 0),
			"difference": 0,
		}
		if seen is not None:
			row.update(_measure(mapper, seen.get(mapper.entity, set()), maps))
		out.append(row)
	return out


def _measure(mapper, keys, maps):
	migrated = skipped = exceptions = difference = 0
	for key in keys:
		m = maps.get(key)
		if not m:
			difference += 1
		elif m.outcome == "Migrated":
			if m.target_name and frappe.db.exists(m.target_doctype or mapper.target_doctype, m.target_name):
				migrated += 1
			else:
				difference += 1
		elif m.outcome == "Skipped":
			skipped += 1
		else:
			exceptions += 1
	return {
		"skipped": skipped,
		"exceptions": exceptions,
		"difference": difference + (len(keys) - migrated - skipped - exceptions - difference),
	}


def report_deleted(ctx, step_no, seen):
	"""Map rows whose HiGrade row no longer exists: listed, never deleted in HEIMS (INT-012 BR-1228)."""
	in_scope = set().union(*seen.values()) if seen else set()
	for (table, key), m in mapmap.load(ctx.source, step_no).items():
		if (table, key) in in_scope or m.outcome != "Migrated":
			continue
		frappe.get_doc(
			{
				"doctype": "Migration Issue",
				"source": ctx.source,
				"step_no": step_no,
				"entity": m.entity,
				"issue_type": "Default",
				"origin": ctx.mode,
				"source_table": table,
				"source_id": key,
				"source_label": f"{table} #{key}",
				"run": ctx.run,
				"reason": _("No longer in HiGrade; HEIMS record {0} is left as it is").format(m.target_name),
			}
		).insert(ignore_permissions=True)


def summary(entities_rows, mode):
	t = {
		k: sum(e[k] for e in entities_rows)
		for k in (
			"in_scope",
			"created",
			"updated",
			"unchanged",
			"skipped",
			"exceptions",
			"defaults",
			"difference",
		)
	}
	if mode == "Check":
		return _(
			"{in_scope} rows: {created} to create, {updated} to update, {unchanged} unchanged, {skipped} skipped, {exceptions} problems, {defaults} defaults"
		).format(**t)
	return _(
		"{in_scope} rows: {created} created, {updated} updated, {unchanged} unchanged, {skipped} skipped, {exceptions} exceptions, difference {difference}"
	).format(**t)


def recount(step_name):
	"""Reconcile: read the source again and measure the map, without loading anything."""
	step = frappe.get_doc("Migration Step", step_name)
	source_doc = frappe.get_doc("Migration Source", step.source)
	settings = settings_mod.load(source_doc)
	with src.connect(source_doc) as conn:
		ctx = Context(source_doc, settings, conn, None, "Reconcile", registry.layout())
		maps = mapmap.load(source_doc.name, step.step_no)
		last = {e.entity: e for e in step.entities}
		rows = []
		for mapper in registry.mappers(step.step_no):
			keys = {(mapper.map_table(r), mapper.key(r)) for r in mapper.rows(ctx)}
			measured = _measure(mapper, keys, maps)
			prev = last.get(mapper.entity)
			rows.append(
				{
					"entity": mapper.entity,
					"in_scope": len(keys),
					"created": prev.created if prev else 0,
					"updated": prev.updated if prev else 0,
					"unchanged": prev.unchanged if prev else 0,
					"defaults": prev.defaults if prev else 0,
					**measured,
				}
			)
	step.set("entities", [])
	for r in rows:
		step.append("entities", r)
	step.in_scope = sum(r["in_scope"] for r in rows)
	step.skipped = sum(r["skipped"] for r in rows)
	step.exceptions = sum(r["exceptions"] for r in rows)
	step.difference = sum(r["difference"] for r in rows)
	step.migrated = step.in_scope - step.skipped - step.exceptions - step.difference
	step.open_exceptions = issues.open_exceptions(step.source, step.step_no)
	step.flags.ignore_permissions = True
	step.save()
	return step.name


def samples(step_name):
	"""A few migrated rows per entity with HiGrade and HEIMS values side by side."""
	step = frappe.get_doc("Migration Step", step_name)
	source_doc = frappe.get_doc("Migration Source", step.source)
	out = []
	with src.connect(source_doc) as conn:
		ctx = Context(source_doc, settings_mod.load(source_doc), conn, None, "Reconcile", registry.layout())
		for mapper in registry.mappers(step.step_no):
			if not mapper.sample_fields:
				continue
			rows = frappe.get_all(
				"Migration Map",
				filters={
					"source": step.source,
					"step_no": step.step_no,
					"entity": mapper.entity,
					"outcome": "Migrated",
					"source_table": mapper.source_table,
				},
				fields=["source_id", "target_doctype", "target_name"],
			)
			for m in random.sample(rows, min(SAMPLE_SIZE, len(rows))):
				src_row = ctx.row(mapper.source_table, int(m.source_id)) if m.source_id.isdigit() else None
				for label, src_field, target_field in mapper.sample_fields:
					out.append(
						{
							"entity": mapper.entity,
							"row": f"{mapper.source_table} #{m.source_id}",
							"field": label,
							"higrade": str((src_row or {}).get(src_field, "")) if src_field else "",
							"heims": str(
								frappe.db.get_value(m.target_doctype, m.target_name, target_field) or ""
							)
							if target_field
							else m.target_name,
							"record": m.target_name,
						}
					)
	return out
