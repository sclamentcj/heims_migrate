// Migration Desk: the mig-bk "HiGrade Migration" page, reshaped for steps (SPEC-012). Choose a college source, check
// it, check and migrate each step, follow progress, read readiness, close issues, reconcile and accept, and keep the
// college's settings. Every action is checked again on the server; disabled buttons show the server's reason.
const MD_API = "heims_migrate.api.";
const MD_PAGE = "heims_migrate.page_api.";
const MD_STAGES = [__("Checked"), __("Migrated"), __("Accepted")];
const MD_STAGE = { "Not Started": 0, Checked: 1, Failed: 1, Running: 1, Migrated: 2, Accepted: 3 };

frappe.pages["migration-desk"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Migration Desk"), single_column: true });
	wrapper.md = new MigrationDesk(page);
};

frappe.pages["migration-desk"].on_page_show = function (wrapper) {
	wrapper.md && wrapper.md.refresh();
};

const md_e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
const md_n = (v) => (v || 0).toLocaleString();
const md_when = (v) => (v ? frappe.datetime.str_to_user(v) : "");
const md_badge = (text, colour) => `<span class="hm-badge ${colour || ""}">${md_e(text)}</span>`;
const MD_STATUS_COLOUR = { Checked: "blue", Running: "blue", Migrated: "orange", Accepted: "green", Failed: "red" };
const MD_RUN_COLOUR = { Completed: "green", Failed: "red", Cancelled: "red", Queued: "blue", Running: "blue" };
const MD_TYPE_COLOUR = { Exception: "red", Default: "orange", Skipped: "" };

class MigrationDesk {
	constructor(page) {
		this.page = page;
		this.tab = "overview";
		this.data = null;
		this.source = frappe.route_options?.source || localStorage.getItem("md_source") || null;
		this.setup_actions();
		this.setup_body();
		this.setup_realtime();
	}

	// ------------------------------------------------------------------ frame
	setup_actions() {
		this.source_field = this.page.add_field({
			fieldtype: "Select",
			fieldname: "source",
			label: __("College"),
			change: () => {
				const value = this.source_field.get_value();
				if (value && value !== this.source) {
					this.source = value;
					localStorage.setItem("md_source", value);
					this.refresh();
				}
			},
		});
		this.page.set_primary_action(__("Check Source"), () => this.check_source(), "refresh");
		this.page.set_secondary_action(__("Take Backup"), () => this.take_backup());
		this.page.add_menu_item(__("New College Source"), () => frappe.new_doc("Migration Source"));
		this.page.add_menu_item(__("Open College Source"), () => this.source && frappe.set_route("Form", "Migration Source", this.source));
		this.page.add_menu_item(__("All Runs"), () => frappe.set_route("List", "Migration Run", { source: this.source }));
		this.page.add_menu_item(__("All Issues"), () => frappe.set_route("List", "Migration Issue", { source: this.source }));
	}

	setup_body() {
		const tabs = [
			["overview", __("Overview")],
			["readiness", __("Readiness")],
			["issues", __("Issues")],
			["recon", __("Reconciliation")],
			["config", __("Configuration")],
		];
		this.$body = $(`<div class="hm">
			<div class="hm-tabs">${tabs
				.map(([k, l]) => `<button class="hm-tab ${k === this.tab ? "active" : ""}" data-tab="${k}">${l}${k === "issues" ? '<span class="count"></span>' : ""}</button>`)
				.join("")}</div>
			${tabs.map(([k]) => `<section class="hm-view ${k === this.tab ? "active" : ""}" data-view="${k}"></section>`).join("")}
		</div>`).appendTo(this.page.main);
		this.$body.on("click", ".hm-tab", (e) => this.go($(e.currentTarget).data("tab")));
	}

	setup_realtime() {
		frappe.realtime.on("heims_migrate_progress", (msg) => {
			const run = this.data?.run;
			if (!run || msg.run !== run.name) return;
			run.rows_done = msg.done;
			run.entity = msg.entity;
			this.render_run();
		});
		frappe.realtime.on("heims_migrate_done", () => this.refresh());
		frappe.realtime.on("heims_migrate_backup", () => {
			frappe.show_alert({ message: __("Backup finished"), indicator: "green" });
			this.refresh();
		});
	}

	view(name) {
		return this.$body.find(`[data-view="${name}"]`);
	}

	go(tab, opts = {}) {
		this.tab = tab;
		this.$body.find(".hm-tab").each((_, el) => $(el).toggleClass("active", $(el).data("tab") === tab));
		this.$body.find(".hm-view").each((_, el) => $(el).toggleClass("active", $(el).data("view") === tab));
		if (opts.step_no != null) this.step_no = opts.step_no;
		if (tab === "readiness") this.load_readiness();
		if (tab === "issues") this.load_issues(opts);
		if (tab === "recon") this.load_recon();
		if (tab === "config") this.load_config();
	}

	built_steps() {
		return (this.data?.steps || []).filter((s) => s.built && s.step_no > 0);
	}

	step_by_no(no) {
		return (this.data?.steps || []).find((s) => s.step_no === Number(no));
	}

	step_select(cls) {
		const steps = this.built_steps();
		if (this.step_no == null || !steps.some((s) => s.step_no === Number(this.step_no))) {
			const next = steps.find((s) => s.status !== "Accepted") || steps[0];
			this.step_no = next ? next.step_no : null;
		}
		return `<select class="form-control input-sm ${cls}">${steps
			.map((s) => `<option value="${s.step_no}" ${s.step_no === Number(this.step_no) ? "selected" : ""}>${__("Step {0}", [s.step_no])} · ${md_e(s.title)}</option>`)
			.join("")}</select>`;
	}

