// Copyright (c) 2026, HEIMS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Migration Issue", {
	refresh(frm) {
		if (frm.doc.issue_type !== "Exception" || frm.doc.status !== "Open") return;
		frm.add_custom_button(__("Close as Accepted Loss"), () => {
			frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Why this row will not be migrated"), reqd: 1 },
				({ reason }) => frappe.call("heims_migrate.api.close_issue", { issue: frm.doc.name, reason }).then(() => frm.reload_doc()),
				__("Accept the loss of this row"), __("Close")
			);
		});
	},
});
