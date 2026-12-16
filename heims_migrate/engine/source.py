"""Reading a restored HiGrade 13 (Odoo, PostgreSQL) database. Nothing here writes to it (INT-012 BR-1204)."""

import re
from contextlib import contextmanager

import frappe
from frappe import _

STREAM_BATCH = 2000
_SAFE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


class SourceError(frappe.ValidationError):
	pass


def safe_name(name):
	"""A table or column name that is safe as an SQL identifier."""
	if not isinstance(name, str) or not _SAFE_NAME.fullmatch(name):
		raise SourceError(_("{0} is not a valid source table or column name").format(name))
	return name


@contextmanager
def connect(source):
	"""A psycopg2 connection in one read-only REPEATABLE READ transaction that is never committed, so every table of
	a run is read at the same instant of the restored database."""
	import psycopg2

	doc = frappe.get_doc("Migration Source", source) if isinstance(source, str) else source
	try:
		conn = psycopg2.connect(
			host=doc.host,
			port=doc.port or 5432,
			dbname=doc.database,
			user=doc.db_user,
			password=doc.get_password("db_password", raise_exception=False) or None,
			connect_timeout=10,
			application_name="heims_migrate",
		)
	except psycopg2.Error as e:
		raise SourceError(
			_(
				"Cannot connect to the HiGrade database. Check the host, port, database name, user and password."
			)
		) from e
	try:
		conn.set_session(isolation_level="REPEATABLE READ", readonly=True, autocommit=False)
		yield conn
	except psycopg2.Error as e:
		raise SourceError(
			_("Could not read the HiGrade database: {0}").format(str(e).strip().splitlines()[0])
		) from e
	finally:
		try:
			conn.rollback()
		except Exception:
			pass  # a broken connection cannot roll back; closing it is what matters
		conn.close()


def writable_tables(conn, tables):
	"""Tables the connected account could change. Check Source refuses such an account (SPEC-012 FR-1202)."""
	cur = conn.cursor()
	out = []
	for t in sorted(tables):
		cur.execute(
			"select to_regclass(%s) is not null and has_table_privilege(%s, 'INSERT,UPDATE,DELETE,TRUNCATE')",
			(f"public.{safe_name(t)}", f"public.{t}"),
		)
		if cur.fetchone()[0]:
			out.append(t)
	cur.close()
	return out


def hgp_base_version(conn):
	cur = conn.cursor()
	cur.execute(
		"select latest_version from public.ir_module_module where name = 'hgp_base' and state = 'installed'"
	)
	row = cur.fetchone()
	cur.close()
	return row[0] if row else None


def missing_layout(conn, required):
	"""{table: [missing columns]} for the tables and columns the mappers read."""
	cur = conn.cursor()
	cur.execute(
		"select table_name, column_name from information_schema.columns where table_schema = 'public' and table_name = any(%s)",
		(list(required),),
	)
	have = {}
	for table, column in cur.fetchall():
		have.setdefault(table, set()).add(column)
	cur.close()
	missing = {}
	for table, columns in required.items():
		if table not in have:
			missing[table] = ["(table missing)"]
			continue
		gone = sorted(set(columns) - have[table])
		if gone:
			missing[table] = gone
	return missing


def fetch(conn, table, columns):
	"""Every row of a (small) table as dicts, ordered by id."""
	return list(stream(conn, table, columns))


def stream(conn, table, columns, with_id=True):
	"""Rows of `table` as dicts ordered by id, through a server-side cursor so large tables are not held in memory.
	A many-to-many link table has no id: pass `with_id=False` and it is ordered by its columns."""
	from psycopg2 import sql

	columns = [safe_name(c) for c in dict.fromkeys(["id", *columns] if with_id else columns)]
	cur = conn.cursor(name=f"hm_{safe_name(table)}")
	try:
		cur.itersize = STREAM_BATCH
		cur.execute(
			sql.SQL("select {cols} from public.{table} order by {order}").format(
				cols=sql.SQL(", ").join(sql.Identifier(c) for c in columns),
				table=sql.Identifier(table),
				order=sql.SQL(", ").join(sql.Identifier(c) for c in (["id"] if with_id else columns)),
			)
		)
		for row in cur:
			yield dict(zip(columns, row, strict=True))
	finally:
		try:
			cur.close()
		except Exception:
			pass  # keep the original error of a failed transaction