	// ------------------------------------------------------------------ data
	async refresh() {
		const data = await frappe.xcall(MD_PAGE + "page_data", { source: this.source }, "GET");
		this.data = data;
		this.source = data.source?.name || null;
		this.source_field.df.options = (data.sources || []).map((s) => ({ value: s.name, label: s.label ? `${s.name} · ${s.label}` : s.name }));
		this.source_field.refresh();
		this.source_field.set_value(this.source || "");
		this.page.btn_primary.toggle(!!(data.can_manage && this.source));
		this.page.btn_secondary.toggle(!!(data.can_migrate && this.source));
		if (data.source) {
			const ready = data.source.status === "Ready";
			this.page.set_indicator(ready ? __("Source ready") : __("Source not ready"), ready ? "green" : "red");
		} else {
			this.page.clear_indicator();
		}
		this.$body.find('.hm-tab[data-tab="issues"] .count').text(data.open_exceptions || "");
		this.render_overview();
		if (this.tab !== "overview") this.go(this.tab);
		this.schedule_poll();
	}

	schedule_poll() {
		clearTimeout(this.poll_timer);
		if (!this.data?.run?.active) return;
		this.poll_timer = setTimeout(() => {
			if (frappe.get_route()[0] === "migration-desk") this.poll_run();
		}, 4000);
	}

	async poll_run() {
		const run = await frappe.xcall(MD_PAGE + "run_progress", { run: this.data.run.name }, "GET");
		const was_active = this.data.run.active;
		run.entity = run.entity || this.data.run.entity;
		// The run row changes only at a commit; live events between commits are ahead of it.
		if (run.name === this.data.run.name) run.rows_done = Math.max(run.rows_done || 0, this.data.run.rows_done || 0);
		this.data.run = run;
		if (was_active && !run.active) return this.refresh();
		this.render_run();
		this.schedule_poll();
	}

	// ------------------------------------------------------------------ actions
	async check_source() {
		frappe.show_alert({ message: __("Checking the source…"), indicator: "blue" });
		await frappe.xcall(MD_API + "check_source", { source: this.source });
		this.refresh();
	}

	async take_backup() {
		await frappe.xcall(MD_API + "take_backup");
		frappe.show_alert({ message: __("Backup started. The page updates when it is done."), indicator: "blue" });
	}

	async run_step(step, mode) {
		if (step.step_no === 0) return this.check_source();
		const start = async () => {
			const run = await frappe.xcall(MD_API + (mode === "Check" ? "check_step" : "migrate_step"), { step: step.name });
			frappe.show_alert({ message: __("{0} of step {1} queued ({2})", [__(mode), step.step_no, run]), indicator: "blue" });
			this.refresh();
		};
		if (mode === "Migrate") {
			frappe.confirm(
				__("Migrate step {0} ({1}) into this site? Records are created or updated in HEIMS. A backup from the last hour is on file.", [step.step_no, md_e(step.title)]),
				start
			);
		} else {
			start();
		}
	}

	// ------------------------------------------------------------------ overview
	render_overview() {
		const $v = this.view("overview");
		const d = this.data;
		if (!d.source) {
			$v.html(`<div class="hm-panel hm-panel-body">
				<p>${__("No college source yet. A source is the HiGrade database of one college, read through a read-only account.")}</p>
				${d.can_manage ? `<button class="btn btn-primary btn-sm md-new-source">${__("New College Source")}</button>` : ""}
			</div>`);
			$v.find(".md-new-source").on("click", () => frappe.new_doc("Migration Source"));
			return;
		}
		const s = d.source;
		const ready = s.status === "Ready";
		const backup = d.backup || {};
		const backup_text = backup.file
			? __("{0} min ago", [md_n(backup.age_minutes)])
			: __("None on file");
		const backup_old = !backup.file || backup.age_minutes > 60;
		const first_line = (s.check_report || "").split("\n").find((l) => l.trim()) || __("Not checked yet");
		$v.html(`
			<div class="hm-panel">
				<div class="hm-panel-head"><h4>${__("Source")}</h4>${md_badge(s.status || __("Not Checked"), ready ? "green" : "red")}
					<div class="right"><a class="small md-open-source">${__("Open settings")}</a></div></div>
				<div class="hm-panel-body">
					<div class="hm-kv">
						<div><span>${__("College")}</span><b>${md_e(s.name)}${s.label ? " · " + md_e(s.label) : ""}</b></div>
						<div><span>${__("Database")}</span><b>${md_e(s.database)} on ${md_e(s.host)}:${md_e(s.port)}</b></div>
						<div><span>${__("Read-only account")}</span><b>${md_e(s.db_user)}</b></div>
						<div><span>${__("HiGrade base module")}</span><b>${md_e(s.hgp_base_version || "—")}</b></div>
						<div><span>${__("Checked")}</span><b>${md_e(md_when(s.checked_on) || "—")}</b></div>
						<div><span>${__("Last site backup")}</span><b class="${backup_old ? "diff-bad" : ""}">${md_e(backup_text)}</b></div>
					</div>
					${ready ? "" : `<div class="hm-note red" style="margin-top:12px;white-space:pre-wrap">${md_e(s.check_report || first_line)}</div>`}
				</div>
			</div>
			<div class="md-run"></div>
			<div class="hm-phases md-steps"></div>
			${this.render_later()}
		`);
		$v.find(".md-open-source").on("click", () => frappe.set_route("Form", "Migration Source", s.name));
		this.render_run();
		this.render_cards();
	}

	render_later() {
		const later = (this.data.steps || []).filter((s) => !s.built);
		if (!later.length) return "";
		return `<div class="hm-panel"><div class="hm-panel-head"><h4>${__("Later steps")}</h4><span class="muted small">${__("Not built yet")}</span></div>
			<div class="hm-panel-body hm-later">${later.map((s) => `<span>${s.step_no} · ${md_e(s.title)}</span>`).join("")}</div></div>`;
	}

