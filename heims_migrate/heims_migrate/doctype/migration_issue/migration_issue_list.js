frappe.listview_settings["Migration Issue"] = {
	add_fields: ["issue_type", "status", "closed_as"],
	get_indicator(doc) {
		if (doc.status === "Closed") return [__(doc.closed_as || "Closed"), "green", "status,=,Closed"];
		const colour = { Exception: "red", Default: "blue", Skipped: "gray" }[doc.issue_type];
		return [__(doc.issue_type), colour, `issue_type,=,${doc.issue_type}`];
	},
};
