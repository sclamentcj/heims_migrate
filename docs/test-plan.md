# Test Plan: HiGrade Data Migration, steps 0 to 4 (INT-012)

## Metadata
- Test plan: TP-012. Spec: SPEC-012. Plan: PLAN-012. Task: TASK-1213.
- QA owner: to be named by the tech lead.
- Status: Draft, awaiting QA review.

## Test Strategy
Three layers, as PLAN-012 §11 sets out:
1. **Unit** (`heims_migrate/tests/test_engine_units.py`): pure engine code, no HiGrade and no HEIMS data. Safe on any site.
2. **Permission** (`heims_migrate/tests/test_permissions.py`): every whitelisted method refuses the wrong role before it touches data. Test users are rolled back. Safe on any site, including one with a live migration.
3. **Integration** (`heims_migrate/tests/test_fixture.py`, Check Source and Check written; Migrate still to write): steps 1 to 4 against the fixture database `hgp13_mini`. Check runs commit only their own run records, which each test removes, so the Check tests run on a scratch site such as `test.localhost`. Migrate commits HEIMS records every 500 rows, so its tests need a **disposable** site.

The pilot on `hgp_dbcy` (TASK-1214) is evidence for the counts and timings, not a substitute for the integration tests: it cannot change source data, so it cannot prove AC-1207 or the re-open path of AC-1208.

### Fixture
`heims_migrate/tests/fixtures/hgp13_mini.sql` holds every table and column the built steps read (`registry.layout()`, 53 tables plus `ir_module_module`), typed as in HiGrade 13, with invented rows in the 32 tables of steps 1 to 4 and these deliberate defects: employee #4 has no date of birth, departments #2 and #6 share a code, unit head #6 overlaps #1, departments #7 and #8 are each other's parent, district #3 has no state. Tables of steps 5 to 10 are empty. `hgp13_mini_roles.sql` creates two fixture-only accounts, `hgmini_ro` (read) and `hgmini_rw` (read and write), with a password passed in, never stored. Load it into the `hg-dev-db` container:

```bash
export HEIMS_MIGRATE_PG_PASSWORD="$(openssl rand -hex 12)"   # keep it for the test run
docker exec -i hg-dev-db psql -U odoo -d postgres -c "create database hgp13_mini"   # once
docker exec -i hg-dev-db psql -U odoo -d hgp13_mini -q -o /dev/null -v ON_ERROR_STOP=1 < heims_migrate/tests/fixtures/hgp13_mini.sql
docker exec -i hg-dev-db psql -U odoo -d hgp13_mini -q -v ON_ERROR_STOP=1 -v pw="$HEIMS_MIGRATE_PG_PASSWORD" < heims_migrate/tests/fixtures/hgp13_mini_roles.sql
HEIMS_MIGRATE_PG_PASSWORD=... bench --site test.localhost run-tests --app heims_migrate --module heims_migrate.tests.test_fixture
```

The tests read `HEIMS_MIGRATE_PG_HOST` (default `localhost`), `_PORT` (`5000`), `_DB` (`hgp13_mini`), `_READER`, `_WRITER` and `_PASSWORD`; without the password they are skipped. When a step starts reading a new table or column, add it to the file by hand, typed as in HiGrade: Check Source on the fixture compares against every built step's layout, so `test_reader_is_ready` fails until it is there.

### Still needed for the Migrate tests
- A disposable site with erpnext, hrms, payments, heims_core and heims_migrate, and the demo seed's Institution. Creating it needs the MariaDB root password, which only the owner can enter (`bench new-site`).