	render_run() {
		const $r = this.view("overview").find(".md-run");
		const run = this.data?.run;
		if (!run) {
			$r.html("");
			return;
		}
		const pct = run.in_scope ? Math.min(100, Math.round((100 * (run.rows_done || 0)) / run.in_scope)) : run.active ? 0 : 100;
		const title = `${__(run.mode)} · ${__("Step {0}", [run.step_no])} ${md_e(run.step_title || "")}`;
		const progress = run.active
			? `<div class="hm-prog">
					<div>${md_e(run.entity || __("Starting…"))}</div>
					<div class="hm-bar"><i style="width:${pct}%"></i></div>
					<div class="num small">${md_n(run.rows_done)}${run.in_scope ? " / " + md_n(run.in_scope) : ""} ${__("rows")}</div>
				</div>
				<div class="muted small">${__("Commits every 500 rows. You can leave this page; you will be notified when it finishes.")}</div>`
			: `<div class="small">${md_e(run.summary || "")}</div>`;
		$r.html(`<div class="hm-panel hm-run">
			<div class="hm-panel-head"><h4>${title}</h4>${md_badge(run.status, MD_RUN_COLOUR[run.status])}
				<span class="muted small">${__("started {0} by {1}", [md_e(md_when(run.started_on)), md_e(run.started_by)])}</span>
				<div class="right">
					${run.active && this.data.can_manage ? `<button class="btn btn-default btn-xs md-cancel">${__("Cancel")}</button>` : ""}
					<button class="btn btn-default btn-xs md-open-run">${__("Open")}</button>
				</div></div>
			<div class="hm-panel-body">${progress}
				${run.error?.length ? `<div class="hm-note red" style="margin-top:8px">${md_e(run.error[0])}</div>` : ""}
			</div></div>`);
		$r.find(".md-open-run").on("click", () => frappe.set_route("Form", "Migration Run", run.name));
		$r.find(".md-cancel").on("click", () =>
			frappe.confirm(__("Cancel run {0}? Rows already committed stay migrated; run it again to finish.", [run.name]), async () => {
				await frappe.xcall(MD_API + "cancel_run", { run: run.name });
				this.refresh();
			})
		);
	}

	render_cards() {
		const $c = this.view("overview").find(".md-steps");
		const d = this.data;
		const steps = (d.steps || []).filter((s) => s.built);
		$c.html(steps.map((s) => this.card_html(s)).join(""));
		$c.find("[data-act]").on("click", (e) => {
			const $b = $(e.currentTarget);
			if ($b.attr("disabled")) return;
			const step = this.step_by_no($b.closest("[data-step]").data("step"));
			const act = $b.data("act");
			if (act === "check") this.run_step(step, "Check");
			if (act === "migrate") this.run_step(step, "Migrate");
			if (act === "readiness") this.go("readiness", { step_no: step.step_no });
			if (act === "recon") this.go("recon", { step_no: step.step_no });
			if (act === "issues") this.go("issues", { step_no: step.step_no, status: "Open" });
			if (act === "form") frappe.set_route("Form", "Migration Step", step.name);
		});
	}

	card_html(s) {
		const d = this.data;
		const stage = MD_STAGE[s.status] ?? 0;
		const p = s.problems || {};
		const seg = MD_STAGES.map((_, i) => `<div class="hm-step ${i < stage ? "done" : i === stage && !p.migrate ? "now" : ""}"></div>`).join("");
		const has_run = s.last_check || s.last_run;
		const btn = (act, label, problem, primary, allowed = true) =>
			allowed
				? `<button class="btn btn-xs ${primary ? "btn-primary" : "btn-default"}" data-act="${act}" ${problem ? `disabled title="${md_e(problem)}"` : ""}>${label}</button>`
				: "";
		const migrate_problem = s.step_no === 0 ? null : p.migrate;
		const waiting = s.step_no > 0 && p.migrate && /accept/i.test(p.migrate) ? p.migrate : null;
		const stats =
			s.step_no === 0
				? `<div class="hm-note ${d.source.status === "Ready" ? "green" : "orange"} small">${
						d.source.status === "Ready" ? __("The source is ready. Accept step 0 to open step 1.") : __("Run Check Source until the source is Ready.")
					}</div>`
				: `<div class="hm-stats">
					<div class="hm-stat"><span>${__("HiGrade rows")}</span><b>${has_run ? md_n(s.in_scope) : "—"}</b></div>
					<div class="hm-stat"><span>${__("Migrated")}</span><b>${s.last_run ? md_n(s.migrated) : "—"}</b></div>
					<div class="hm-stat ${s.open_exceptions ? "bad" : ""}"><span>${__("Open exceptions")}</span><b>${has_run ? md_n(s.open_exceptions) : "—"}</b></div>
				</div>`;
		return `<div class="hm-panel hm-phase" data-step="${s.step_no}">
			<div class="hm-phase-top">
				<div class="hm-phase-no">${s.step_no}</div>
				<div><h5>${md_e(s.title)}</h5><div class="sub">${s.depends_on ? __("After step {0}", [md_e(s.depends_on)]) : __("First step")}</div></div>
				<div style="margin-left:auto">${md_badge(__(s.status), MD_STATUS_COLOUR[s.status])}</div>
			</div>
			${s.loads?.length ? `<div class="hm-loads"><span class="muted">${__("Loads")}:</span> ${s.loads.map((e) => `<span class="hm-load">${md_e(__(e))}</span>`).join("")}</div>` : ""}
			<div><div class="hm-steps">${seg}</div><div class="hm-step-labels">${MD_STAGES.map((l) => `<span>${l}</span>`).join("")}</div></div>
			${stats}
			${waiting ? `<div class="hm-why">${md_e(waiting)}</div>` : ""}
			${s.accepted_by ? `<div class="hm-why">${__("Accepted by {0} on {1}", [md_e(s.accepted_by), md_e(md_when(s.accepted_on))])}</div>` : ""}
			<div class="hm-actions">
				${s.step_no === 0 ? btn("check", __("Check Source"), p.check, false, d.can_manage) : btn("check", __("Check"), p.check, false, d.can_manage)}
				${s.step_no === 0 ? "" : btn("migrate", __("Migrate"), migrate_problem, true, d.can_migrate)}
				${s.step_no === 0 ? "" : btn("readiness", __("Readiness"), s.last_check ? null : __("Check the step first"))}
				${btn("recon", s.step_no === 0 ? __("Accept") : __("Reconcile"), s.step_no === 0 ? null : p.reconcile)}
				${s.step_no === 0 ? "" : btn("issues", __("Issues"), null)}
				${btn("form", __("Open"), null)}
			</div>
		</div>`;
	}

