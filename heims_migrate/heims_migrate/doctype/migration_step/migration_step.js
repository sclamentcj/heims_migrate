// Copyright (c) 2026, HEIMS and contributors
// For license information, please see license.txt

// The operator's screen for one step (SPEC-012 FR-1204 to FR-1212; prototype docs/prototypes/migration-desk.html).
// Buttons whose conditions are not met are disabled with the reason on hover; the server checks the same conditions.

const STATUS_COLOUR = { "Not Started": "gray", Checked: "blue", Running: "orange", Migrated: "purple", Accepted: "green", Failed: "red" };

frappe.ui.form.on("Migration Step", {
	setup(frm) {
		frappe.realtime.on("heims_migrate_progress", (data) => {
			if (data.step !== frm.doc.name) return;
			frm.dashboard.show_progress(__("Working"), 100, `${data.entity}: ${data.done} ${__("rows")}`);
		});
		frappe.realtime.on("heims_migrate_done", (data) => {
			if (data.step !== frm.doc.name) return;
			frm.dashboard.hide_progress();
			frm.reload_doc();
		});
		frappe.realtime.on("heims_migrate_backup", () => {
			frappe.show_alert({ message: __("Site backup completed"), indicator: "green" });
			frm.refresh();
		});
	},

	refresh(frm) {
		frm.disable_save();
		frm.page.set_indicator(__(frm.doc.status), STATUS_COLOUR[frm.doc.status] || "gray");
		frappe.call("heims_migrate.api.step_state", { step: frm.doc.name }).then((r) => draw(frm, r.message));
	},
});