## Test Cases
| TC | Requirement / AC | Layer | Steps | Expected | Status |
|---|---|---|---|---|---|
| TC-1201 | AC-1201, FR-1202 | Integration | Point a Source at the fixture's writer account; Check Source. | Not Ready, "Refused: the account can change … table(s)"; every step's Check and Migrate refused. | Pass (`test_writer_is_refused_and_no_step_runs`) |
| TC-1202 | AC-1202 | Integration | Make step 3 read a column the fixture lacks; Check Source. | The column is listed; step 3 Check and Migrate refused. | Pass (`test_missing_column_is_listed_and_step_3_refused`) |
| TC-1203 | AC-1203, FR-1205 | Integration | Count every target DocType; Check steps 1 to 4; count again. | Counts equal; only Migration Run and Migration Issue rows added. | Pass (`test_check_writes_nothing_in_heims`) |
| TC-1204 | AC-1204, FR-1206 | Integration | Try Migrate with no recent backup, with a run active, with the dependency not Accepted. | Each refused with its reason. | To write (busy case seen on the pilot) |
| TC-1205 | AC-1205, FR-1207 | Integration | Migrate steps 1 to 4. | One Map row per in-scope row; difference 0. | To write (pilot: pass) |
| TC-1206 | AC-1206, FR-1208 | Integration | Migrate twice. | Second run: all unchanged; no `modified` change in HEIMS. | To write (pilot: pass) |
| TC-1207 | AC-1207, FR-1208 | Integration | Change one employee's mobile in the fixture; Migrate step 4. | 1 updated; only that field changes. | To write (pilot: pass on step 5 through a mapping change) |
| TC-1208 | AC-1208, FR-1209 | Integration | Migrate with the missing date of birth; then fix it in the fixture; Migrate again. | Exception with the HEIMS message; rest loads; after the fix, loaded and the issue closed as Loaded. | To write |
| TC-1209 | AC-1209, FR-1212 | Integration | Try Accept with an open exception; close it as Accepted Loss; Accept. | Refused, then accepted; the next step's Migrate allowed. | To write (pilot: pass) |
| TC-1210 | AC-1210 | Pilot | Steps 1 to 4 on `hgp_dbcy`. | Difference 0; 48 departments, 72 units, 324 staff accounted for. | Pass (pilot) |
| TC-1211 | AC-1211, FR-1230 | Integration + pilot | Migrate step 4. | Active employees; joining date from the life log; no-DOB rows are exceptions. | Pass (pilot) |
| TC-1212 | AC-1212, FR-1223 | Integration + pilot | Migrate step 3 with the cycle in the fixture. | Units with their Department, parents first; the cycle rows fail with a clear reason. | Pass (pilot, without the cycle) |
| TC-1213 | AC-1213 | Integration + pilot | Count Email Queue before and after Migrate. | Unchanged. | Pass (pilot) |
| TC-1214 | AC-1214, §4 | Permission | `test_permissions.py`. | Every method refused without the role; Migrate and Take Backup refused without System Manager. | Pass |
| TC-1215 | AC-1215, FR-1203 | Unit + API | Export settings; import into another Source. | No connection field in the export; the same overrides after import. | Partly (save round trip on the pilot) |
| TC-1217 | AC-1216 to AC-1218, FR-1240 to FR-1243 | Pilot + unit | Check and Migrate step 5; re-run; unit tests for year codes and widening. | 16 years, 16 terms, the 2022-23 year widened, statuses Open/Planned, re-run unchanged. | Pass |
| TC-1218 | AC-1219 to AC-1222, FR-1249 to FR-1257 | Pilot + unit | Check and Migrate step 6; re-run; compare Curriculum Course credits with Course Credit rows; unit tests for version codes, course merging and years. | Difference 0 in every entity; every curriculum credit above 0 and equal to its Course Credit; shared codes with different names suffixed and listed; versions Draft, courses Active; re-run unchanged. | Pass |
| TC-1219 | AC-1223 to AC-1227, FR-1258 to FR-1265 | Pilot + unit | Check and Migrate step 7; re-run; count enrolments per student, versions Active, sections per batch, enrolment statuses against the history; unit tests for version pick, batch codes and enrolment status. | Difference 0; one enrolment per migrated student; used versions Active with failed checks as Defaults; CA batches have A and B; statuses per FR-1265; re-run unchanged. | Pass |
| TC-1220 | AC-1228 to AC-1231, FR-1266 to FR-1274 | Pilot + unit | Check and Migrate step 8; re-run; compare each student's registrations with their term enrolments and sections; count Primary assignments per staffed group; list unstaffed groups; count Fee Demands before and after; unit tests for semester level, majority and shared hours. | Difference 0; every registration has a term enrolment in its term and the student's section; one Primary per staffed group; no fee raised; re-run unchanged. | Pass |
| TC-1221 | AC-1232, FR-1275, FR-1276 | Pilot + unit | Check and Migrate step 9; compare each summary's planned teaching load with `compute_load` and with the hours step 8 loaded; read the listed causes; unit tests for `explain`. | Every difference explained; summaries Draft; re-run unchanged. | Pass |
| TC-1222 | AC-1233 to AC-1235, FR-1277 to FR-1281 | Pilot + unit | Check and Migrate step 10; count statuses of terms, years, activations, term enrolments (with dates), term courses, registrations, enrolments (with exit reasons and dates), batches, courses, departments, versions, employees and faculty profiles; re-run steps 9 and 10; unit tests for the status paths and exit reasons. | Counts as AC-1233 to AC-1235; no date today or in the future unless HiGrade gives it; re-runs unchanged. | Pass |
| TC-1216 | FR-1214 | UI | Open the Migration Desk; each tab, desktop and phone width. | Every tab renders; disabled buttons show the server's reason. | Pass (screenshots, pilot) |

Unit tests already in place: settings and value maps, skip rules, code generation, parent-first ordering and cycles, fingerprints, the step registry, the Check/Migrate default merge.

## Requirements-to-Test Traceability
Every AC-1201 to AC-1215 maps to one TC above (TC-1201 to TC-1215); FR-1214 maps to TC-1216; AC-1216 to AC-1218 (step 5) map to TC-1217; AC-1219 to AC-1222 (step 6) map to TC-1218; AC-1223 to AC-1227 (step 7) map to TC-1219. AC-1228 to AC-1231 (step 8) map to TC-1220. AC-1232 (step 9) maps to TC-1221; AC-1233 to AC-1235 (step 10) map to TC-1222.

## Segregation of Duties
Acceptance is by a Migration Manager; Migrate needs System Manager as well (BD-1). The spec does not require a second person to accept a step, so no four-eyes test is planned.
