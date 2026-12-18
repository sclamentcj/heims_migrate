"""What a mapper sees during one run: the source tables, the settings, earlier migrated rows, defaults used."""

import frappe
from frappe import _

from heims_migrate.engine import mapmap
from heims_migrate.engine import source as src
from heims_migrate.engine.mapper import Fail


class Context:
	def __init__(self, source_doc, settings, conn, run, mode, layout):
		self.source = source_doc.name
		self.source_doc = source_doc
		self.settings = settings
		self.conn = conn
		self.run = run
		self.mode = mode  # "Check" or "Migrate"
		self.layout = layout  # {table: [columns]} declared by every mapper
		self.cache = {}
		self._tables = {}
		self._targets = {}
		self.defaults = []

	# ---------------------------------------------------------------- source

	def table(self, name):
		"""{id: row} of a source table, read once per run with every column any mapper declares."""
		if name not in self._tables:
			columns = self.layout.get(name)
			if columns is None:
				frappe.throw(_("Table {0} is not declared by any mapper").format(name))
			self._tables[name] = {r["id"]: r for r in src.fetch(self.conn, name, columns)}
		return self._tables[name]

	def rows(self, name):
		return list(self.table(name).values())

	def relation(self, name):
		"""Rows of a many-to-many link table (no id column), read once per run."""
		key = ("relation", name)
		if key not in self.cache:
			columns = self.layout.get(name)
			if not columns:
				frappe.throw(_("Table {0} is not declared by any mapper").format(name))
			self.cache[key] = list(src.stream(self.conn, name, columns, with_id=False))
		return self.cache[key]

	def row(self, name, row_id):
		return self.table(name).get(row_id) if row_id else None

	def index(self, name, field):
		key = ("index", name, field)
		if key not in self.cache:
			out = {}
			for r in self.table(name).values():
				out.setdefault(r.get(field), []).append(r)
			self.cache[key] = out
		return self.cache[key]

	# ---------------------------------------------------------------- earlier rows

	def target(self, source_table, source_id):
		"""The HEIMS record a migrated HiGrade row became, or None."""
		if source_id in (None, ""):
			return None
		if source_table not in self._targets:
			self._targets[source_table] = mapmap.targets(self.source, source_table)
		return self._targets[source_table].get(str(source_id))

	def need(self, source_table, source_id, what):
		"""Like `target`, but a missing one fails the row and names the row it waits for."""
		if not source_id:
			# Nothing will ever arrive: the college has to fill the link in HiGrade (or accept the loss).
			raise Fail(_("{0} is not set in HiGrade").format(what))
		name = self.target(source_table, source_id)
		if not name:
			raise Fail(_("{0} is not migrated yet").format(what), waits_for=f"{source_table} #{source_id}")
		return name

	def remember(self, source_table, source_id, target_name):
		# Not setdefault(table, mapmap.targets(...)): its argument is evaluated on every call, which re-read the whole
		# map after each created row and made long steps quadratic (step 8, 2026-12-17).
		if source_table not in self._targets:
			self._targets[source_table] = mapmap.targets(self.source, source_table)
		self._targets[source_table][str(source_id)] = target_name

	# ---------------------------------------------------------------- defaults

	def used_default(self, what):
		self.defaults.append(what)

	# ---------------------------------------------------------------- HEIMS lookups shared by steps

	def institution(self):
		if "institution" not in self.cache:
			found = frappe.get_all("Company", filters={"heims_is_institution": 1}, pluck="name")
			if len(found) != 1:
				raise Fail(_("The site must have exactly one Institution; it has {0}").format(len(found)))
			self.cache["institution"] = found[0]
		return self.cache["institution"]

	def campus_code(self):
		code = (
			self.settings.get("campus_code")
			or frappe.db.get_value("Company", self.institution(), "abbr")
			or "MAIN"
		)
		return code.strip().upper()

	def campus(self):
		return frappe.db.get_value(
			"Campus", {"company": self.institution(), "campus_code": self.campus_code()}, "name"
		)
