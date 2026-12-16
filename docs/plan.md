# Plan: HiGrade Data Migration, Step 0 and Steps 1 to 4

## Metadata
- Plan ID: PLAN-012
- Spec ID: SPEC-012 (v0.1)
- Intent ID: INT-012
- Status: Approved (2026-12-15)
- Engineering owner: implementation lead (data migration)

## 1. Objective
Build `heims_migrate` so that an operator can register the `hgp_dbcy` dump, check it, and migrate steps 1 to 4 (reference lists, institution, structure, staff) one step at a time from Desk. Every row must be accounted for, a re-run must write nothing new, and each step must be accepted before the next. The result is the vertical slice that later steps (5 to 10) plug into.

## 2. Specification Traceability
- Step 0 (the app): FR-1201 to FR-1213, §4, §8.1, §9 → stages 1 to 4 of §8.
- Steps 1 to 4: FR-1220 to FR-1234 → stages 5 to 8.
- AC-1201 to AC-1215 are proved by the tests named in `tasks.md`.

## 3. Existing Components to Reuse
| Component | Where | Use |
|---|---|---|
| App scaffold (`bench new-app` output) | `apps/mig-bk` commit 00e4911 "feat: Initialize App" | Copy as the first commit of `heims_migrate`: hooks, pyproject, pre-commit, CI shell, license |
| Mapper contract | `mig-bk/heims_migrate/mappers/base.py` | Port as-is, plus `mapping_version` |
| Source connection, read-only and layout checks | `mig-bk/heims_migrate/engine/source.py` (`connect`, `writable_tables`, `missing_layout`, `stream`) | Port; drop the snapshot-id proof |
| Map upsert and identity rule | `mig-bk/heims_migrate/engine/mapmap.py` | Port the idea, with the unique index on (source, source_table, source_id). The upsert stays raw SQL **only on this app's own table**. |
| Exception record and auto-close | `mig-bk/heims_migrate/engine/exceptions.py` | Port into Migration Issue |
| Default value maps | `mig-bk/heims_migrate/engine/config.py` `DEFAULT_MAPS` | Move into `defaults/hgp13_india.json` |
| Step 1 to 4 mappers | `mig-bk/heims_migrate/mappers/phase1.py` | Port and adapt: remove `as_active`, load all employees Active, take the joining date from `employee_life_log`, move heads and memberships to step 4, add Faculty Profile and reference lists |
| Fixture database | `mig-bk/heims_migrate/tests/fixtures/hgp13_mini.sql` | Port and extend with step 1 and step 4 tables |
| HEIMS structure helpers | `heims_core/heims_structure/units.py` (`create_unit`, `suggest_code`) | Call from step 3 |
| Frappe backup | `frappe.utils.backups` (via `bench backup` equivalent) | "Take Backup" |

**Not reused** (dropped by INT-012 §8): `engine/snapshot.py`, `engine/safety.py` (trial receipts, frozen plans, named locks), `reconcile.py` sign-off, the `higrade_migration` Desk page, the migration user and its `on_login` hook, `patches/split_campus_identity.py`.

## 4. Components to Create (in `apps/heims_migrate`)
```
heims_migrate/
  hooks.py                        required_apps, after_install
  setup/install.py                role "Migration Manager"
  defaults/hgp13_india.json       default settings and value maps (SPEC §8.3)
  engine/
    source.py                     connect, read-only check, layout check, stream
    settings.py                   defaults + Source overrides → Settings object; export/import
    registry.py                   steps 0–4: number, title, depends_on, ordered mapper classes
    context.py                    per-run context: source reader, settings, map lookups, defaults
    mapper.py                     Mapper, Skip, Fail, helpers (text, require, codes, name match)
    mapmap.py                     Migration Map read and upsert, fingerprint
    issues.py                     record, auto-close, close as Accepted Loss
    runner.py                     check and migrate jobs, savepoints, chunk commits, progress
    reconcile.py                  counts, difference, samples
    guards.py                     backup age, one run at a time, dependencies, roles
  steps/
    s1_reference.py  s2_institution.py  s3_structure.py  s4_staff.py
  api.py                          whitelisted methods (SPEC §10)
  heims_migrate/doctype/
    migration_source/ (+ migration_value_map, migration_skip_rule)
    migration_step/   (+ migration_step_entity)
    migration_run/  migration_map/  migration_issue/
  heims_migrate/workspace/higrade_migration/
  tests/
    fixtures/hgp13_mini.sql
    test_engine.py  test_guards.py  test_step1.py ... test_step4.py
docs/  spec.md plan.md tasks.md prototypes/migration-desk.html (and later test-plan, test-evidence)
```