	// ------------------------------------------------------------------ readiness
	async load_readiness() {
		const $v = this.view("readiness");
		if (!this.source || !this.built_steps().length) return $v.html(`<div class="hm-panel hm-panel-body muted">${__("No step to show.")}</div>`);
		$v.html(`<div class="hm-filters">${this.step_select("md-rd-step")}
			<button class="btn btn-default btn-sm md-rd-check">${__("Check this step")}</button>
			<button class="btn btn-default btn-sm md-rd-export">${__("Export")}</button></div><div class="md-rd-body"></div>`);
		$v.find(".md-rd-step").on("change", (e) => {
			this.step_no = Number(e.target.value);
			this.load_readiness();
		});
		const step = this.step_by_no(this.step_no);
		$v.find(".md-rd-check").toggle(!!this.data.can_manage).prop("disabled", !!step.problems?.check).attr("title", step.problems?.check || "")
			.on("click", () => this.run_step(step, "Check"));
		const rows = await frappe.xcall(MD_PAGE + "readiness", { source: this.source, step_no: this.step_no }, "GET");
		const sum = (t) => rows.filter((r) => r.issue_type === t && !r.waits_for).reduce((a, r) => a + r.n_rows, 0);
		const waiting = rows.filter((r) => r.waits_for).reduce((a, r) => a + r.n_rows, 0);
		$v.find(".md-rd-export").on("click", () =>
			frappe.tools.downloadify(
				[[__("Entity"), __("Type"), __("Rule"), __("Waits for"), __("Rows"), __("Sample rows")]].concat(
					rows.map((r) => [r.entity, r.issue_type, r.reason, r.waits_for || "", r.n_rows, r.sample_ids.join(" ")])
				),
				null,
				`readiness-${this.source}-step-${this.step_no}`
			)
		);
		const $b = $v.find(".md-rd-body");
		if (!step.last_check) return $b.html(`<div class="hm-panel hm-panel-body muted">${__("This step has not been checked yet.")}</div>`);
		$b.html(`
			<div class="hm-note blue">${__("From the last Check of step {0} on {1}. Check only reads HiGrade; HEIMS validations that the step does not repeat appear at Migrate.", [step.step_no, md_e(md_when(step.last_check))])}</div>
			<div class="hm-grid2 md-grid3">
				<div class="hm-panel hm-panel-body"><span class="muted small">${__("Rows the college must fix")}</span><div class="hm-total diff-bad">${md_n(sum("Exception"))}</div></div>
				<div class="hm-panel hm-panel-body"><span class="muted small">${__("Rows waiting for an earlier step")}</span><div class="hm-total" style="color:var(--text-on-blue)">${md_n(waiting)}</div>
					${waiting ? `<span class="muted small">${__("They load once that step is migrated; check this step again then.")}</span>` : ""}</div>
				<div class="hm-panel hm-panel-body"><span class="muted small">${__("Rows that will use a default")}</span><div class="hm-total" style="color:var(--text-on-orange)">${md_n(sum("Default"))}</div></div>
			</div>
			<div class="hm-panel">
				<div class="hm-panel-head"><h4>${__("Rules")}</h4><span class="muted small">${__("{0} skipped rows not shown as problems", [md_n(sum("Skipped"))])}</span></div>
				${rows.length ? rows.map((r) => this.rule_html(r)).join("") : `<div class="empty">${__("Nothing to fix: every row will load.")}</div>`}
			</div>`);
		$b.on("click", ".hm-rule", (e) => $(e.currentTarget).toggleClass("open"));
	}

	rule_html(r) {
		const more = r.n_rows - r.sample_ids.length;
		const kind = r.waits_for ? __("Waiting") : r.issue_type === "Exception" ? __("College fix") : __(r.issue_type);
		const colour = r.waits_for ? "blue" : MD_TYPE_COLOUR[r.issue_type];
		return `<div class="hm-rule">
				<div><b>${md_e(r.reason)}</b><span class="muted small">${md_e(r.entity)}${r.waits_for ? " · " + __("waits for {0}", [md_e(r.waits_for)]) : ""}</span></div>
				<div class="num">${md_n(r.n_rows)}</div>
				<div class="kind">${md_badge(kind, colour)}</div>
				<div class="chev">›</div>
			</div>
			<div class="hm-rule-detail small">${r.sample_ids.map((id) => `<code>#${md_e(id)}</code>`).join(" ")}${more > 0 ? " " + __("and {0} more", [md_n(more)]) : ""}</div>`;
	}

