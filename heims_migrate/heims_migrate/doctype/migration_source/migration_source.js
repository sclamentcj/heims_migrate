// Copyright (c) 2026, HEIMS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Migration Source", {
	refresh(frm) {
		const colour = { Ready: "green", "Not Ready": "red", "Not Checked": "gray" }[frm.doc.status] || "gray";
		frm.page.set_indicator(__(frm.doc.status), colour);
		if (frm.is_new()) return;

		frm.add_custom_button(__("Check Source"), () => {
			frappe.call({
				method: "heims_migrate.api.check_source",
				args: { source: frm.doc.name },
				freeze: true,
				freeze_message: __("Connecting to HiGrade..."),
			}).then(() => frm.reload_doc());
		}).addClass("btn-primary");

		frm.add_custom_button(__("Steps"), () => frappe.set_route("List", "Migration Step", { source: frm.doc.name }));
		frm.add_custom_button(__("Open Exceptions"), () =>
			frappe.set_route("List", "Migration Issue", { source: frm.doc.name, issue_type: "Exception", status: "Open" })
		);

		frm.add_custom_button(__("Export"), () => {
			frappe.call("heims_migrate.api.export_settings", { source: frm.doc.name }).then((r) => {
				const blob = new Blob([JSON.stringify(r.message, null, "\t")], { type: "application/json" });
				const a = document.createElement("a");
				a.href = URL.createObjectURL(blob);
				a.download = `${frm.doc.name}-migration-settings.json`;
				a.click();
			});
		}, __("Settings"));
		frm.add_custom_button(__("Import"), () => {
			const d = new frappe.ui.Dialog({
				title: __("Import settings from another college"),
				fields: [{ fieldname: "data", fieldtype: "Code", label: __("Exported JSON"), reqd: 1 }],
				primary_action_label: __("Import"),
				primary_action({ data }) {
					frappe.call("heims_migrate.api.import_settings", { source: frm.doc.name, data }).then(() => {
						d.hide();
						frm.reload_doc();
					});
				},
			});
			d.show();
		}, __("Settings"));
	},
});
