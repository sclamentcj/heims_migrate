"""Check Source (SPEC-012 FR-1202): connection, read-only account, HiGrade version and table layout."""

import frappe
from frappe import _
from frappe.utils import now_datetime

from heims_migrate.engine import registry
from heims_migrate.engine import source as src


def check_source(source_name):
	doc = frappe.get_doc("Migration Source", source_name)
	required = registry.layout()
	lines, status = [], "Ready"
	version = None
	try:
		with src.connect(doc) as conn:
			version = src.hgp_base_version(conn)
			lines.append(_("Connected to {0} on {1}:{2}.").format(doc.database, doc.host, doc.port or 5432))
			lines.append(_("HiGrade base module: {0}").format(version or _("not found")))
			if not version:
				status = "Not Ready"
			writable = src.writable_tables(conn, required)
			if writable:
				status = "Not Ready"
				lines.append(
					_(
						"**Refused:** the account can change {0} table(s), for example {1}. Use an account that can only read (INT-012 BR-1204)."
					).format(len(writable), ", ".join(writable[:5]))
				)
			else:
				lines.append(_("The account can only read."))
			missing = src.missing_layout(conn, required)
			if missing:
				status = "Not Ready"
				lines.append(_("**Missing in the source:**"))
				lines.extend(f"- {t}: {', '.join(cols)}" for t, cols in sorted(missing.items()))
			else:
				lines.append(
					_("All {0} tables used by the built steps are present with every column.").format(
						len(required)
					)
				)
	except src.SourceError as e:
		status = "Not Ready"
		lines.append(f"**{e}**")
	doc.db_set(
		{
			"status": status,
			"checked_on": now_datetime(),
			"hgp_base_version": version,
			"check_report": "\n\n".join(lines),
		}
	)
	return {"status": status, "report": doc.check_report}