	// ------------------------------------------------------------------ issues
	async load_issues(opts = {}) {
		const $v = this.view("issues");
		if (!this.source) return $v.html("");
		this.issue_filters = Object.assign(
			{ step_no: "all", issue_type: "Exception", status: "Open", origin: "" },
			this.issue_filters || {},
			opts.step_no != null ? { step_no: String(opts.step_no) } : {},
			opts.status ? { status: opts.status } : {}
		);
		const f = this.issue_filters;
		const sel = (cls, options, value) =>
			`<select class="form-control input-sm ${cls}">${options.map(([v, l]) => `<option value="${v}" ${String(v) === String(value) ? "selected" : ""}>${l}</option>`).join("")}</select>`;
		$v.html(`<div class="hm-filters">
				${sel("md-f-step", [["all", __("All steps")]].concat(this.built_steps().map((s) => [s.step_no, `${__("Step {0}", [s.step_no])} · ${md_e(s.title)}`])), f.step_no)}
				${sel("md-f-type", [["", __("All types")], ["Exception", __("Exceptions")], ["Default", __("Defaults")], ["Skipped", __("Skipped")]], f.issue_type)}
				${sel("md-f-status", [["Open", __("Open")], ["Closed", __("Closed")], ["All", __("All")]], f.status)}
				${sel("md-f-origin", [["", __("Check and Migrate")], ["Migrate", __("From Migrate")], ["Check", __("From Check")]], f.origin)}
				<button class="btn btn-default btn-sm md-f-export">${__("Export")}</button>
			</div><div class="hm-panel md-issues"><div class="empty">${__("Loading…")}</div></div>`);
		$v.find("select").on("change", () => {
			this.issue_filters = {
				step_no: $v.find(".md-f-step").val(),
				issue_type: $v.find(".md-f-type").val(),
				status: $v.find(".md-f-status").val(),
				origin: $v.find(".md-f-origin").val(),
			};
			this.load_issues();
		});
		const data = await frappe.xcall(MD_PAGE + "issue_list", Object.assign({ source: this.source }, f), "GET");
		$v.find(".md-f-export").on("click", () =>
			frappe.tools.downloadify(
				[[__("Step"), __("Entity"), __("Type"), __("From"), __("Source row"), __("Reason"), __("Waits for"), __("Status")]].concat(
					data.rows.map((r) => [r.step_no, r.entity, r.issue_type, r.origin, `${r.source_table} #${r.source_id}`, r.reason, r.waits_for || "", r.closed_as || r.status])
				),
				null,
				`issues-${this.source}`
			)
		);
		const can_close = (r) => this.data.can_manage && r.status === "Open" && r.issue_type === "Exception" && r.origin === "Migrate";
		$v.find(".md-issues").html(`<div class="hm-table-wrap"><table>
			<thead><tr><th>${data.rows.some(can_close) ? `<input type="checkbox" class="md-sel-all" title="${__("Select all shown")}">` : ""}</th><th>${__("Step")}</th><th>${__("Entity")}</th><th>${__("Type")}</th><th>${__("Source row")}</th><th>${__("Reason")}</th><th>${__("Waits for")}</th><th>${__("Status")}</th><th></th></tr></thead>
			<tbody>${
				data.rows.length
					? data.rows
							.map(
								(r) => `<tr>
						<td>${can_close(r) ? `<input type="checkbox" class="md-sel" data-name="${md_e(r.name)}">` : ""}</td>
						<td class="num">${r.step_no}</td><td>${md_e(r.entity)}</td>
						<td>${md_badge(__(r.issue_type), MD_TYPE_COLOUR[r.issue_type])}<div class="muted small">${__(r.origin)}</div></td>
						<td><a href="/app/migration-issue/${encodeURIComponent(r.name)}">${md_e(r.source_table)} #${md_e(r.source_id)}</a>${r.source_label && r.source_label !== `${r.source_table} #${r.source_id}` ? `<div class="muted small">${md_e(r.source_label)}</div>` : ""}</td>
						<td>${md_e(r.reason)}${r.close_reason ? `<div class="muted small">${md_e(r.close_reason)}</div>` : ""}</td>
						<td class="small">${md_e(r.waits_for)}</td>
						<td>${r.status === "Open" ? md_badge(__("Open"), "red") : md_badge(__(r.closed_as || "Closed"), "green")}</td>
						<td>${can_close(r) ? `<button class="btn btn-default btn-xs md-close" data-name="${md_e(r.name)}">${__("Accept loss")}</button>` : ""}</td>
					</tr>`
							)
							.join("")
					: `<tr><td colspan="9" class="empty">${__("No issues match.")}</td></tr>`
			}</tbody></table></div>
			${data.total > data.rows.length ? `<div class="hm-panel-body muted small">${__("Showing {0} of {1}. Export or narrow the filters to see the rest.", [md_n(data.rows.length), md_n(data.total)])}</div>` : ""}`);
		$v.find(".md-close").on("click", (e) => this.close_issue($(e.currentTarget).data("name")));
		const $bulk = $(`<button class="btn btn-default btn-sm md-close-sel" disabled>${__("Accept loss for selected")}</button>`).insertAfter($v.find(".md-f-export"));
		const selected = () => $v.find(".md-sel:checked").map((_i, el) => $(el).data("name")).get();
		const sync = () => {
			const n = selected().length;
			$bulk.prop("disabled", !n).text(n ? __("Accept loss for {0} selected", [n]) : __("Accept loss for selected"));
		};
		$v.find(".md-sel").on("change", sync);
		$v.find(".md-sel-all").on("change", (e) => {
			$v.find(".md-sel").prop("checked", e.target.checked);
			sync();
		});
		$bulk.toggle(data.rows.some(can_close));
		$bulk.on("click", () => this.close_issue(selected()));
	}

	close_issue(names) {
		names = [].concat(names);
		const d = new frappe.ui.Dialog({
			title: names.length > 1 ? __("Close {0} exceptions as Accepted Loss", [names.length]) : __("Close as Accepted Loss"),
			fields: [
				{ fieldtype: "HTML", options: `<div class="hm-note orange">${__("The row stays out of HEIMS. If the college fixes it in HiGrade later, migrate the step again and it loads.")}</div>` },
				{ fieldtype: "Small Text", fieldname: "reason", label: __("Reason"), reqd: 1 },
			],
			primary_action_label: __("Close"),
			primary_action: async (v) => {
				await frappe.xcall(MD_API + "close_issues", { issues: JSON.stringify(names), reason: v.reason });
				d.hide();
				frappe.show_alert({ message: __("Closed"), indicator: "green" });
				this.refresh();
			},
		});
		d.show();
	}

