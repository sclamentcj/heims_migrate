"""The contract every entity mapper follows, carried over from the first migration app (mig-bk mappers/base.py).

A mapper turns rows of one HiGrade table into one kind of HEIMS record. `transform` is pure: it reads, never writes,
so Check can run it safely. `create` and `update` go through the document API so HEIMS rules apply (SPEC-012
FR-1209).
"""

import re

import frappe
from frappe import _

from heims_migrate.engine.settings import norm

CODE_MAX = 10


class Skip(Exception):
	"""The row is deliberately not migrated (Migration Map outcome Skipped)."""

	def __init__(self, reason=None):
		super().__init__(reason)
		self.reason = reason or _("Not in scope")


class Fail(Exception):
	"""The row cannot be migrated. `waits_for` names the source row it depends on, when that is the cause."""

	def __init__(self, reason, waits_for=None):
		super().__init__(reason)
		self.reason = reason
		self.waits_for = waits_for


class Mapper:
	step: int = 0
	order: int = 0
	entity: str = ""
	# The table whose rows the mapper counts and maps, and the Migration Map key prefix.
	source_table: str = ""
	# Every table and column the mapper reads: drives loading and the layout check of Check Source.
	source: dict = {}
	# Many-to-many link tables (no id column) the mapper reads: {table: [columns]}, read through ctx.relation.
	relations: dict = {}
	target_doctype: str = ""
	# Fields the mapper owns on the target. A re-run changes only these (SPEC-012 FR-1208).
	owned_fields: tuple = ()
	# (label, source column, target field) for the side-by-side sample.
	sample_fields: tuple = ()
	# Raise when the mapping logic changes, so every row is compared again on the next run.
	mapping_version: int = 1

	def rows(self, ctx):
		return ctx.rows(self.source_table)

	def map_table(self, row):
		return self.source_table

	def key(self, row):
		return str(row["id"])

	def label(self, row):
		"""A value the college recognises for the row (SPEC-012 NFR-1204)."""
		for field in ("code", "acronym", "name"):
			if row.get(field):
				return f"{self.map_table(row)} #{self.key(row)} ({row[field]})"
		return f"{self.map_table(row)} #{self.key(row)}"

	def checks(self, ctx, row):
		"""Source-only problems: list of (issue_type, reason), issue_type 'Exception' or 'Default'."""
		return []

	def transform(self, ctx, row):
		"""Source row to target values. Raise Skip or Fail. Call ctx.used_default(text) for every default."""
		raise NotImplementedError

	def match(self, ctx, row, values):
		"""An existing HEIMS record to adopt when the Migration Map has none (natural key)."""
		return None

	def create(self, ctx, values):
		doc = frappe.get_doc({"doctype": self.target_doctype, **values})
		doc.insert()
		return doc.name

	def update(self, ctx, name, values):
		doc = frappe.get_doc(self.target_doctype, name)
		changed = False
		for field in self.owned_fields:
			if field in values and _differs(doc.get(field), values[field]):
				doc.set(field, values[field])
				changed = True
		if changed:
			doc.save()
		return changed


def _differs(a, b):
	return str(a if a is not None else "") != str(b if b is not None else "")


def text(value):
	if value is None:
		return None
	value = " ".join(str(value).split())
	return value or None


def require(value, reason):
	if value in (None, "", False):
		raise Fail(reason)
	return value


def find_by_name(doctype, field, value, **filters):
	"""An existing record whose `field` equals `value`, ignoring case and spacing (SR-1201)."""
	if not value:
		return None
	key = norm(value)
	for r in frappe.get_all(
		doctype, filters={field: ["like", value.strip()], **filters}, fields=["name", field]
	):
		if norm(r[field]) == key:
			return r["name"]
	for r in frappe.get_all(doctype, filters=filters, fields=["name", field]):
		if norm(r[field]) == key:
			return r["name"]
	return None


def make_code(raw, name, taken):
	"""An upper-case code of letters and digits, at most 10 long, unique within `taken` (SR-1202)."""
	base = re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
	if not base:
		words = re.findall(r"[A-Za-z0-9]+", name or "")
		base = "".join(w[0] for w in words).upper() or "X"
	base = base[:CODE_MAX]
	code, n = base, 2
	while code in taken:
		suffix = str(n)
		code = base[: CODE_MAX - len(suffix)] + suffix
		n += 1
	taken.add(code)
	return code


def topological(rows, parent_field="parent_id"):
	"""Parents before children. Rows in a cycle are returned with `_cycle` set so they fail with a clear reason."""
	by_id = {r["id"]: r for r in rows}
	out, placed = [], set()

	def place(r, trail):
		if r["id"] in placed:
			return
		if r["id"] in trail:
			r["_cycle"] = True
			return
		parent = by_id.get(r.get(parent_field))
		if parent:
			place(parent, trail | {r["id"]})
		if r["id"] not in placed:
			placed.add(r["id"])
			out.append(r)

	for r in sorted(rows, key=lambda x: x["id"]):
		place(r, set())
	return out