## 5. Components to Modify
None in `heims_core`, ERPNext or HRMS (SPEC §8.2). `heims_core` AGENTS.md "Layout" gains one line pointing to the `heims_migrate` repository (done with the first build commit).

## 6. Frappe Changes
- **DocTypes:** the 8 from SPEC §8.1 (5 main and 3 child tables). None is submittable. Permissions are for Migration Manager and System Manager only.
- **Role:** Migration Manager (created in `after_install`, idempotent).
- **Whitelisted methods:** SPEC §10, each starting with a role check.
- **Background jobs:** the long queue, `job_id` per run; Notification Log entry at the end.
- **Client scripts:**
  - `migration_source.js`: Check Source, settings export and import;
  - `migration_step.js`: buttons with enable rules, realtime progress, links to filtered lists.
- **Workspace:** "HiGrade Migration".
- **Tests:** IntegrationTestCase against the fixture Postgres database, configured by the `HEIMS_MIGRATE_PG_*` environment variables. Tests that need it are skipped without the fixture.

## 6a. Vue 3 Front-end Changes
None. Desk only.

## 7. Database Changes
New tables for the DocTypes. The unique index on Migration Map (source, source_table, source_id) is added through the DocType JSON (`unique` is not available across three fields, so it goes in `on_doctype_update` with `frappe.db.add_unique`). An index on (target_doctype, target_name) uses `frappe.db.add_index`.

## 8. Implementation Sequence
1. **Scaffold.**
   - Objective: an installable empty app.
   - Files: copy of mig-bk 00e4911, renamed metadata, `required_apps`.
   - Requirements: FR-1201.
   - Tests: install on a scratch site.
   - Dependencies: none.
   - Risk: low.
2. **DocTypes and role.**
   - Objective: the 8 DocTypes, the role and the workspace.
   - Requirements: FR-1202, FR-1204, FR-1210, §4, §8.1.
   - Tests: TC-1214 (permissions).
   - Dependencies: 1.
   - Risk: low.
3. **Engine core.**
   - Objective: source.py, settings.py, mapper.py, mapmap.py, issues.py, context.py.
   - Requirements: FR-1202, FR-1203, FR-1207, FR-1208, FR-1210.
   - Tests: TC-1201, TC-1202, TC-1215 and unit tests for fingerprint and name matching.
   - Dependencies: 2.
   - Risk: medium.
4. **Runner, guards, reconcile, API, forms.**
   - Objective: Check, Migrate, Take Backup, Cancel, Reconcile and Accept working from Desk on an empty registry.
   - Requirements: FR-1204 to FR-1213.
   - Tests: TC-1203, TC-1204, TC-1209, TC-1213.
   - Dependencies: 3.
   - Risk: medium (job and lock handling).
5. **Step 1, reference lists.**
   - Requirements: FR-1220.
   - Tests: TC-1210 (part).
   - Dependencies: 4.
   - Risk: low.
6. **Step 2, institution and campus.**
   - Requirements: FR-1221.
   - Tests: TC-1210 (part).
   - Dependencies: 5.
   - Risk: low.
7. **Step 3, structure.**
   - Requirements: FR-1222 to FR-1224.
   - Tests: TC-1212.
   - Dependencies: 6.
   - Risk: medium (create_unit, codes, parent order).
8. **Step 4, staff.**
   - Requirements: FR-1230 to FR-1234.
   - Tests: TC-1211, TC-1205 to TC-1208 on real mappers.
   - Dependencies: 7.
   - Risk: medium-high (HRMS validation, academic department rule).
9. **Pilot run.**
   - Objective: pilot site `dbcy.localhost`, read-only account on `hgp_dbcy`, Check and Migrate steps 1 to 4, readiness export, reconcile, test evidence.
   - Requirements: AC-1210, NFR-1201, NFR-1202.
   - Dependencies: 8.
   - Risk: medium (data surprises).