	// ------------------------------------------------------------------ reconciliation
	async load_recon() {
		const $v = this.view("recon");
		if (!this.source) return $v.html("");
		if (this.step_no === 0) {
			return this.render_accept_only($v, this.step_by_no(0));
		}
		if (!this.built_steps().length) return $v.html("");
		$v.html(`<div class="hm-filters">${this.step_select("md-rc-step")}</div><div class="md-rc-body"><div class="hm-panel empty">${__("Loading…")}</div></div>`);
		$v.find(".md-rc-step").on("change", (e) => {
			this.step_no = Number(e.target.value);
			this.load_recon();
		});
		const step = this.step_by_no(this.step_no);
		const r = await frappe.xcall(MD_PAGE + "reconciliation", { step: step.name }, "GET");
		const clear = !r.open_exceptions && !r.totals.difference;
		const $b = $v.find(".md-rc-body");
		$b.html(`
			${r.reconcile_problem ? `<div class="hm-note blue">${md_e(r.reconcile_problem)}</div>` : !clear ? `<div class="hm-note orange">${__("Not clear yet: {0} open exceptions, difference {1}. Fix them in HiGrade and migrate again, or close them as Accepted Loss.", [md_n(r.open_exceptions), md_n(r.totals.difference)])}</div>` : ""}
			<div class="hm-panel">
				<div class="hm-panel-head"><h4>${__("Counts per entity")}</h4>${md_badge(__(r.status), MD_STATUS_COLOUR[r.status])}
					<span class="muted small">${r.last_run ? __("last migrated {0}", [md_e(md_when(r.last_run))]) : ""}</span>
					<div class="right">
						<button class="btn btn-default btn-xs md-recount" ${r.reconcile_problem ? `disabled title="${md_e(r.reconcile_problem)}"` : ""}>${__("Recount")}</button>
						<button class="btn btn-default btn-xs md-rc-export">${__("Export")}</button>
					</div></div>
				<div class="hm-table-wrap"><table>
					<thead><tr><th>${__("Entity")}</th><th class="num">${__("HiGrade rows")}</th><th class="num">${__("Created")}</th><th class="num">${__("Updated")}</th><th class="num">${__("Unchanged")}</th><th class="num">${__("Skipped")}</th><th class="num">${__("Exceptions")}</th><th class="num">${__("Defaults")}</th><th class="num">${__("Difference")}</th></tr></thead>
					<tbody>${
						r.entities.length
							? r.entities
									.map(
										(e) => `<tr><td>${md_e(e.entity)}</td><td class="num">${md_n(e.in_scope)}</td><td class="num">${md_n(e.created)}</td><td class="num">${md_n(e.updated)}</td>
								<td class="num">${md_n(e.unchanged)}</td><td class="num">${md_n(e.skipped)}</td>
								<td class="num">${e.exceptions ? `<a class="md-exc" data-step="${r.step_no}">${md_n(e.exceptions)}</a>` : 0}</td>
								<td class="num">${md_n(e.defaults)}</td><td class="num ${e.difference ? "diff-bad" : "diff-ok"}">${md_n(e.difference)}</td></tr>`
									)
									.join("")
							: `<tr><td colspan="9" class="empty">${__("No counts yet.")}</td></tr>`
					}</tbody></table></div>
			</div>
			<div class="hm-panel md-samples">
				<div class="hm-panel-head"><h4>${__("Samples")}</h4><span class="muted small">${__("Random migrated rows, HiGrade beside HEIMS")}</span>
					<div class="right"><button class="btn btn-default btn-xs md-sample" ${r.reconcile_problem ? "disabled" : ""}>${__("New sample")}</button></div></div>
				<div class="md-sample-body"><div class="empty">${r.reconcile_problem ? "" : __("Loading…")}</div></div>
			</div>
			<div class="md-accept"></div>`);
		$b.find(".md-exc").on("click", () => this.go("issues", { step_no: r.step_no, status: "All" }));
		$b.find(".md-recount").on("click", async () => {
			await frappe.xcall(MD_API + "reconcile_step", { step: step.name });
			frappe.show_alert({ message: __("Recounted"), indicator: "green" });
			await this.refresh();
		});
		$b.find(".md-rc-export").on("click", () =>
			frappe.tools.downloadify(
				[[__("Entity"), __("HiGrade rows"), __("Created"), __("Updated"), __("Unchanged"), __("Skipped"), __("Exceptions"), __("Defaults"), __("Difference")]].concat(
					r.entities.map((e) => [e.entity, e.in_scope, e.created, e.updated, e.unchanged, e.skipped, e.exceptions, e.defaults, e.difference])
				),
				null,
				`reconciliation-${this.source}-step-${r.step_no}`
			)
		);
		$b.find(".md-sample").on("click", () => this.load_samples(step));
		if (!r.reconcile_problem) this.load_samples(step);
		this.render_accept($b.find(".md-accept"), step, r);
	}

	async load_samples(step) {
		const $s = this.view("recon").find(".md-sample-body");
		const rows = await frappe.xcall(MD_API + "sample_step", { step: step.name });
		$s.html(`<div class="hm-table-wrap"><table>
			<thead><tr><th>${__("Entity")}</th><th>${__("Source row")}</th><th>${__("Field")}</th><th>${__("HiGrade")}</th><th>${__("HEIMS")}</th></tr></thead>
			<tbody>${
				rows.length
					? rows.map((x) => `<tr><td>${md_e(x.entity)}</td><td class="small">${md_e(x.row)}</td><td>${md_e(x.field)}</td><td>${md_e(x.higrade)}</td><td>${md_e(x.heims)}</td></tr>`).join("")
					: `<tr><td colspan="5" class="empty">${__("No sample fields for this step.")}</td></tr>`
			}</tbody></table></div>`);
	}

