# Test Evidence: HiGrade Data Migration, steps 0 to 7 (INT-012)

## Metadata
- Spec: SPEC-012 (`docs/spec.md`); plan PLAN-012; tasks TASK-1201 to TASK-1214.
- Build: working tree of `heims_migrate`, not yet committed.
- Environment: site `dbcy.localhost` (Frappe 16, ERPNext 16.61.0, HRMS 16.53.2, heims_core); source `hgp_dbcy` (HiGrade base 13.0.3.29) in container `hg-dev-db`, read through the read-only account `heims_migrate_ro`.
- Date: 2026-12-15. Executed by: Claude Code, driving the same whitelisted methods as the Desk buttons (runs went through the background worker on the long queue).
- Backups taken before Migrate: `20261215_143217`, `20261215_145144`, `20261215_155220`, `20261215_162643`, `20261215_164636`, `20261215_170243` (`sites/dbcy.localhost/private/backups/`).

## Execution Summary
- Acceptance criteria: 27 (AC-1201 to AC-1227). Passed: 22. Partly passed: 3 (AC-1203, AC-1204, AC-1209). Not run: 2 (AC-1201, AC-1202), which need the fixture database and a disposable site (`docs/test-plan.md`).
- Automated tests: 20 run, 20 passed (16 unit, 4 permission).
- Step 7 (Student record, A3) is migrated, not yet accepted. The first run (MRUN-00029) died when the machine restarted after about 3,700 enrolments; it was cancelled and MRUN-00030 loaded the rest, skipping what was committed. Step 6 was re-run first for OQ-1225 (MRUN-00026: the 7 zero-credit curriculum rows load with cooked credits) and accepted again.
- Step 6 (Programme) is accepted (2026-12-15). After OQ-1213 to OQ-1215 were decided, MRUN-00024 loaded the 5 research versions (minimum credits 1 from the setting; Ph.D. Management Studies V1 start year 2021 from the HiGrade row's creation), their 25 levels and 1 offering; the 96 committee and club "courses" were closed as Accepted Loss. The 8 rows with zero credits in HiGrade (7 curriculum rows, 1 credit row) were then closed as Accepted Loss on the Product Owner's decision ("college to enter the credits in HiGrade, then migrate step 6 again") and the step accepted. Step 1 was re-run after its degree-level correction (MRUN-00021: MPHIL and PHD now Doctoral & Research; its 11 closed exceptions stayed closed) and accepted again.
- Steps 0 to 5 are accepted (step 5 on 2026-12-15 with no exceptions). Step 4's 24 exceptions were closed as Accepted Loss on the Product Owner's decision (2026-12-15), each with a reason that tells the college what to fix: 8 employees (5 missing date of birth, 3 date of birth after joining), 4 rows that depend on them, 4 unit-head rows without a department, 8 Faculty Profiles in departments HiGrade does not mark academic (School of Business to be marked academic by the college).

## Results
| TC / AC | Result | Evidence |
|---|---|---|
| AC-1201 writer account refused | Not run | The writer account's password was not used (credentials are not read). The read-only check itself passed: Check Source reported "The account can only read" for `heims_migrate_ro`. |
| AC-1202 missing column | Not run | Needs a test dump without a column. Check Source on `hgp_dbcy` reported all 32 tables used by steps 1 to 4 present with every column. |
| AC-1203 Check writes nothing in HEIMS | Partly | Check of steps 1 to 4 ran before any Migrate (MRUN-00001 to 00005), and the Migrate runs that followed reported every row as "created", none as "unchanged" or adopted from a Check. Employee and Unit counts were 0 after the Checks. A before/after count of every target DocType was not taken. |
| AC-1204 Migrate refused (busy, backup, dependency) | Partly | During MRUN-00013, `migrate_problem(DBCY-S03)` returned "Run MRUN-00013 is still in progress". Before Check Source, step 1 reported "Run Check Source first: the source is not Ready". The backup rule ("no site backup from the last hour") was not triggered: a fresh backup was taken before each Migrate. Dependency refusal was not observed directly. |
| AC-1205 one Map row per source row, difference 0 | Pass | Steps 1 to 4: difference 0 in every entity. Step 3 Map: 48 `hr_department`, 72 `org_unit`, 13 `org_category`, all Migrated. Step 4 Map: 324 `hr_employee` (316 Migrated, 8 Exception), 215 faculty (205/10), 14 unit heads (10/4), 1 principal, 237 memberships (235/2). |
| AC-1206 re-run writes nothing | Pass | Re-runs: step 1 MRUN-00007 (1,147 unchanged, 23 s), step 3 MRUN-00010 (133 unchanged, 3 s), step 4 MRUN-00014 (767 unchanged, 28 s). During MRUN-00014, 0 records of Employee, Faculty Profile, Unit, Department, Group, Group Member, District, City, Designation, Company, Campus and the appointment DocTypes had `modified` inside the run window. |
| AC-1207 one changed value updates one field | Pass | Step 5: a mapping change made one term's name differ ("jan-feb 2021" to "Jan-Feb 2021"). MRUN-00018: 1 updated, 31 unchanged; only `DBC-2020-21-JAN-FEB` was modified, and its Version shows the single change of `term_name`. (The trigger was a mapping change, not a HiGrade edit: the source is read-only.) |
| AC-1208 HEIMS refusal becomes an Exception, the rest loads | Pass | Step 4: 24 exceptions, 767 records loaded in the same run, for example "Date of birth 2014-01-01 is on or after the joining date 2013-05-24". |
| AC-1209 Accept refused with open exceptions | Partly | Step 1 could not be accepted until its 11 exceptions were closed as Accepted Loss (reason "District has no state in HiGrade; college to correct"); it was accepted after that, and step 2 could then migrate. Re-opening on reload was not exercised. |
| AC-1210 steps 1 to 4 reconcile at 0 | Pass | Differences 0 in all four steps. 48 departments, 72 organisation units and 324 staff each accounted for as migrated or exception (see AC-1205). |
| AC-1211 employees Active, joining from life log, no-DOB are exceptions | Pass | All 316 migrated employees are Active. 5 "Date of birth is missing" exceptions. 5 employees without staff history use the default joining date 2011-06-01 and are reported as Defaults. |
| AC-1212 units through `create_unit`, parents first | Pass | 48 of 48 Units have their Department; 0 Units created before their parent. |
| AC-1213 no email | Pass | Email Queue count 0 after all runs (0 since 15:00). |
| AC-1214 role checks | Pass | `test_permissions.py` (TC-1214): a user without Migration Manager is refused by all 19 whitelisted methods and cannot read the five migration DocTypes; a Migration Manager without System Manager is refused Migrate and Take Backup and can read the Desk. |
| AC-1216 step 5 loads 16 years and 16 terms | Pass | MRUN-00016: 32 created, difference 0. Years DBC-2011-12 to DBC-2026-27; terms only from 2019-20, none for 2011-12 to 2018-19. |
| AC-1217 terms inside their year | Pass | DBC-2022-23 widened to end 2023-06-18 (Default "Widened to cover its terms"); the 2020-21 Jan-Feb session loaded as type Other with overlap Defaults on it and the Even term. |
| AC-1218 statuses and re-run | Pass | All 16 years Open, all 16 terms Planned; MRUN-00017: 32 unchanged. |
| AC-1219 step 6 accounts for every row | Pass | MRUN-00022, difference 0 in all nine entities: 13 programmes, 58 versions (53 migrated, 5 exceptions: OQ-1213, OQ-1214), 2,158 courses (2,062 migrated into 1,978 HEIMS courses, 96 exceptions: OQ-1215), 1,089 curriculum rows (1,077 migrated, 5 skipped as repeats, 7 exceptions without credits), 2,061 credit pairs (2,018 rows, 42 skipped with zero credits and no curriculum, 1 exception), 323 levels (298, 25 waiting for the failed versions), 21 offerings (20, 1 waiting), 59 categories (58 HEIMS records; the two "PVC" rows are one), 1 credit scheme. |
| AC-1220 curriculum credits from Course Credit | Pass | 0 of 1,077 Curriculum Courses have credits of 0 or less, and 0 differ from the course's Course Credit row for that version. A pair with zero credits that a curriculum uses fails in the mapper with the reason, not in HEIMS (found in MRUN-00022, fixed before MRUN-00023). |
| AC-1221 courses merged by code and name | Pass | 2,062 migrated course rows map to 1,978 Courses; 14 rows whose code is shared with a different name got `-2`, `-3`, `-4`, each listed as a Default ("Course code BPCS67-2: code BPCS67 is used for another course with a different name"). Unit test `test_courses_merge_by_code_and_name_and_split_by_name`. |
| AC-1222 versions Draft, re-run writes nothing | Pass | All 53 versions Draft, all 1,978 courses Active. MRUN-00023: 5,601 unchanged, 0 created or updated; 0 Programme, Version, Level, Course, Course Credit, Curriculum Course, Offering, Category or Credit Scheme records had `modified` inside the run window. |
| AC-1223 step 7 accounts for every student | Pass | MRUN-00030, difference 0 in all six entities, no exceptions: 5,716 students (5,432 migrated, 284 skipped: no programme, batch, roll number or history), 5,432 Programme Enrolments; HEIMS holds 5,432 Students and 5,432 enrolments, and 0 students have other than one enrolment. |
| AC-1224 versions students use are Active | Pass | 44 versions Active, 14 that no student uses Draft; 0 enrolments on a version that is not Active. Versions failing HEIMS approval carry the failed checks as Defaults "Active without passing HEIMS approval: …" (35 versions; recorded from MRUN-00031 on, after MRUN-00030 skipped the note for versions already Active). |
| AC-1225 batch codes and sections | Pass | 144 batches; 8 programme-and-year intakes with two versions get the version suffix (for example `CA-2017-V1-2012`, `CO-2018-V1`), listed as Defaults. 13 CA batches have Sections A and B, 131 batches Section A only (older CA classes had no division letter). Unit test `test_batch_code_suffix_only_for_the_smaller_version`. |
| AC-1226 enrolment statuses | Pass | Active 1,051, Completed 3,598, Discontinued 782 (503 discontinued, 104 absent, 100 stale "inprogress", 75 completed before the final year), Dismissed 1; 0 exit statuses without exit reason or exit date, 0 Completed without exit date. Unit test `test_enrolment_status_from_the_last_year`. |
| AC-1227 roll numbers, guardians, re-run | Pass | 23 students got `MIG-<id>`; one roll clash became `B23557-2`; guardians Father 4,854, Mother 4,503, Guardian 41, no brothers or sisters. Re-run MRUN-00031: 11,232 unchanged, 0 created or updated, and 0 Student, Programme Enrolment, Academic Batch, Section, Programme Version, Programme Offering or Student Curriculum records modified inside the run window. |
| AC-1215 settings export | Pass (server) | `save_configuration` round trip (rolled back) stored only the one changed value map row and the skip rule; values equal to the shipped defaults were dropped. `export()` returns settings, value maps and skip rules only. |

## Automated Suite Output
`bench --site dbcy.localhost run-tests --app heims_migrate`: 13 unit tests OK, 4 integration (permission) tests OK; no test user left on the site afterwards. The tests cover settings and value maps, skip rules, code generation, parent-first ordering, fingerprints, the step registry, the Check/Migrate default merge, year codes and widening, and step 6's version codes, course merging and year parsing.

## Migration Verification
| Step | Run | In scope | Created | Unchanged on re-run | Exceptions | Defaults | Difference | Time |
|---|---|---|---|---|---|---|---|---|
| 1 Reference lists | MRUN-00006 / 00007 | 1,158 | 1,147 | 1,147 | 11 (Accepted Loss) | 124 | 0 | 53 s / 23 s |
| 2 Institution | MRUN-00008 | 3 | 2 | — | 0 (1 Skipped: no Academic Settings) | 0 | 0 | 6 s |
| 3 Structure | MRUN-00009 / 00010 | 133 | 133 | 133 | 0 | 21 | 0 | 31 s / 3 s |
| 4 Staff | MRUN-00013 / 00014 | 791 | 767 | 767 | 24 (Accepted Loss) | 173 | 0 | 908 s / 28 s |
| 5 Calendar | MRUN-00016 / 00017 | 32 | 32 | 32 | 0 | 3 | 0 | 2 s / 2 s |
| 6 Programme | MRUN-00022 / 00024 / 00025 / 00026 | 5,789 | 5,646 | 5,629 + 14 created, 3 updated in MRUN-00026 (OQ-1225) | 96 Accepted Loss (committees and clubs; the 8 zero-credit rows load with cooked credits since MRUN-00026) (47 Skipped) | 1,386+ | 0 | 192 s / 116 s / 116 s / 215 s |
| 7 Student record | MRUN-00029 (cancelled at restart) / 00030 / 00031 | 11,800 | 11,232 | 11,232 | 0 (568 Skipped: 284 students and their enrolments) | 2,315 + 35 activation | 0 | about 4 h in two runs / 435 s |

Performance against NFR-1201 as amended by OQ-1201: steps 1 to 3 took about 1.5 minutes. Step 4 took about 1.15 seconds per source row (908 s for 791 rows, of which 324 are employees); profiling showed about 4 seconds per Employee insert, from ERPNext's cache clear on every Employee save.

## Security Verification
- The source was read through `heims_migrate_ro` (SELECT only, sessions read-only by default). Its password was generated and stored in the Source without being printed.
- No `ignore_permissions` or `ignore_mandatory` flag on HEIMS writes (FR-1209); records were created through `insert` and `create_unit`.

## Defects Raised (all fixed in this build)
1. An empty link in HiGrade was reported as "waits for … #None"; it now reads "… is not set in HiGrade".
2. Migrate did not record the defaults that only a mapper's `checks()` reports ("Inactive in HiGrade"), and Check counted some defaults twice. Both now go through `_merge_checks`, with a unit test.
3. The source code was not upper-cased before naming, so steps were named `dbcy-S00`.
4. Migration Desk: an issue sort used SQL `field()`, which Frappe 16 rejects; waiting rows were labelled "College fix"; an empty number setting showed as 0.
5. Long entities showed no progress between commits; the run now sends live progress every 25 rows.

## Untested / Deferred Items
- AC-1201 and AC-1202 need the fixture database and a disposable site (TASK-1213, `docs/test-plan.md`). Residual risk: the writer-account refusal and the missing-column refusal are reviewed in code only.
- Live progress through socket.io was not seen in the automated browser (its socket connection failed); the page fell back to polling.

## Coverage Statement
Steps 1 to 4 ran end to end on the pilot through the real background job, with reconciliation at 0 and re-runs proven write-free. The fixture-based integration tests of TASK-1213 are still to be written.

## Sign-off
Draft, awaiting QA review.

### Step 7 run time
About 4 hours for 5,432 enrolments on DBCY. Almost all of it is HEIMS's own `after_insert` on Programme Enrolment, which inserts one Student Curriculum row per curriculum course (94,000+ rows here) one document at a time, about 6 seconds per student of a recent intake. Plan step 7 as an overnight run per college. A faster path belongs in `heims_core` (bulk creation of Student Curriculum), as a separate intent; the migration does not work around HEIMS rules.
