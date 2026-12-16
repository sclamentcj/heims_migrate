frappe.listview_settings["Migration Step"] = {
	add_fields: ["status", "step_no"],
	get_indicator(doc) {
		const colour = { "Not Started": "gray", Checked: "blue", Running: "orange", Migrated: "purple", Accepted: "green", Failed: "red" }[doc.status];
		return [__(doc.status), colour || "gray", `status,=,${doc.status}`];
	},
};