	render_accept($box, step, r) {
		if (r.accepted_by) {
			$box.html(`<div class="hm-panel"><div class="hm-panel-head"><h4>${__("Acceptance")}</h4></div><div class="hm-panel-body">
				<div class="hm-sign done">${__("Accepted by {0} on {1}", [md_e(r.accepted_by), md_e(md_when(r.accepted_on))])}${r.acceptance_remarks ? " · " + md_e(r.acceptance_remarks) : ""}</div></div></div>`);
			return;
		}
		const problem = r.accept_problem;
		$box.html(`<div class="hm-panel"><div class="hm-panel-head"><h4>${__("Acceptance")}</h4>
			<span class="muted small">${__("Accepting opens the steps that depend on this one.")}</span></div>
			<div class="hm-panel-body"><div class="hm-sign">
				${problem ? `<div class="hm-why">${md_e(problem)}</div>` : ""}
				<input class="form-control input-sm md-remarks" placeholder="${__("Remarks (optional)")}" ${problem || !this.data.can_manage ? "disabled" : ""}>
				<div><button class="btn btn-primary btn-sm md-accept-btn" ${problem || !this.data.can_manage ? "disabled" : ""}>${__("Accept step {0}", [step.step_no])}</button></div>
			</div></div></div>`);
		$box.find(".md-accept-btn").on("click", () =>
			frappe.confirm(__("Accept step {0} ({1})?", [step.step_no, md_e(step.title)]), async () => {
				await frappe.xcall(MD_API + "accept_step", { step: step.name, remarks: $box.find(".md-remarks").val() });
				frappe.show_alert({ message: __("Step {0} accepted", [step.step_no]), indicator: "green" });
				await this.refresh();
			})
		);
	}

	render_accept_only($v, step) {
		$v.html(`<div class="hm-filters">${this.step_select("md-rc-step")}</div><div class="md-accept"></div>`);
		$v.find(".md-rc-step").on("change", (e) => {
			this.step_no = Number(e.target.value);
			this.load_recon();
		});
		const problem = step.status === "Accepted" ? null : step.problems?.accept;
		this.render_accept($v.find(".md-accept"), step, { accepted_by: step.accepted_by, accepted_on: step.accepted_on, accept_problem: problem });
	}

	// ------------------------------------------------------------------ configuration
	async load_config() {
		const $v = this.view("config");
		if (!this.source) return $v.html("");
		const c = await frappe.xcall(MD_PAGE + "configuration", { source: this.source }, "GET");
		this.cfg = c;
		const ro = c.can_manage ? "" : "disabled";
		const map_names = Object.keys(c.maps);
		this.map_name = this.map_name && c.maps[this.map_name] ? this.map_name : map_names[0];
		$v.html(`
			<div class="hm-panel"><div class="hm-panel-head"><h4>${__("Settings")}</h4><span class="muted small">${__("Empty fields use the shipped default, shown in grey.")}</span></div>
				<div class="hm-panel-body hm-kv">${c.settings
					.map((s) =>
						s.type === "check"
							? `<label class="hm-check"><input type="checkbox" data-key="${s.key}" ${s.value ? "checked" : ""} ${ro}> ${md_e(s.label)}</label>`
							: `<label class="hm-field">${md_e(s.label)}<input class="form-control input-sm hm-cfg-input" data-key="${s.key}" type="${s.type === "date" ? "date" : s.type === "float" ? "number" : "text"}"
								value="${md_e(s.value ?? "")}" placeholder="${md_e(s.default ?? "")}" ${ro}></label>`
					)
					.join("")}</div></div>
			<div class="hm-panel"><div class="hm-panel-head"><h4>${__("Value maps")}</h4>
				<select class="form-control input-sm md-map" style="width:auto">${map_names.map((m) => `<option ${m === this.map_name ? "selected" : ""}>${md_e(m)}</option>`).join("")}</select>
				<div class="right">${c.can_manage ? `<button class="btn btn-default btn-xs md-map-add">${__("Add value")}</button>` : ""}</div></div>
				<div class="hm-table-wrap md-map-body"></div></div>
			<div class="hm-panel"><div class="hm-panel-head"><h4>${__("Skip rules")}</h4><span class="muted small">${__("HiGrade rows to leave out on purpose; each is reported as Skipped.")}</span>
				<div class="right">${c.can_manage ? `<button class="btn btn-default btn-xs md-skip-add">${__("Add rule")}</button>` : ""}</div></div>
				<div class="hm-table-wrap md-skip-body"></div></div>
			<div class="hm-actions">
				${c.can_manage ? `<button class="btn btn-primary btn-sm md-cfg-save">${__("Save")}</button>
				<button class="btn btn-default btn-sm md-cfg-export">${__("Export configuration")}</button>
				<button class="btn btn-default btn-sm md-cfg-import">${__("Import configuration")}</button>` : ""}
			</div>`);
		this.render_map();
		this.render_skips();
		$v.find(".md-map").on("change", (e) => {
			this.collect_map();
			this.map_name = e.target.value;
			this.render_map();
		});
		$v.find(".md-map-add").on("click", () => {
			this.collect_map();
			c.maps[this.map_name].push({ source_value: "", target_value: "", is_default: 0 });
			this.render_map();
		});
		$v.find(".md-skip-add").on("click", () => {
			this.collect_skips();
			c.skip_rules.push({ step: "", source_table: "", field: "", value: "", reason: "" });
			this.render_skips();
		});
		$v.find(".md-cfg-save").on("click", () => this.save_config());
		$v.find(".md-cfg-export").on("click", async () => {
			const data = await frappe.xcall(MD_API + "export_settings", { source: this.source });
			const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
			const a = document.createElement("a");
			a.href = URL.createObjectURL(blob);
			a.download = `heims-migrate-${this.source}.json`;
			a.click();
		});
		$v.find(".md-cfg-import").on("click", () => this.import_config());
	}