## 9. Parallelisation Opportunities
After stage 4, the step modules can be written in parallel, because each has its own file and tests. They still run in order. Stages 1 to 4 are sequential, because they share the engine and the DocTypes.

## 10. Migration Steps
Preparing the pilot needs the owner's approval before each action:
- Create the read-only PostgreSQL role `heims_reader` on the `hg-dev-db` container. It needs SELECT on `public` and no other rights. This writes to the container's role catalogue only, not to HiGrade data.
- Use the existing site `dbcy.localhost` (Product Owner, 2026-12-15): it already has erpnext, hrms, payments, heims_core, the Institution "DON BOSCO COLLEGE" and the Faculty Workload entitlement. Install heims_migrate on it; back it up before every Migrate.
- `hgdbcy.localhost` (which holds the old app's runs) is left alone.

## 11. Test Strategy
- **Unit:** transforms, code generation, name matching, fingerprint, settings merge, export and import (no database).
- **Integration:**
  - the fixture database `hgp13_mini` in the same Postgres container, with a read-only and a writer account;
  - one test site that is disposable, because Migrate commits in chunks.
- **Pilot:** Check and Migrate of steps 1 to 4 on `hgp_dbcy`, with counts and samples written into test evidence.
- **Baseline:** run the `heims_core` suite on the scratch site before installing `heims_migrate`, and again after the pilot, to show no regression on the site.

## 12. Security Verification
- TC-1201: the writer account is refused.
- TC-1214: role checks on every method.
- The settings export holds no password.
- Grep the repository for secrets before the first commit; gitleaks runs in CI.

## 13. Integration Verification
- `create_unit` is called directly by a test (CONCERN-1202).
- Employee and Faculty Profile are created through the normal save.
- After step 4, the HEIMS Desk shows units with departments, groups with members, and faculty profiles.

## 14. UI Verification
Desk at desktop and mobile widths:
- the Source form;
- the Step list and form, with the button enable rules and the progress;
- the Issue list filtered from the step.

Compare against `docs/prototypes/migration-desk.html`.

## 15. Performance Verification
Time steps 1 to 4 on the pilot (NFR-1201), and a re-run with no changes (NFR-1202). Record both in test evidence.

## 16. Regression Areas
What could this change break?
- Only data on the scratch site. No `heims_core` code changes.
- HEIMS hooks fire on migrated records. Employee on_update syncs permissions, and the head appointments grant roles and User Permissions to linked users. No users exist yet, so nothing is granted in this version.

## 17. Highest-Risk Changes
- **High:** step 4 employees and faculty profiles. HRMS and HEIMS validations meet incomplete HiGrade staff data.
- **Medium:** the runner's chunk commits combined with per-row savepoints. A bug here could leave half-written rows. This is covered by TC-1208 and the forced-failure test.
- **Medium:** natural-key adoption in step 1 could link to a wrong existing record.
- **Low:** DocTypes, role and workspace.

## 18. Alternatives Considered
- **Restore the `mig-bk` app.** Rejected by INT-012. It is too heavy to operate.
- **Spreadsheet Data Import per entity.** Rejected (INT-012 §8). It cannot re-run safely or rebuild history.
- **Odoo 13→18 style raw SQL inserts with an `external_id` column.** Rejected. It bypasses HEIMS rules, and would need `fix_*` scripts afterwards like the Odoo 18 migration did.
- **A custom Desk page.** Rejected (INT-012 Q4) in favour of standard forms.

## 19. Rollback Strategy
- **In development:** drop the scratch site.
- **On a college site:** restore the backup taken before Migrate (FR-1206) to an isolated site first, check it, then restore the college site. Migrated HEIMS documents are not mass-deleted.

## 20. Evidence Required for Completion
- The test run output, with AC-1201 to AC-1215 green.
- Pilot reconciliation for steps 1 to 4: counts, difference 0, issues exported.
- Timings for NFR-1201 and NFR-1202.
- Screenshots of the Step form and the Issue list.
- The `heims_core` baseline before and after.

All of it is recorded in `docs/test-evidence.md`.

## 21. Definition of Done
SPEC-012 §28, plus:
- BD-1 and BD-2 confirmed by the Product Owner (2026-12-15);
- `heims_core/docs/heitek_academics/build-status.md` updated with one line for the migration app;
- this plan's status updated.
