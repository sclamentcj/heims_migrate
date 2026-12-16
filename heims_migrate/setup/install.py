"""Install and migrate hooks: the Migration Manager role and the steps of every Source (SPEC-012 §4, FR-1204)."""

import frappe

ROLE = "Migration Manager"


def after_install():
	ensure_role()


def after_migrate():
	ensure_role()
	# Steps added to the registry by a newer version of the app appear on existing Sources.
	from heims_migrate.heims_migrate.doctype.migration_source.migration_source import ensure_steps

	for source in frappe.get_all("Migration Source", pluck="name"):
		ensure_steps(source)


def ensure_role():
	if not frappe.db.exists("Role", ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)
