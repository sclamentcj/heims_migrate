# Tasks: HiGrade Data Migration, Step 0 and Steps 1 to 4

## Metadata
- Plan ID: PLAN-012
- Spec ID: SPEC-012 (v0.1)
- Status: Approved (2026-12-15)

Delivery classes:
- R1: the app can check a source;
- R2: steps 1 to 4 load on the fixture;
- R3: pilot evidence on `hgp_dbcy`.

The tests named here (TC-12xx) are described in the test plan written with TASK-1213.

## EPIC 00 — Platform Foundation

### TASK-1201 — Scaffold the app
- Objective: an installable, empty `heims_migrate` app.
- Requirements: FR-1201.
- Dependencies: none.
- Repository areas: `apps/heims_migrate` (root files, `heims_migrate/hooks.py`, `pyproject.toml`).
- Implementation work:
  - copy the `bench new-app` output from `mig-bk` commit 00e4911;
  - set `required_apps = ["heims_core"]`, the version, the README (purpose, install, link to INT-012);
  - CI workflow (install apps, run tests, gitleaks).
- Tests: `bench --site <scratch> install-app heims_migrate` and uninstall succeed.
- Acceptance criteria: the app installs and uninstalls cleanly; ruff is clean.
- Reviewer: tech lead.
- Risk: low.
- Parallelizable: NO.
- Delivery class: R1.

### TASK-1202 — DocTypes, role and workspace
- Objective: the migration records and who can use them.
- Requirements: FR-1202, FR-1204, FR-1207, FR-1210, §4, §8.1.
- Dependencies: TASK-1201.
- Repository areas: `heims_migrate/heims_migrate/doctype/*`, `setup/install.py`, `workspace/higrade_migration`.
- Implementation work:
  - Migration Source (+ Value Map, Skip Rule), Migration Step (+ Step Entity), Migration Run, Migration Map, Migration Issue;
  - the Migration Map unique index (source, source_table, source_id) and target index;
  - the Migration Manager role;
  - permissions for Migration Manager and System Manager only;
  - the workspace.
- Tests: TC-1214 (part: a user without the role cannot read the DocTypes).
- Acceptance criteria: migrate is clean; the DocTypes appear in the workspace for a Migration Manager and are hidden from others.
- Reviewer: tech lead.
- Risk: low.
- Parallelizable: NO.
- Delivery class: R1.

## EPIC 02 — Masters & Configuration