function draw(frm, state) {
	frm.clear_custom_buttons();
	const p = state.problems;
	const run = state.running[0];

	const button = (label, why, action, primary) => {
		const btn = frm.add_custom_button(label, action);
		if (primary) btn.addClass("btn-primary");
		if (why) btn.prop("disabled", true).attr("title", why);
		return btn;
	};

	button(frm.doc.step_no === 0 ? __("Check Source") : __("Check"), p.check, () => {
		if (frm.doc.step_no === 0) {
			frappe.call({ method: "heims_migrate.api.check_source", args: { source: frm.doc.source }, freeze: true })
				.then(() => frappe.set_route("Form", "Migration Source", frm.doc.source));
			return;
		}
		frappe.call("heims_migrate.api.check_step", { step: frm.doc.name }).then(() => started(frm, __("Check")));
	});

	if (frm.doc.step_no > 0) {
		const b = state.backup;
		const label = b.file && b.age_minutes < 60 ? __("Backup ✓ {0} min ago", [b.age_minutes]) : __("Take Backup");
		button(label, p.backup, () => {
			frappe.call("heims_migrate.api.take_backup").then(() =>
				frappe.show_alert({ message: __("Backup started. Migrate unlocks when it finishes."), indicator: "blue" })
			);
		});
		button(__("Migrate"), p.migrate, () => {
			frappe.confirm(
				__("Load step {0} into this site? Every row goes through HEIMS rules; running it again creates no duplicates.", [frm.doc.step_no]),
				() => frappe.call("heims_migrate.api.migrate_step", { step: frm.doc.name }).then(() => started(frm, __("Migrate")))
			);
		}, true);
		button(__("Reconcile"), p.reconcile, () => {
			frappe.call({ method: "heims_migrate.api.reconcile_step", args: { step: frm.doc.name }, freeze: true,
				freeze_message: __("Reading HiGrade and the map...") }).then(() => frm.reload_doc());
		});
		button(__("Samples"), p.reconcile, () => show_samples(frm), false);
	}

	button(__("Accept"), p.accept, () => {
		frappe.prompt(
			{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks"), description: __("For example: reviewed with the college office") },
			({ remarks }) => frappe.call("heims_migrate.api.accept_step", { step: frm.doc.name, remarks }).then(() => frm.reload_doc()),
			__("Accept step {0}", [frm.doc.step_no]), __("Accept")
		);
	});

	if (run) {
		const cancel = frm.add_custom_button(__("Cancel {0}", [run.name]), () =>
			frappe.call("heims_migrate.api.cancel_run", { run: run.name }).then(() => frm.reload_doc())
		);
		cancel.addClass("btn-danger");
		frm.dashboard.show_progress(__("{0} {1}", [run.mode, run.status]), 100, __("{0} rows so far", [run.rows_done || 0]));
	}

	frm.dashboard.clear_headline();
	const message = headline(frm, state);
	if (message) frm.dashboard.set_headline_alert(message.text, message.colour);

	frm.add_custom_button(__("Exceptions"), () =>
		frappe.set_route("List", "Migration Issue", { source: frm.doc.source, step_no: frm.doc.step_no, issue_type: "Exception", status: "Open" }), __("Issues"));
	frm.add_custom_button(__("Defaults"), () =>
		frappe.set_route("List", "Migration Issue", { source: frm.doc.source, step_no: frm.doc.step_no, issue_type: "Default" }), __("Issues"));
	frm.add_custom_button(__("Skipped"), () =>
		frappe.set_route("List", "Migration Issue", { source: frm.doc.source, step_no: frm.doc.step_no, issue_type: "Skipped" }), __("Issues"));
	frm.add_custom_button(__("Migration Map"), () =>
		frappe.set_route("List", "Migration Map", { source: frm.doc.source, step_no: frm.doc.step_no }), __("Issues"));
	frm.add_custom_button(__("Runs"), () => frappe.set_route("List", "Migration Run", { step: frm.doc.name }), __("Issues"));
}

function headline(frm, state) {
	const d = frm.doc;
	if (d.status === "Checked")
		return { colour: "blue", text: __("Check found {0} problem(s) and {1} default(s). Nothing was written. Export the issue lists for the college, or Migrate.", [d.exceptions, d.defaults]) };
	if (d.status === "Migrated" && (state.open_exceptions || d.difference))
		return { colour: "orange", text: __("{0} open exception(s), difference {1}. Correct the rows in HiGrade and Migrate again, or close an exception as Accepted Loss.", [state.open_exceptions, d.difference]) };
	if (d.status === "Migrated") return { colour: "green", text: __("Every row is accounted for. Accept to unlock the next step.") };
	if (d.status === "Accepted") return { colour: "green", text: __("Accepted by {0} on {1}.", [d.accepted_by, frappe.datetime.str_to_user(d.accepted_on)]) };
	if (d.status === "Failed") return { colour: "red", text: __("The last run stopped with an error. Open Runs to see it; running the step again is safe.") };
	return null;
}

function started(frm, what) {
	frappe.show_alert({ message: __("{0} started. You will get a notification when it ends.", [what]), indicator: "blue" });
	frm.reload_doc();
}

function show_samples(frm) {
	frappe.call({ method: "heims_migrate.api.sample_step", args: { step: frm.doc.name }, freeze: true }).then((r) => {
		const rows = r.message || [];
		const esc = frappe.utils.escape_html;
		const body = rows.length
			? `<table class="table table-bordered table-sm"><thead><tr><th>${__("Entity")}</th><th>${__("HiGrade row")}</th><th>${__("Field")}</th><th>${__("HiGrade")}</th><th>${__("HEIMS")}</th></tr></thead><tbody>${rows
					.map((s) => `<tr><td>${esc(s.entity)}</td><td>${esc(s.row)}</td><td>${esc(s.field)}</td><td>${esc(s.higrade)}</td><td>${esc(s.heims)}</td></tr>`)
					.join("")}</tbody></table>`
			: `<p class="text-muted">${__("Nothing migrated yet.")}</p>`;
		const d = new frappe.ui.Dialog({ title: __("HiGrade and HEIMS side by side"), size: "extra-large", fields: [{ fieldtype: "HTML", fieldname: "t" }] });
		d.fields_dict.t.$wrapper.html(body);
		d.show();
	});
}
