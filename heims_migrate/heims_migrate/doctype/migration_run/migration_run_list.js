frappe.listview_settings["Migration Run"] = {
	get_indicator(doc) {
		const colour = { Queued: "gray", Running: "orange", Completed: "green", Failed: "red", Cancelled: "gray" }[doc.status];
		return [__(doc.status), colour, `status,=,${doc.status}`];
	},
};