### TASK-1203 — Source connection and Check Source
- Objective: connect read-only, refuse a writer account, and compare the layout.
- Requirements: FR-1202, ERR-1201, ERR-1202.
- Dependencies: TASK-1202.
- Repository areas: `engine/source.py`, `api.check_source`, `migration_source.js`.
- Implementation work:
  - port `connect`, `writable_tables`, `missing_layout` and `stream` from mig-bk;
  - read the `hgp_base` version;
  - build the expected layout from the registry (each mapper's `source` declaration);
  - set the status and the report on the Source.
- Tests: TC-1201, TC-1202.
- Acceptance criteria: AC-1201, AC-1202.
- Reviewer: tech lead.
- Risk: medium.
- Parallelizable: NO.
- Delivery class: R1.

### TASK-1204 — Settings, value maps, skip rules, export and import
- Objective: per-college settings with shipped defaults.
- Requirements: FR-1203, SPEC §8.3, BR-1208.
- Dependencies: TASK-1202.
- Repository areas: `defaults/hgp13_india.json`, `engine/settings.py`, `api.export_settings` / `import_settings`.
- Implementation work:
  - merge the defaults with the Source overrides;
  - `map(name, value)` with a fallback, and record when the fallback is used;
  - skip-rule matching;
  - JSON export without connection fields.
- Tests: TC-1215 and unit tests for merge, map fallback and skip match.
- Acceptance criteria: AC-1215.
- Reviewer: tech lead.
- Risk: low.
- Parallelizable: YES (with TASK-1203; different files).
- Delivery class: R1.

### TASK-1205 — Check default values against HEIMS options
- Objective: every target value in `hgp13_india.json` exists in HEIMS (Select options, fixture records).
- Requirements: SPEC §8.3.
- Dependencies: TASK-1204.
- Repository areas: `defaults/`, `tests/test_settings.py`.
- Implementation work:
  - a test that reads the HEIMS DocType meta (gender, nature, faculty type, exit reason category, qualification level) and fails on a value that does not exist;
  - correct the defaults where it fails.
- Tests: TC-1216.
- Acceptance criteria: the test passes on a fresh `heims_core` site.
- Reviewer: tech lead.
- Risk: low.
- Parallelizable: YES.
- Delivery class: R1.

## EPIC 03 — Core Records & Workflow (the engine)

### TASK-1206 — Mapper contract, map and issues
- Objective: the per-row machinery.
- Requirements: FR-1207, FR-1208, FR-1210.
- Dependencies: TASK-1203, TASK-1204.
- Repository areas: `engine/mapper.py`, `engine/mapmap.py`, `engine/issues.py`, `engine/context.py`.
- Implementation work:
  - port the Mapper contract (with `mapping_version`), `Skip` and `Fail(waits_for)`, and the helpers;
  - fingerprint = hash of the transformed values plus the mapping version;
  - map upsert on this app's table;
  - issue record, auto-close when loaded, close as Accepted Loss;
  - name matching (SR-1201) and code generation (SR-1202).
- Tests: unit tests for fingerprint stability, SR-1201 and SR-1202.
- Acceptance criteria: the unit tests pass.
- Reviewer: tech lead.
- Risk: medium.
- Parallelizable: NO.
- Delivery class: R1.

### TASK-1207 — Runner: Check and Migrate jobs
- Objective: run a step's mappers in order, with a savepoint per row, a commit every 500 rows, progress, and muted email.
- Requirements: FR-1205, FR-1206, FR-1207, FR-1208, FR-1209, FR-1213, ERR-1204.
- Dependencies: TASK-1206.
- Repository areas: `engine/runner.py`, `engine/registry.py`, `api.check_step` / `migrate_step` / `cancel_run`.
- Implementation work:
  - Check: run `checks` and `transform` with no write. Report "waits for step N" when a dependency target is missing.
  - Migrate: map lookup → unchanged / update / create (or `match`) → record the outcome.
  - "Deleted in HiGrade" report.
  - Migration Run lifecycle; realtime progress; Notification Log at the end.
- Tests:
  - TC-1203 (Check writes nothing);
  - TC-1205 (one map row per source row);
  - TC-1206 (re-run writes nothing);
  - TC-1207 (one changed field is updated);
  - TC-1208 (a failing row is isolated, then closes on a fix);
  - TC-1213 (no email);
  - a forced failure partway through a chunk.
- Acceptance criteria: AC-1203, AC-1205 to AC-1208, AC-1213.
- Reviewer: tech lead.
- Risk: medium.
- Parallelizable: NO.
- Delivery class: R1.

### TASK-1208 — Guards, reconcile, accept, and the Desk forms
- Objective: the operator flow on Desk.
- Requirements: FR-1204, FR-1206, FR-1211, FR-1212, ERR-1203, ERR-1205, §4, §11.
- Dependencies: TASK-1207.
- Repository areas: `engine/guards.py`, `engine/reconcile.py`, `api.take_backup` / `reconcile_step` / `accept_step` / `close_issue`, `migration_step.js`, list view settings.
- Implementation work:
  - backup age check and Take Backup;
  - one run at a time (a row lock on the Source);
  - dependency check;
  - role checks;
  - the difference count and samples;
  - accept and re-open on a re-run;
  - button enable rules with reasons; status colours.
- Tests: TC-1204, TC-1209, TC-1214.
- Acceptance criteria: AC-1204, AC-1209, AC-1214; the Desk matches the prototype.
- Reviewer: tech lead and Product Owner (UI).
- Risk: medium.
- Parallelizable: NO.
- Delivery class: R1.

## EPIC 08 — Migration steps

### TASK-1209 — Step 1: reference lists
- Objective: load geography, community, qualifying board, designation, divisions, disciplines, qualification levels and degrees, and exit reasons.
- Requirements: FR-1220, BD-2.
- Dependencies: TASK-1208.
- Repository areas: `steps/s1_reference.py`, the fixture, `tests/test_step1.py`.
- Implementation work: one mapper per row of SPEC §8.4 (1.10 to 1.110), using the natural-key adoption.
- Tests: TC-1210 (step 1 part); an adoption test (an existing State is reused, not duplicated).
- Acceptance criteria: step 1 reconciles with difference 0 on the fixture.
- Reviewer: tech lead.
- Risk: low.
- Parallelizable: YES (with TASK-1210 to TASK-1212 once TASK-1208 is done; separate files).
- Delivery class: R2.

### TASK-1210 — Step 2: institution and campus
- Objective: fill the Institution, create the Campus, check the Academic Settings.
- Requirements: FR-1221, BR-1212, EC-1201.
- Dependencies: TASK-1208.
- Repository areas: `steps/s2_institution.py`, `tests/test_step2.py`.
- Implementation work: port InstitutionMapper and CampusMapper; add the two-company check and the Academic Settings check.
- Tests: TC-1210 (step 2 part); the two-company fixture variant.
- Acceptance criteria: the Institution fields are filled without overwriting; one Campus `MAIN` exists.
- Reviewer: tech lead.
- Risk: low.
- Parallelizable: YES.
- Delivery class: R2.

### TASK-1211 — Step 3: categories, units, groups
- Objective: the organisation structure.
- Requirements: FR-1222, FR-1223, FR-1224, SR-1202, EC-1202.
- Dependencies: TASK-1208.
- Repository areas: `steps/s3_structure.py`, `tests/test_step3.py`.
- Implementation work: port the category, Unit, BlockUnit and Group mappers; parents first; cycle detection; no deactivation (moved to step 10).
- Tests: TC-1212; a direct `create_unit` contract test (CONCERN-1202).
- Acceptance criteria: AC-1212; difference 0 on the fixture.
- Reviewer: tech lead.
- Risk: medium.
- Parallelizable: YES.
- Delivery class: R2.

### TASK-1212 — Step 4: employees, faculty profiles, heads, principal, members
- Objective: the minimal staff record and the structure links that need it.
- Requirements: FR-1230 to FR-1234, SR-1203, SR-1204, BR-1211, BR-1220, EC-1203, EC-1207.
- Dependencies: TASK-1208 (runs after steps 2 and 3).
- Repository areas: `steps/s4_staff.py`, `tests/test_step4.py`.
- Implementation work:
  - EmployeeMapper: always Active; joining date from the life log; designation chain; employee number = staff code;
  - FacultyProfileMapper (who teaches);
  - port DepartmentHead, Principal and GroupMember;
  - the end-date rules (SR-1203, SR-1204).
- Tests: TC-1211; overlap → Exception; former-staff membership end date.
- Acceptance criteria: AC-1211; difference 0 on the fixture.
- Reviewer: tech lead.
- Risk: medium-high.
- Parallelizable: YES.
- Delivery class: R2.

## EPIC 09 — Deployment / Operations

### TASK-1213 — Test plan and fixture
- Status (2026-12-18): fixture `tests/fixtures/hgp13_mini.sql` generated from the layout of every built step with the five defects, plus fixture-only accounts (`hgp13_mini_roles.sql`); `tests/test_fixture.py` passes 5 tests on `test.localhost` (AC-1201 to AC-1203). Migrate tests on the fixture wait for a disposable site.
- Objective: TC-1201 to TC-1216 written down; the fixture extended to every table of steps 1 to 4, with deliberate defects (missing date of birth, duplicate code, overlap, cycle).
- Requirements: SPEC §20.
- Dependencies: TASK-1203 (can start alongside the engine).
- Repository areas: `docs/test-plan.md`, `tests/fixtures/hgp13_mini.sql`.
- Tests: the fixture loads into a fresh Postgres 13 database.
- Acceptance criteria: every AC is mapped to a TC.
- Reviewer: QA.
- Risk: low.
- Parallelizable: YES.
- Delivery class: R2.

### TASK-1214 — Pilot run on `hgp_dbcy`
- Status (2026-12-15): steps 0 to 4, and step 5 (Calendar, SPEC-012 A1, `steps/s5_calendar.py`), migrated and accepted on `dbcy.localhost`, reconciliation at 0, re-runs write nothing; evidence in `docs/test-evidence.md`. Step 6 (Programme, A2, `steps/s6_programme.py`) migrated with difference 0 and a clean re-run; OQ-1213 to OQ-1215 applied (MRUN-00024/25); the 8 zero-credit rows closed as Accepted Loss (college to fix in HiGrade) and step 6 accepted. Step 7 (Student record, A3, `steps/s7_student.py`) migrated with difference 0 and no exceptions, re-run without writes; accepted 2026-12-16; re-done 2026-12-17 so every enrolment loads Active (A4 FR-1266) and accepted again. Step 8 (Teaching history, A4, `steps/s8_teaching.py`) migrated with difference 0, re-run without writes (MRUN-00040); 9 exceptions await the college or Accepted Loss,; BD-4 confirmed, the 9 exceptions closed as Accepted Loss and step 8 accepted, 2026-12-18. Step 9 (Workload check, A5, `steps/s9_workload.py`) migrated with 0 unexplained differences, re-run unchanged, accepted 2026-12-18. Step 10 (Final statuses, A5, `steps/s10_final.py`) migrated with 0 exceptions and verified against AC-1233 to AC-1235, re-run unchanged; BD-5 confirmed and step 10 accepted, 2026-12-18. Open: the fixture tests of TASK-1213. Open: the operations runbook, and the fixture tests of TASK-1213.
- Objective: prove steps 1 to 4 on the real dump.
- Requirements: AC-1210, NFR-1201, NFR-1202, SC-1201 (steps 1 to 4).
- Dependencies: TASK-1209 to TASK-1213; owner approval of the plan's §10 preparation.
- Repository areas: `docs/test-evidence.md`, `docs/operations.md` (a short runbook).
- Implementation work:
  - create the read-only role, install heims_migrate on `dbcy.localhost`, then record the `heims_core` baseline;
  - Check Source, then Check each step, then export readiness;
  - Take Backup and Migrate steps 1 to 4, then reconcile, timing each run;
  - re-run to show no writes;
  - write up the evidence;
  - add a line to the `heims_core` build-status.
- Tests: the pilot itself; the `heims_core` suite before and after.
- Acceptance criteria: steps 1 to 4 have difference 0; any exceptions are listed for the college; timings are recorded.
- Reviewer: QA and Product Owner.
- Risk: medium.
- Parallelizable: NO.
- Delivery class: R3.

## Order at a glance
```
1201 → 1202 → 1203 ┐
             1204 → 1205
             1203+1204 → 1206 → 1207 → 1208 → {1209, 1210, 1211, 1212} → 1214
             1213 (alongside, from 1203)
```