	render_map() {
		const rows = this.cfg.maps[this.map_name] || [];
		const ro = this.cfg.can_manage ? "" : "disabled";
		this.view("config").find(".md-map-body").html(`<table>
			<thead><tr><th>${__("HiGrade value")}</th><th>${__("HEIMS value")}</th><th></th></tr></thead>
			<tbody>${rows
				.map(
					(r, i) => `<tr data-i="${i}">
					<td>${r.is_default ? `<code>${md_e(r.source_value)}</code>` : `<input class="form-control md-sv" value="${md_e(r.source_value)}" ${ro}>`}</td>
					<td><input class="form-control md-tv" value="${md_e(r.target_value ?? "")}" ${ro}>${r.is_default && r.target_value !== r.default_value ? `<div class="muted small">${__("default: {0}", [md_e(r.default_value)])}</div>` : ""}</td>
					<td class="small">${r.is_default ? `<span class="muted">${__("default")}</span>` : this.cfg.can_manage ? `<a class="md-map-rm">${__("Remove")}</a>` : ""}</td>
				</tr>`
				)
				.join("")}</tbody></table>
			${rows.some((r) => r.source_value === "*") ? `<div class="hm-panel-body muted small">${__("* is the fallback for any value not listed; a row that uses it is reported as a Default.")}</div>` : ""}`);
		this.view("config").find(".md-map-rm").on("click", (e) => {
			this.collect_map();
			this.cfg.maps[this.map_name].splice($(e.currentTarget).closest("tr").data("i"), 1);
			this.render_map();
		});
	}

	collect_map() {
		const rows = this.cfg.maps[this.map_name] || [];
		this.view("config").find(".md-map-body tbody tr").each((_, tr) => {
			const r = rows[$(tr).data("i")];
			if (!r) return;
			if (!r.is_default) r.source_value = $(tr).find(".md-sv").val();
			r.target_value = $(tr).find(".md-tv").val();
		});
	}

	render_skips() {
		const ro = this.cfg.can_manage ? "" : "disabled";
		const steps = this.cfg.steps;
		this.view("config").find(".md-skip-body").html(`<table>
			<thead><tr><th>${__("Step")}</th><th>${__("Table")}</th><th>${__("Column")}</th><th>${__("Value")}</th><th>${__("Reason")}</th><th></th></tr></thead>
			<tbody>${
				this.cfg.skip_rules.length
					? this.cfg.skip_rules
							.map(
								(r, i) => `<tr data-i="${i}">
						<td><select class="form-control md-k-step" ${ro}><option value="">${__("Any")}</option>${steps.map((s) => `<option value="${s.no}" ${String(r.step) === String(s.no) ? "selected" : ""}>${s.no} · ${md_e(s.title)}</option>`).join("")}</select></td>
						<td><input class="form-control md-k-table" value="${md_e(r.source_table)}" ${ro}></td>
						<td><input class="form-control md-k-field" value="${md_e(r.field)}" ${ro}></td>
						<td><input class="form-control md-k-value" value="${md_e(r.value)}" ${ro}></td>
						<td><input class="form-control md-k-reason" value="${md_e(r.reason)}" ${ro}></td>
						<td class="small">${this.cfg.can_manage ? `<a class="md-skip-rm">${__("Remove")}</a>` : ""}</td></tr>`
							)
							.join("")
					: `<tr><td colspan="6" class="empty">${__("No skip rules.")}</td></tr>`
			}</tbody></table>`);
		this.view("config").find(".md-skip-rm").on("click", (e) => {
			this.collect_skips();
			this.cfg.skip_rules.splice($(e.currentTarget).closest("tr").data("i"), 1);
			this.render_skips();
		});
	}

	collect_skips() {
		this.view("config").find(".md-skip-body tbody tr[data-i]").each((_, tr) => {
			const r = this.cfg.skip_rules[$(tr).data("i")];
			const $t = $(tr);
			Object.assign(r, {
				step: $t.find(".md-k-step").val(),
				source_table: $t.find(".md-k-table").val(),
				field: $t.find(".md-k-field").val(),
				value: $t.find(".md-k-value").val(),
				reason: $t.find(".md-k-reason").val(),
			});
		});
	}

	async save_config() {
		this.collect_map();
		this.collect_skips();
		const $v = this.view("config");
		const settings = {};
		$v.find("[data-key]").each((_, el) => {
			settings[el.dataset.key] = el.type === "checkbox" ? (el.checked ? 1 : 0) : el.value;
		});
		const value_maps = [];
		Object.entries(this.cfg.maps).forEach(([map_name, rows]) =>
			rows.forEach((r) => value_maps.push({ map_name, source_value: r.source_value, target_value: r.target_value }))
		);
		const skip_rules = this.cfg.skip_rules.filter((r) => r.source_table && r.field);
		await frappe.xcall(MD_PAGE + "save_configuration", { source: this.source, data: JSON.stringify({ settings, value_maps, skip_rules }) });
		frappe.show_alert({ message: __("Configuration saved. Check the steps again to see its effect."), indicator: "green" });
		this.load_config();
	}

	import_config() {
		const input = document.createElement("input");
		input.type = "file";
		input.accept = ".json,application/json";
		input.onchange = () => {
			const file = input.files[0];
			if (!file) return;
			file.text().then((text) =>
				frappe.confirm(__("Replace this college's settings, value maps and skip rules with {0}?", [md_e(file.name)]), async () => {
					await frappe.xcall(MD_API + "import_settings", { source: this.source, data: text });
					frappe.show_alert({ message: __("Configuration imported"), indicator: "green" });
					this.load_config();
				})
			);
		};
		input.click();
	}
}
