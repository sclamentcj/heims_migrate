# Specification: HiGrade Data Migration, Step 0 (the app) and Steps 1 to 4 (references, institution, structure, staff)

## 1. Metadata
- Spec ID: SPEC-012
- Intent ID: INT-012 (approved by the Product Owner on 2026-12-15; `heims_core/docs/intents/INT-012-higrade-data-migration.md`)
- Status: Approved (Product Owner, 2026-12-15), amended during build. Amendment A1 (step 5, §3.6): Approved (Product Owner, 2026-12-15). Amendment A2 (step 6, §3.7): Approved (Product Owner, 2026-12-15). Amendment A5 (steps 9 and 10, §3.10): Approved (Product Owner, 2026-12-18)
- Version: 0.1 (2026-12-15)
- Module: `heims_migrate` (separate Frappe app); target data in `heims_core` and ERPNext/HRMS
- Target release: steps 0 to 4 proved on the pilot `hgp_dbcy`
- Owner: implementation lead (data migration)

Steps 5 to 10 (calendar, programme, student record, teaching history, workload check, final statuses) are added to this spec as later versions. Each version adds its own requirements and keeps the numbering. Their business rules are already fixed in INT-012 (BR-1211 to BR-1228).

## 2. Intent Traceability
| Intent | Specification | Status |
|---|---|---|
| Outcome 1, BR-1201, BR-1202, BR-1208, SC-1204 | FR-1201, FR-1203, §8.3 per-college settings | Specified |
| Outcome 2, BR-1226 | FR-1204 to FR-1212 (Desk steps, Check, Migrate, issues, reconciliation) | Specified |
| Outcome 3, BR-1206, BR-1228, SC-1202, SC-1203 | FR-1207, FR-1208, FR-1210 | Specified |
| Outcome 5, BR-1207, BR-1227 | FR-1211, FR-1212 | Specified |
| BR-1204 | FR-1202 | Specified |
| BR-1205, BR-1211 | FR-1209, §9 | Specified |
| BR-1209, BR-1220 | FR-1230 to FR-1235 | Specified (staff part) |
| BR-1212 | FR-1221 | Specified |
| BR-1213 to BR-1219, BR-1221 to BR-1225 | later versions (steps 5 to 8, 10) | Pending |
| Outcome 4, SC-1205, SC-1206 | NFR-1201; steps 5 to 10 | Partly specified |

## 3. Functional Requirements

### 3.1 Step 0: the app

**FR-1201 Installation.** `heims_migrate` SHALL install on a college's HEIMS site next to `heims_core`, ERPNext and HRMS (`required_apps`). It SHALL be removable after cut-over. Migrated HEIMS records SHALL stay valid without it; only its own records (§8.1) are lost.

**FR-1202 Migration Source.** A Migration Manager SHALL register one Migration Source per college. It holds:
- the college code (unique, used as the record name), a label and the HiGrade database version found;
- the connection to the restored dump: host, port, database name, user, and the password (a Password field, stored encrypted);
- the college's settings (§8.3).

"Check Source" SHALL connect and:
- confirm the account cannot write to any source table;
- read the installed version of `hgp_base` from `ir_module_module`;
- compare every table and column that steps 1 to 4 read against the layout shipped with the app.

Results:
- **Ready:** the connection works, the account is read-only and no column is missing. Extra columns are listed but do not stop it.
- **Not Ready:** otherwise, with the reason.

No step SHALL run from a Source that is not Ready.

**FR-1203 Per-college settings.** The app SHALL ship default settings for HiGrade 13 India colleges (§8.3) as a JSON file. A Source stores only its overrides:
- simple settings (campus code and name, hours per credit, default designation, default joining date);
- value maps (map name, HiGrade value, HEIMS value);
- skip rules (step, table, field, value, reason).

The overrides SHALL be exportable and importable as JSON, so a tested set can start the next college.

**FR-1204 Steps on Desk.** For each Source the app SHALL keep one Migration Step record per step (0 to 4 in this version, and later 5 to 10). Each record is created automatically from the step list in code, with:
- step number and title;
- status;
- the steps it depends on;
- totals and a table of counts per entity (§8.1);
- the last Check, the last Migrate and the acceptance.

The operator works only from these records: list view, form and buttons. There is no custom Desk page (INT-012 §8).

**FR-1205 Check.** "Check" on a step SHALL read the source and report, without writing any HEIMS record:
- the rows in scope per entity;
- for each row: what would happen (create, update, unchanged), the defaults it would use, and the problems that would stop it (missing value, value not in a value map, unresolved link, and the HEIMS rules the mapper checks itself);
- totals per entity.

Check does not trial-insert into HEIMS, so a HEIMS validation that the mapper does not repeat first appears at Migrate, as an Exception on that row (amended during build).

Rules that need only the source can be checked at any time, even before earlier steps are migrated, so the college can start cleaning data early. A row that needs a record from a step not yet migrated is reported as "waits for step N", not as an error. The result SHALL be stored as Migration Issue records (FR-1210) and as the step's counts, and SHALL be downloadable as an Excel file for the college.

**FR-1206 Migrate.** "Migrate" SHALL load the step's entities in their fixed order (§8.4), as a background job on the long queue, committing every 500 rows and showing progress on the form. It SHALL refuse to start when any of these is true:
- the Source is not Ready;
- a step it depends on is not Accepted;
- another Migrate or Check is running on the site;
- no site backup newer than one hour exists (BR-1226).

The form SHALL offer "Take Backup", which runs the standard Frappe site backup with files and then allows Migrate.

**FR-1207 One row, one outcome.** For each source row in scope, Migrate SHALL record exactly one outcome in the Migration Map (BR-1206):
- **Migrated:** created or updated, with the defaults used;
- **Skipped:** by a skip rule or a business rule such as BR-1214, with the reason;
- **Exception:** the reason, the HEIMS error and, when another failed row is the cause, the row it waits for.

Each row SHALL run inside its own savepoint. A failed row is rolled back alone, and the run continues.

**FR-1208 Re-runs.** The Migration Map SHALL hold, per source row, the HEIMS record it became and a fingerprint of the values the mapping produced (with the mapping version). On a later Migrate:
- same fingerprint, target still there → nothing is written (unchanged);
- different fingerprint → only the fields the mapping owns are updated, through the document's save;
- row earlier Skipped or Exception → tried again;
- row no longer in the source → reported as "deleted in HiGrade" and left untouched in HEIMS (BR-1228).

A Migrate on unchanged data SHALL create and change nothing (SC-1203). When no map row exists yet, a mapping MAY adopt an existing HEIMS record that matches on its natural key (for example a State by name and country) instead of creating a second one.

**FR-1209 Load through HEIMS rules.** Every HEIMS record SHALL be created and changed through the Frappe document API (`insert`, `save`) or a whitelisted HEIMS action (for example `create_unit`). Rules:
- No direct SQL writes to HEIMS, ERPNext or HRMS tables.
- No `ignore_validate`, `ignore_mandatory`, `ignore_links` or `ignore_permissions`.
- No temporary status flips to get past a validation (BR-1205, BR-1211).

The job runs as the user who pressed Migrate. While it runs, emails are muted (`frappe.flags.mute_emails`).

**FR-1210 Issues.** Check and Migrate SHALL write Migration Issue records:
- type **Exception** (blocks acceptance), **Default** (a value the mapping filled in, for the college to confirm) or **Skipped**;
- for each: step, entity, source table and id, a readable reason, the HEIMS error text, and the row it waits for.

A later run that loads the row closes its Exception automatically. A Migration Manager MAY close an Exception by hand only as "Accepted Loss", with a reason. Issues SHALL be filterable and exportable through the standard list view and report view.

**FR-1211 Reconciliation.** After each Migrate, and on "Reconcile", the step SHALL show per entity:
- HiGrade rows in scope, migrated (created, updated, unchanged), skipped, exceptions and defaults;
- the **difference**: rows in scope minus migrated, skipped and exceptions, which must be 0;
- any map row whose HEIMS record has disappeared (counted as a difference).

A sample of 20 rows per entity SHALL show HiGrade and HEIMS values side by side.

**FR-1212 Acceptance.** "Accept" SHALL be allowed only to a Migration Manager, and only when:
- the last Migrate finished;
- the difference is 0;
- no Exception is open (BR-1227).

It records who, when and a remark. Accepting a step lets the steps that depend on it run. Migrating an accepted step again sets it back to Migrated, and it must be accepted again. One acceptance is enough (no second signer).

**FR-1213 Cancel.** A Migration Manager MAY cancel a queued or running job. Rows already committed stay. Because Migrate is safe to repeat (FR-1208), recovery is to run the step again; there is no checkpoint or resume.

### 3.2 Step 1: Reference lists

**FR-1220 Reference lists.** Step 1 SHALL load the HiGrade reference values used by records in scope, matched by name (case and spaces ignored) and created when missing:

| HiGrade | HEIMS | Notes |
|---|---|---|
| `res_country_state`, `res_district`, `res_taluk`, `res_place` | State, District, City, Place | Only values used by students or staff in scope. Country from the State's country. |
| `hgp_community` | Community | Used values only |
| `admission_board_study_list` | Qualifying Board | Used values only |
| `hgp_designation`, `hr_job`, `hr_employee.job_title` | Designation (ERPNext) | All used by staff. A blank designation uses the setting `default_designation`. |
| `academic_division`, `academic_sub_division`, `academic_discipline` | Academic Division, Academic Sub Division, Academic Discipline | All |
| `academic_program_level` | Academic Qualification Level | Matched to the HEIMS fixture values through the value map `qualification_level`. Never created. |
| `academic_degree` | Academic Qualification | Degree code from the HiGrade code or acronym; type and level from value maps |
| settings list `exit_reasons` | Exit Reason | Name and category, from the defaults (§8.3) |

### 3.3 Step 2: Institution

**FR-1221 Institution and campus.**
- The Institution (Company) SHALL already exist, created by HEIMS setup. Step 2 does not create it; if it is missing, the step reports one Exception.
- Step 2 SHALL fill the Institution's HEIMS fields from `res_company`: institution code (`institute_code`), nature (value map), management type (value map), established year, evening and diploma flags. A value already set on the Institution is kept unless the setting `overwrite_institution_values` is on.
- Only the one top-level `res_company` row is read. A second top-level company stops Check with an Exception, because one database must hold one institution (INT-012 §11).
- Step 2 SHALL create or adopt the one Campus from the settings `campus_code` and `campus_name` (DBCY: `MAIN`, "Main Campus") (BR-1212).
- Step 2 SHALL check that Institution-level Academic Settings exist. If they are missing, it reports a Skipped issue for information only, because HEIMS falls back to its built-in defaults (amended during build).

### 3.4 Step 3: Structure

**FR-1222 Categories.** Each HiGrade `org_category` used by an `hr_department` or `org_unit` SHALL become a Unit Category (unit level) or a Group Category (group level), matched by name. The nature comes from the value maps `unit_category_nature` and `group_category_nature`, defaulting to Other. Unused categories are Skipped.

**FR-1223 Units and departments.**
- Each `hr_department` SHALL become a Unit with its ERPNext Department through `heims_core.heims_structure.units.create_unit`, loaded parents first, with its code, category, parent unit, Campus, academic flag and established year.
- An empty code is made from the name, unique within the Institution (Default). A missing category uses the setting `default_unit_category` (Default). A department name used twice gets its code added (Default).
- Each unit-level `org_unit` without a department SHALL become a Unit with no Department (Unit Block).
- Inactive HiGrade departments are loaded active and set inactive in step 10 (BR-1211), so that history can still link to them.

**FR-1224 Groups.** Each group-level `org_unit` SHALL become a Group with its code (made unique when reused), name, category, parent group and owning Unit. Members are loaded in step 4 (FR-1234).

### 3.5 Step 4: Staff (minimal)

**FR-1230 Employees.** Each `hr_employee` SHALL become an HRMS Employee with these fields:

| HEIMS field | Comes from |
|---|---|
| first, middle and last name | the HiGrade name fields |
| gender | value map |
| date of birth | `birthday` |
| date of joining | earliest `employee_life_log.start_date`; otherwise the setting `default_joining_date` (Default) |
| company | the Institution |
| department | the Unit's Department |
| designation | latest life-log designation, then `job_title`, then `default_designation` |
| employee number | the HiGrade staff code (`acronym`) |
| mobile and company email | HiGrade values, used only when valid; invalid ones are left empty (Default) |
| status | **Active** |

Former staff are set to Left in step 10, with the relieving date from `wizard_employee_exit` or the life log (BR-1211, BR-1220).

The following rows become Exceptions: a missing date of birth or gender, and a date of birth on or after the joining date. (HRMS requires these, and HiGrade has 5 employees without a date of birth.)

**FR-1231 Faculty Profiles.** HEIMS needs a Faculty Profile for every employee who teaches, coordinates a section or is assigned workload. Step 4 SHALL create one for each employee who meets any of these:
- is teaching staff in HiGrade;
- appears on a `course_allocation_line`;
- appears on an `academic_class_teacher` row.

The faculty type comes from the value map `faculty_type` (default from settings) and the department from the employee's Unit. If that Unit is not academic, the row is an Exception for the college to correct (move the staff member, or mark the department academic).

**FR-1232 Department heads.** Each `hgp_unit_heads` row SHALL become a Department Head Appointment (department, employee, from date, to date). HEIMS forbids overlapping appointments, so an overlap is an Exception. The SR-1203 end-date rule for former staff applies to an open row.

**FR-1233 Principal.** Each `res_company_principal` row SHALL become an Institution Head Appointment with role Principal.

**FR-1234 Group members.** Each staff `allocate_membership` row SHALL become a Group Member row (member type Staff) with its Group Role, which is matched by name or created, and its dates. SR-1203 and SR-1204 apply.

### 3.6 Step 5: Calendar (amendment A1, approved 2026-12-15)

Added on 2026-12-15 at the Product Owner's request ("first academic year, term"), before steps 6 to 10. Step 5 depends on step 2 (the Institution and Campus). Facts from `hgp_dbcy`: 16 academic years (2011-2012 to 2026-2027); 16 year terms, all from 2019-2020 on (Odd and Even, plus one "jan-feb" session in 2020-2021); years 2011-2012 to 2018-2019 have no terms. `dbcy.localhost` has no Academic Year or Term yet.

**FR-1240 Academic Years.** Each `academic_year` row SHALL become an Academic Year of the Institution, active or not (Product Owner, 2026-12-15: bring every record):
- year code in the HEIMS form `YYYY-YY` (HiGrade `2026-2027` becomes `2026-27`; the record is named `<abbr>-2026-27`, for example `DBC-2026-27`); a HiGrade name that is not `YYYY-YYYY` keeps its own text;
- start and end date from HiGrade; sequence in start-date order; all campuses;
- status **Open**, whatever HiGrade says. Past years become Completed in step 10 (BR-1211), because HEIMS refuses new terms in a Completed year.
Matched by year code, so a year made earlier by HEIMS setup is adopted, not duplicated.

**FR-1241 Academic Terms.** Each `academic_year_term` row SHALL become an Academic Term of its year:
- term code from the HiGrade code, upper case (`ODD`, `EVEN`, `JAN-FEB`); a code used twice in one year gets a number suffix;
- term name as HEIMS templates write it: `<term label> <start year>`, the label from the value map `term_label` (Odd → "Odd Semester", Even → "Even Semester", Annual → "Annual Term"; others: the HiGrade name or code);
- term type from the value map `term_type` on the HiGrade term configuration, then on `term_type` (Odd → Odd, Even → Even, Annual → Annual, session → Other; fallback Other, recorded as a Default);
- start and end date from HiGrade; sequence in start-date order within the year;
- status **Planned**. Step 10 moves past terms to Closed and the running term to Teaching, through the normal status changes.
A year with no terms in HiGrade gets none (BR-1222).

**FR-1242 Term outside its year.** HEIMS requires a term to fall inside its year. When a HiGrade term ends after its year (on `hgp_dbcy`: 2022-2023 Even ends 2023-06-18, the year 2023-06-16) or starts before it, step 5 SHALL widen the year to cover the term, provided the widened year does not reach into the next or previous year; this is recorded as a Default on the year. Otherwise the term is an Exception for the college.

**FR-1243 Overlapping terms.** A term that overlaps another term of the same year is loaded (HEIMS allows it) and recorded as a Default naming the other term. On `hgp_dbcy` this is the 2020-2021 "jan-feb" session, which overlaps the Even term and carries 58,300 attendance days.

### 3.7 Step 6: Programme (amendment A2, approved 2026-12-15)

Step 6 depends on steps 3 (academic departments) and 5. It loads every row, active or not (Product Owner, 2026-12-15). Facts from `hgp_dbcy` (`hgp_base` models; `hgp_dbima` is not installed): 13 programmes (`academic_programme`), 58 versions (`academic_programme_version`), 1,089 curriculum rows (`academic_programme_curriculum`), 2,158 courses (`academic_course`), credits per course and version in `academic_credits_version` (1,491 rows); 93 course codes on 191 rows; 1,192 courses without stored hours; 27 versions without curriculum (22 of them used by students); 105 courses without a department; no campus and no "programme offering" table (the nearest is `batch_programme_version`, 63 rows for the 2020 to 2026 batches).

**FR-1249 Credit scheme and course categories** (Product Owner, 2026-12-15: OQ-1206, OQ-1207). HiGrade has no credit scheme, so step 6 SHALL create one Credit Scheme from the settings (`credit_scheme`, default "HiGrade Credits"; unit Credit; hours per credit from `hours_per_credit`, default 15; no rounding) and use it on every programme and version. HiGrade's own course categories (`hgp_academic_course_category`, 59 rows) SHALL become HEIMS Course Categories by name (two rows named "PVC" become one), every one of them, used or not. HiGrade's course *type* (`academic_course_type`: Core, Elective, Allied...) is a different classification with no HEIMS field and is not loaded. No progression rule set is set (HEIMS does not require one).

**FR-1250 Programmes.** Each `academic_programme` SHALL become a Programme owned by the Institution: code = HiGrade acronym; name; department = the Unit's Department from step 3 (must be academic); degree = the Academic Qualification from step 1; duration and unit from HiGrade (`duration`, `duration_type`); term pattern from `term_unit` (S → Semester, T → Trimester, A → Annual; other → Semester as a Default); credit scheme from FR-1249; active flag from HiGrade. Matched by code.

**FR-1251 Programme Versions.** Each version SHALL become a Programme Version of its programme, created Draft (HEIMS forces Draft on insert):
- version code = HiGrade `programme_version`, upper case; a code repeated within a programme (DBCY: programme 18 "V5" twice) gets `-2` on the inactive row;
- effective from year = the HiGrade start year; when missing (DBCY: 1 version), the programme's established year, as a Default;
- basis Credit Based; minimum credits = HiGrade `credit_score`; when that is 0 or empty, the sum of the version's curriculum credits; when there is no curriculum either, the largest minimum of the programme's other versions; each fallback is a Default. A version with none of these is an Exception;
- credit scheme from FR-1249; no progression rule set.

**FR-1252 Academic Levels.** Each version SHALL get one Academic Level per semester, 1 to the programme's `no_of_semester` (or the highest semester its curriculum uses, if larger), named "Semester n", expected term type Odd for odd n and Even for even n.

**FR-1253 Courses.** One HEIMS Course per HiGrade course code (BR-1217):
- rows that share a code and a name become one Course; the row used in curriculum wins, then the active row, then the lowest id; the others map to it;
- rows with the same code and a different name get `-2`, `-3` (DBCY: 12 codes) and are listed as Defaults for the college to confirm;
- department: the course's Unit Department; with no department (DBCY: 105) or a non-academic one, the department of the programme whose curriculum uses it, as a Default; otherwise an Exception;
- course type from `course_type` (theory → Theory, practical → Practical, theory_cum_practical → Theory with Practical, project_work → Project, internship → Internship, field_work → Field Work);
- course category = the HEIMS Course Category made from the course's HiGrade category (FR-1249); a course with none (DBCY: 81, one of them in a curriculum) gets the setting `default_course_category` (default "Core") as a Default;
- lecture, tutorial and practical hours from HiGrade; with none, lecture hours = credits × `hours_per_credit` as a Default (BR-1218); with neither hours nor credits, lecture hours = `default_credits` × `hours_per_credit` as a Default (OQ-1208, amended by OQ-1234);
- a Practical course gets exam hours from the setting `practical_exam_hours` (default 3) as a Default, because HEIMS requires them and HiGrade has none;
- status **Active** for every course, because HEIMS adds only Active courses to a curriculum; step 10 sets HiGrade-inactive courses Inactive (BR-1211);
- introduction and closure years from `start_year`, `end_year`.

**FR-1254 Course Credits.** For each (course, version) pair in `academic_credits_version` whose version is loaded, the Course SHALL get a Course Credit row with those credits. A curriculum row with no such pair uses the course's `credit_count` when above 0, as a Default; with neither, the curriculum row is an Exception (HEIMS needs credits above 0).

**FR-1255 Curriculum.** Each `academic_programme_curriculum` row SHALL become a Curriculum Course of its version (programme from the version, not the row): level = `semester_from`; end level = `semester_to` when later; enrolment method from `enrollment_method` (dm → Direct, im → Indirect, sc → Student Choice; empty → Direct as a Default); paper number from `paper_no`. A (version, course) pair repeated in HiGrade (DBCY: 5) loads once.

**FR-1256 Version status.** Versions stay **Draft** in step 6, so that curriculum can still be added. Moving them to Approved and Active (BR-1225) needs HEIMS's version checks and the Principal's role, and happens in step 10 (OQ-1210).

**FR-1257 Programme Offerings.** For each version named in `batch_programme_version`, step 6 SHALL create one Programme Offering at the college's campus, Full-time, active. Sanctioned intake from `programme_sanctioned_strength` for the latest year, when present.

**Not loaded in step 6:** HiGrade programme structure (`programme_course_category`: minimum and maximum credits per category) and elective pools (`academic_programme_option` and groups are empty) (OQ-1211); the yearly course offering `academic_term` and per-student curriculum `hgp_student_curriculum`, which belong to steps 7 and 8.

**Step 1 correction (found while designing step 6).** HiGrade `academic_degree` has two level columns; step 1 read `programme_level`, which says `ug` for M.Phil. and Ph.D., instead of `level` ("Doctrate"). Step 1 SHALL read `level` first, so MPHIL and PHD become Doctoral & Research on the next step 1 run.

### 3.8 Step 7: Student record (amendment A3, approved 2026-12-15)

Step 7 depends on steps 1 (communities, places, exit reasons) and 6 (versions, levels, offerings). It loads batches, sections, students with their guardians, and one Programme Enrolment per student. Facts from `hgp_dbcy`:
- **Students.** 5,716 `hgp_student` rows (each one a `res_partner` for name, gender, date of birth and address); 5,314 registered, 402 not.
  - 3,485 have programme, version and batch; 1,942 have programme and batch but no version; 284 have none of the three (no roll number, no yearly history: abandoned applications).
  - Roll numbers are unique where present (5,415); 301 are empty; 4 pairs differ only in case or spaces.
- **Batches and classes.** 15 batches are intake calendar years (2012 to 2026), not tied to a programme. 38 classes are programme + year of study; only CA has two divisions (1CAA/1CAB…); CS-RES has no year of study.
- **Yearly history.** `res_partner_life_log` (14,001 student rows) holds each student's class and status per academic year; the last row is completed 3,673 (74 of them not in the final year), inprogress 1,150 (100 of them in a past year), discontinued 503, absent 104, dismissed 1.
- **Guardians.** `res_family` holds 12,920 family rows for 4,877 students: Father 4,865, Mother 4,512, Sister 1,825, Brother 1,677, and 41 other relatives or guardians.
- **Versions.** 17 programme-and-batch groups (554 students) hold two or more versions. Only 8 of the 58 migrated versions pass HEIMS's approval checks: 27 have no curriculum, and most others fail because HiGrade's curriculum holds fewer credits than the version's credit score or leaves later semesters empty.

**Cooked values (Product Owner, 2026-12-15).** Most of what HEIMS needs is not in old HiGrade, and HEIMS is built differently. Where HiGrade lacks a value HEIMS requires, the step derives one by a stated rule and records it as a Default the college can see and correct, so that the record loads without defects. Exceptions are kept only where a value would be invented about a person's identity, or where the source row is junk.

HEIMS rules that shape the step:
- An Academic Batch can be created only on an **Active** programme version.
- HEIMS makes a version Active only after approval (`transition_version`), which refuses a version that fails `version_checks`, and an Active version's levels and curriculum are frozen.
- A Student needs roll number (its name, unique), first name, date of birth and gender (Male, Female, Transgender).
- A Programme Enrolment of an exit status needs an Exit Reason of the same category and an exit date. Inserting it creates one Student Curriculum row per curriculum course of the version (status Pending).
- Students sit in a Section only through Term Enrolment, which belongs to step 8.

**FR-1258 Version activation** (OQ-1216). Before any batch, step 7 SHALL make Active every programme version that a migrated student's enrolment uses. A version that passes HEIMS's approval checks goes through `transition_version` (Draft → Approved → Active). A version that fails them is moved through the same two statuses with the version's own controller (the `status_change` flag that `transition_version` sets), approved by the migration user, and each failed check is recorded as a Default for the college. Versions no student uses stay Draft for step 10. This replaces OQ-1210's "activate in step 10" for the versions students use.

**FR-1259 Student's programme version** (BR-1213). The version is HiGrade's `programme_version_id`. Without one, it is the version of the student's programme that started most recently on or before the batch year; for a batch older than every version, the programme's first version. Either is a Default. This cooks the value instead of BR-1213's Exception (OQ-1222).

**FR-1260 Programme Offerings.** A version that students use but that step 6 did not offer (not in `batch_programme_version`) gets its Programme Offering here, at the college campus, Full-time, as a Default.

**FR-1261 Academic Batches** (BR-1215). One Academic Batch per (version, intake year) that migrated students hold.
- Code `<PROGRAMME>-<YEAR>` (`CA-2024`); the intake year is the HiGrade batch name.
- Where one programme and year hold several versions, the version with the most students keeps the plain code and the others get the version code appended (`CA-2020-V2-2017`), each listed.
- Entry level 1; status **Active** for every batch (BR-1211); step 10 sets Completed batches (OQ-1221).

**FR-1262 Sections** (BR-1216).
- One Section per (batch, division). The division is the last letter of the class code where the programme has more than one class in the same year of study (DBCY: CA, A and B), otherwise A.
- A student's division is the one in their latest yearly history row. A student who changed division is listed.
- The student is placed in the Section by step 8's Term Enrolments; step 7 creates the Sections and keeps each student's division in the Migration Map for step 8.

**FR-1263 Students.**
- Skipped and listed: a student with no programme and no batch (284 on DBCY: no roll number and no yearly history, registered or not; OQ-1223). A student with a programme but no batch gets the batch of their admission year, as a Default.
- Roll number = HiGrade `roll_nb`, trimmed and upper case.
  - With none: `MIG-<HiGrade id>`, as a Default (BR-1221).
  - Two students whose roll numbers differ only in case or spaces: the second gets `-2`, as a Default (OQ-1220).
- Names:
  - first name = the partner's name;
  - last name = the partner's `last_name`;
  - regional name = `regional_first_name`.
- Personal details:
  - date of birth = `birthday`; without it, 1 June of (intake year − 18), as a Default (OQ-1224);
  - gender male / female / other → Male / Female / Transgender; missing (1 student) is an Exception, since it cannot be derived (OQ-1224);
  - nationality from the partner's country;
  - community = the step 1 Community of `community_id`.
- Numbers: admission number = `admission_nb` (empty text treated as none).
- Contact: mobile (dropped with a Default when it is not a phone number), personal email.
- Addresses: permanent address = the partner's address with the step 1 Place, City, District and State; residential address = `res_street`… when different.
- Enabled.
- Status and current programme come from HEIMS's enrolment sync; the mapper does not set them.

**FR-1264 Guardians.**
- Each `res_family` row of the student with relation Father or Mother becomes a Guardian row: name, mobile, email, occupation.
- Grandparents, uncles, aunts, husband and the two "Guardian" relations become relation Guardian.
- Brothers and sisters are not guardians and are not loaded (OQ-1218).

**FR-1265 Programme Enrolment** (BR-1224). One per student, in their Academic Batch.
- Admission date = HiGrade `admission_date`; with none, the start of the batch's first academic year, as a Default.
- Entry type Regular; entry level 1, or the first semester of the first year of study in the history when that is above 1 (6 students), as a Default.
- Status from the last yearly history row:

  | Last row | Status |
  |---|---|
  | inprogress, in the current year | Active |
  | inprogress, in a past year (100) | Discontinued, exit reason "Did not return", as a Default (OQ-1219) |
  | completed, final year of study | Completed |
  | completed, earlier year (74) | Discontinued, exit reason "Did not return", as a Default (OQ-1219) |
  | discontinued | Discontinued, exit reason "Discontinued" |
  | dismissed | Dismissed, exit reason "Dismissed" |
  | absent | Discontinued, exit reason "Did not return" |

- Exit date = HiGrade `date_of_leaving`, else the end of the last history year.
- HiGrade's free-text exit note goes to remarks.
- HEIMS creates the Student Curriculum rows; step 7 does not change them (results are a later step).

**Not loaded in step 7** (OQ-1217): HiGrade fields that HEIMS has no place for: university register number (`register_nb`, 5,310 students), reservation category (`caste_id`), religion, Aadhaar, EMIS, UMIS, ABC id, blood group, mother tongue, bank details, alumni and certificate records. Also not loaded here: per-student course lists (`hgp_student_curriculum`) and course-section membership (`academic_bound_class_student`), which belong to step 8.

### 3.9 Step 8: Teaching history (amendment A4, approved 2026-12-17)

Step 8 depends on steps 4 (staff), 5 (terms) and 7 (batches, sections, enrolments). For each HiGrade semester that has teaching, oldest first, it loads:
- the batches active in the term and each student's term enrolment;
- the courses offered and their teaching groups;
- the faculty who taught them;
- each student's registration in their groups.

Class coordinators become Section Coordinators.

**Facts from `hgp_dbcy`.**
- **Where history exists.**
  - Teaching history exists only from 2020-21 (14 semesters to 2026-27 EVEN); 2011-12 to 2019-20 have none.
  - Per semester: about 200 to 750 teaching groups and 10,000 to 33,000 student rows.
- **Courses offered and groups.**
  - Courses offered per semester: `academic_term`, 4,318 rows. 81 course-and-semester pairs are repeated, mostly in 2024-25 ODD; 1,577 offerings have no group.
  - Teaching groups: `staff_course_allocation`, 4,443 rows: regular 3,302, course_base 424, mentoring 365, addon_based 217, group_base 135. Each regular group has one class, so one section.
  - 861 regular groups have no faculty, mostly 2023-24 EVEN, 2024-25 ODD and 2026-27 ODD.
- **Faculty.** `course_allocation_line`, 4,166 rows: 173 staff, with hours and a primary flag; 366 groups have two or more teachers.
- **Students in groups.** `academic_bound_class_student`, 183,743 rows: regular 139,938, course_base 22,477; 5,799 are inactive and 253 pairs are repeated.
- **Class coordinators.** `academic_class_teacher`, 116 rows, 2022-23 to 2026-27, with dates.

**HEIMS rules that shape the step.**
- A batch can be activated for a term only while the term is Registration Open or Teaching.
- A student gets a Term Enrolment only while their Programme Enrolment is **Active**. A Completed enrolment can never return to Active.
- A Teaching Assignment needs an Active employee with an active Faculty Profile, and dates inside the term.
- A Term Course needs a course with hours. An audience row needs the course in the batch's curriculum and an activation at that level.
- Course Registrations and assignments check registration windows, seat quotas, prerequisites and workload limits. HEIMS's own `system` and `ignore_window` flags skip them, as its bulk services do.
- Inserting a Course Registration as Registered marks the student's curriculum line Registered.

**FR-1266 Step 7 loads enrolments Active** (amends A3 FR-1265; OQ-1226). Every Programme Enrolment loads **Active**. Step 10 sets the status from the student's last yearly row (the FR-1265 table: Completed, Discontinued, Dismissed, with exit reason and date), after their history is in. This applies BR-1211 to enrolments as it already applies to staff, years and terms.

**FR-1267 Terms.** Each HEIMS term that has HiGrade teaching moves Planned → Registration Open → Teaching before its records load. Step 10 moves past terms to Closed (OQ-1228). Terms with no teaching stay Planned.

**FR-1268 Batch activations and term enrolments.**
- For each (batch, term) whose students sit in regular or course-based groups of that term, one Academic Batch Term Activation:
  - level = semester of study: year of study from the group's class, ODD → 2y−1, EVEN → 2y; Annual programmes use the year;
  - inserted at Registration Open with HEIMS's `ignore_window` flag, then saved Active.
- Each such student gets one Term Enrolment:
  - Enrolled, at that level, in the Section of their regular group's class (CA: A or B), dated at the term start.

**FR-1269 Term Courses.**
- One Term Course per HEIMS term and course, at the college campus. Repeated HiGrade offerings become one, and the extra rows are listed (OQ-1229).
- Audience rows go to the batches whose students take it, with the level, section and enrolment method of the batch's curriculum line.
- A batch whose version's curriculum does not hold the course gets no audience row: its students are still registered, and this is listed as a Default (OQ-1232).
- Status Planned, moved by HEIMS when its groups are staffed.

**FR-1270 Teaching Groups.**
- One per HiGrade regular or course-based group.
- Group code: the section letter for a regular group; G1, G2… in order for the course-based groups of a course.
- Workload type from HiGrade (Regular → Single, Split, Combined).
- Lecture hours per week = HiGrade hours, capped at the course's hours as a Default.
- Section rows from the group's classes.
- A second group for the same term, course and class (HiGrade twins from repeated offerings) is skipped and listed (OQ-1229).

**FR-1271 Teaching Assignments** (BR-1220).
- Each active HiGrade faculty line becomes a Teaching Assignment, Active, with the term's dates and HEIMS's `system` flag (no workload approval or cap):
  - the first primary line is Primary, the others Co-teacher;
  - hours from the line, else the group's;
  - a Single group with several teachers becomes Split, and hours are scaled so they add up to the group's, both as Defaults (OQ-1230).
- An inactive line (a replaced teacher) loads as Ended.
- A group with no faculty loads without an assignment and is listed as "unstaffed" (OQ-1231).
- A teacher who is not Faculty (no Faculty Profile) is an Exception.

**FR-1272 Course Registrations.**
- Each student row of a regular or course-based group becomes a Course Registration in that group's Term Course and Teaching Group:
  - attempt Regular, status Registered;
  - HEIMS's `system` and `ignore_prerequisites` flags.
- An inactive HiGrade row becomes Dropped with reason "Inactive in HiGrade" (OQ-1233).
- A repeated (group, student) pair loads once.

**FR-1273 Section Coordinators** (BR-1223).
- Each `academic_class_teacher` row becomes a coordinator row, with the row's dates, on the Section of the batch whose students sat in that class that year (from their yearly history).

**FR-1274 Preconditions.** Check refuses step 8 while HEIMS would bill students for late term enrolment (Fee Settings `fee_auto_bill_late_enrolment` on with Fees enabled), so that the migration never raises fees (OQ-1235).

**Not loaded in step 8:**
- mentoring groups (365; a later Mentoring step);
- add-on groups (217; out of scope, BR-1219);
- group_base groups (135; skipped and listed, BR-1219);
- attendance, grades and the timetable;
- elective registration forms (`course_register_student`, already reflected in the group rows).

**Step 10 (recorded here for its spec).** Step 10 finishes each past term in the order HEIMS needs:
1. complete its Term Courses;
2. complete, then close, its activations;
3. set each Programme Enrolment's final status;
4. close the term.

### 3.10 Steps 9 and 10: Workload check and final statuses (amendment A5, approved 2026-12-18)

Steps 0 to 8 loaded every record in its normal working state (BR-1211). Step 9 has HEIMS work out each teacher's workload for each term and compares it with HiGrade's. Step 10 then moves past records to their real final states. It uses HEIMS's own status changes, in the order HEIMS needs.

**Facts from `hgp_dbcy` and HEIMS.**
- **HiGrade workload.** HiGrade stores no workload summary. Its "Faculty Workload" report adds up `course_allocation_line.hrs` for each staff member and term:
  - only regular and course-based classes;
  - inactive lines are counted too;
  - staff who have left are left out.

  On that basis, 2026-27 ODD has 61 staff and 1,327 hours.
- **HEIMS workload.** HEIMS keeps one Workload Summary per teacher per term (`refresh_summary`). It counts only assignments that are Approved or Active. Assignments loaded as Ended add nothing.
- **Order in HEIMS.**
  - A term course can be completed only from Running.
  - It can be Running only when every group has an Active Primary teacher. 838 groups have none.
  - Completing a term course is what records the students' curriculum lines, so it must happen before the activation is completed.
  - A Closed term accepts no completions.
  - A year can be Completed only when all its terms are Closed.
  - A Programme Enrolment ends through its status, with an exit reason of the matching category and a reason for the change. If no exit date is given, it is stamped with today's date.
  - Completing an activation stamps today's date on its term enrolments.
  - A teacher whose Faculty Profile is inactive, or whose employee record is Left, cannot have an assignment saved.
- **Results.** HiGrade holds a result for each student, course and exam session in `hgp_exam_result`: 136,798 rows, mostly PASS, RA or AAA. There are no grades and no earned credits. HEIMS Student Curriculum has no grade field.
- **Current period.** The current year is 2026-27 (the only active year). The current term is 2026-27 EVEN (id 48, 1 December 2026 to 31 May 2027). 2026-27 ODD ended on 30 November 2026.
- **Former staff.** HiGrade's own marker is `hr_employee.exit_staff` (230 staff): the life log has an exit row and no active row. The exit date is `employee_life_log.end_date`. 3 such staff taught in 2026-27 ODD; none teach in EVEN.
- **Masters.**
  - Courses: 207 with `active` false.
  - Departments: 3 inactive, none of them academic.
  - Versions: 1 inactive.

**FR-1275 Step 9: workload per teacher and term.** For every teacher with an Active assignment in a migrated term, step 9 has HEIMS refresh the Workload Summary through its own `refresh_summary`. Summaries stay Draft (OQ-1242).

**FR-1276 Step 9: comparison.** Step 9 compares, for each teacher and term:
- HEIMS's planned teaching load, with
- HiGrade's report figure: line hours of regular and course-based classes, whatever the line status.

A difference is accepted when it is explained by what step 8 listed:
- inactive lines loaded as Ended;
- hours capped at the group or course hours;
- hours shared among Split teachers;
- repeated lines that were skipped;
- lines lost because the teacher has no Faculty Profile.

An explained difference is a Default. A difference that nothing explains is an Exception. The step's list shows HiGrade hours, HEIMS hours, the difference and its causes.

**FR-1277 Step 10: past terms finish in HEIMS's order.** A past term is any term that ended before today. For each past term, oldest first:
1. Each term course whose groups all have a Primary teacher moves Planned → Running → Completed, with outcome **Attempted** (OQ-1236). Its groups and registrations complete with it.
2. A term course with an unstaffed group cannot run in HEIMS. It stays as it is and is listed. Its registrations are completed by the activation (OQ-1237).
3. Each activation moves Active → Exam Processing → Completed → Closed. Its term enrolments become Completed, dated the term's end date, not today (OQ-1238).
4. The term moves Teaching → Examination → Result Processing → Closed. A past term with no teaching, which is still Planned, goes through every status to Closed.

The current term stays Teaching, with everything in it open (OQ-1239).

**FR-1278 Step 10: enrolment final status.** Each Programme Enrolment gets the status from `EnrolmentMapper.final_outcome` (A3 FR-1265 table, A4 FR-1266):
- Completed, Discontinued or Dismissed, with the exit date from HiGrade;
- the HEIMS exit reason mapped by OQ-1240;
- the reason for the change: "Migrated from HiGrade: <last yearly status>".

HiGrade's free-text reason stays in the enrolment's remarks. Enrolments that stay Active are not touched.

**FR-1279 Step 10: years and batches.**
- A past year whose terms are all Closed moves to Completed, through In Progress, including years with no terms (OQ-1243).
- The current year is left as HEIMS keeps it.
- A batch with no Active or On Leave enrolment left moves to Completed (OQ-1245).

**FR-1280 Step 10: masters.**
- A course inactive in HiGrade (`active` false) becomes Inactive (OQ-1244).
- An inactive HiGrade department is disabled.
- An inactive version that is Active becomes Retired, with reason "Inactive in HiGrade", through the same status flag as step 7.
- Draft versions stay Draft.

**FR-1281 Step 10: former staff.** A staff member HiGrade marks as exited (`exit_staff`) becomes Left (OQ-1241):
- relieving date: the latest life-log end date; with none, the setting `former_staff_end_date`, as a Default;
- the Faculty Profile is made inactive first;
- their assignments keep their status as history.

A former staff member with an Active assignment in the current term stays Active and is listed. A Left refused by HRMS (for example, someone still reports to them) is an Exception.

**Not done in steps 9 and 10:**
- **Exam results and earned credits.** OQ-1236: a later Results step would carry HiGrade's PASS, RA and AAA results, from a new intent.
- Approving workload summaries.
- Archiving years.
- User accounts.

## 4. User Roles and Permissions
| Action | Migration Manager | System Manager | Others |
|---|---|---|---|
| Create / edit Migration Source and settings | Yes | Yes | No |
| Check Source, Check a step, Reconcile | Yes | Yes | No |
| Migrate, Take Backup, Cancel | Yes, and must also hold System Manager (BD-1) | Yes, with Migration Manager | No |
| Close an Exception as Accepted Loss | Yes | No | No |
| Accept a step | Yes | No | No |
| Read Migration Map, Issues, Runs | Yes | Yes | No |
| Export issues / readiness | Yes | Yes | No |

`Migration Manager` is a new role shipped by the app. Every whitelisted method checks the role on the server.

## 5. Organizational Scope Rules
A site holds one Institution (BR-1201). Migration records are not scoped further. The migrated HEIMS records keep the normal HEIMS scope rules, and `same_institution` checks run as usual.

## 6. Workflow Specification
Migration Step status:

| From | Action | To | Condition |
|---|---|---|---|
| Not Started / Checked / Migrated | Check | Checked (or unchanged if already Migrated) | Source Ready; nothing running |
| Not Started / Checked / Migrated / Accepted | Migrate | Running → Migrated, or Failed | FR-1206 conditions; an Accepted step returns to Migrated |
| Running | Cancel | Failed | Migration Manager |
| Failed | Migrate | Running | as above |
| Migrated | Accept | Accepted | FR-1212 conditions |
| Any other | Accept | refused | ERR-1205 |

Migration Run status: Queued → Running → Completed | Failed | Cancelled.

## 7. Business Rules
INT-012 BR-1201 to BR-1212, BR-1220, BR-1226 to BR-1228 apply in this version. Rules derived here:

- **SR-1201** Matching by name ignores case, leading and trailing spaces and double spaces.
- **SR-1202** Generated codes (units, groups) are upper case, letters and digits only, at most 10 characters, and made unique with a numeric suffix. The same source row always produces the same code on a re-run, because the code is kept in the map.
- **SR-1203** A HiGrade membership or head appointment that is still open but belongs to someone who has left ends on that person's exit date. With no exit date, it ends on the date in the setting `former_staff_end_date`, which defaults to the day before the first Migrate of step 4 and is fixed after that run, and it is recorded as a Default. (Carried from INT-010 BD-2, which the Product Owner confirmed on 2026-12-14.)
- **SR-1204** When the same person has two open rows in the same group, the earlier row ends the day before the later one starts, recorded as a Default. (INT-010 BD-3, confirmed 2026-12-14.)
- **SR-1205** Step order and dependencies: 0 → 1 → 2 → 3 → 4. Step 4 depends on steps 2 and 3.
- **SR-1206** Change from INT-012 §9: department head appointments and group members move from step 3 to step 4, because they need employees. The step's content is otherwise unchanged. (Approved by the Product Owner, 2026-12-15.)

## 8. Data Requirements

### 8.1 DocTypes in `heims_migrate` (module "HEIMS Migrate")
| DocType | Purpose | Key fields |
|---|---|---|
| Migration Source | one college dump (FR-1202) | `client_code` (name, unique), label, host, port, database, db_user, db_password (Password), status (Not Checked / Ready / Not Ready), checked_on, hgp_base_version, layout_report; settings: campus_code, campus_name, hours_per_credit, default_designation, default_joining_date, former_staff_end_date, overwrite_institution_values; child tables Migration Value Map (map_name, source_value, target_value) and Migration Skip Rule (step, source_table, field, value, reason) |
| Migration Step | one step of one Source (FR-1204) | source, step_no, title, status, depends_on (text), last_check, last_run, totals (in scope, migrated, skipped, exceptions, defaults, difference), accepted_by, accepted_on, acceptance_remarks; child table Migration Step Entity (entity, in_scope, created, updated, unchanged, skipped, exceptions, defaults, difference). Name `{source}-S{nn}` |
| Migration Run | one Check or Migrate (FR-1206, FR-1213) | source, step, mode (Check / Migrate), status, started_by, started_on, finished_on, backup_file, job_id, counts, error |
| Migration Map | one source row (FR-1207, FR-1208) | source, step, source_table, source_id, target_doctype, target_name, fingerprint, mapping_version, outcome (Migrated / Skipped / Exception), defaults_used, last_run. Unique (source, source_table, source_id); index (target_doctype, target_name) |
| Migration Issue | exceptions, defaults and skips (FR-1210) | source, step, run, entity, issue_type (Exception / Default / Skipped), source_table, source_id, reason, error_text, waits_for, status (Open / Closed), closed_as (Loaded / Accepted Loss), close_reason |

None of these are submittable.

### 8.2 Changes in `heims_core`, ERPNext and HRMS
None. If a HEIMS rule blocks genuine history, it is raised as a question (BR-1211), not changed silently.

### 8.3 Default settings (HiGrade 13 India; overridable per Source)
| Setting or map | Default |
|---|---|
| campus_code / campus_name | Institution abbreviation / "Main Campus" (DBCY override: `MAIN`) |
| hours_per_credit (used from step 6) | 15 |
| default_designation | "Staff" |
| default_joining_date | start of the earliest academic year in the source |
| former_staff_end_date | empty (set by the first Migrate of step 4, SR-1203) |
| overwrite_institution_values | off |
| gender | male → Male, female → Female, transgender/other → Transgender |
| institution_nature | co-ed → Co-Education, men → Men, women → Women |
| management_type | by name, same text |
| unit_category_nature | Faculty, School → Faculty or School; Department; Office; Centre; Library; Block; else Other |
| group_category_nature | Council, Board, Committee, Cell, Club, Association, Sports; else Other |
| default_unit_category | Department |
| qualification_level | UG, PG, Research by name |
| faculty_type | permanent → Permanent; aided → Aided; guest, contract → Guest; else Permanent |
| exit_reasons | Completed (Completed), Did not return (Discontinued), Discontinued (Discontinued), Dismissed (Dismissed), Withdrawn (Withdrawn) |

The exact target values are checked against the HEIMS Select options when the app is built (TASK-1205). A wrong value fails Check, not Migrate.

### 8.4 Load order and natural keys
| Step.order | HiGrade | HEIMS | Adopt existing record by |
|---|---|---|---|
| 1.10 | `res_country_state` | State | name and country |
| 1.20 | `res_district` | District | name and state |
| 1.30 | `res_taluk` | City | name and district |
| 1.40 | `res_place` | Place | name and city |
| 1.50 | `hgp_community` | Community | name |
| 1.60 | `admission_board_study_list` | Qualifying Board | name |
| 1.70 | `hgp_designation`, `hr_job`, job titles | Designation | name |
| 1.80 | `academic_division`, `academic_sub_division`, `academic_discipline` | Academic Division, Sub Division, Discipline | name |
| 1.90 | `academic_program_level` | Academic Qualification Level | value map (match only) |
| 1.100 | `academic_degree` | Academic Qualification | degree code |
| 1.110 | settings | Exit Reason | name |
| 2.10 | `res_company` | Company (update only) | the site's Institution |
| 2.20 | settings | Campus | (company, campus_code) |
| 2.30 | — | Academic Settings (check only) | Institution scope |
| 3.10 / 3.20 | `org_category` | Unit Category / Group Category | name |
| 3.30 | `hr_department` (parents first) | Unit + Department | Department name in the company |
| 3.40 | `org_unit` (unit level, no department) | Unit (Block) | (company, unit name) |
| 3.50 | `org_unit` (group level) | Group | (company, group name) |
| 4.10 | `hr_employee` (+ `employee_life_log`, `wizard_employee_exit`) | Employee | map only |
| 4.20 | employees who teach (FR-1231) | Faculty Profile | employee |
| 4.30 | `hgp_unit_heads` | Department Head Appointment | map only |
| 4.40 | `res_company_principal` | Institution Head Appointment | map only |
| 4.50 | `allocate_membership` | Group Member (+ Group Role) | map only |

Pilot sizes (`hgp_dbcy`, 2026-12-15):

| Table | Rows |
|---|---|
| `hr_department` | 48 |
| `org_category` | 33 |
| `org_unit` | 72 |
| `hr_employee` | 324 |
| `employee_life_log` | 355 |
| `wizard_employee_exit` | 94 |
| `hgp_unit_heads` | 14 |
| `res_company_principal` | 1 |
| `allocate_membership` | 237 |
| `hgp_designation` | 49 |
| `hgp_community` | 250 |
| states in use | 8 |

### 8.5 Retention
Migration Map, Issue and Run records stay on the site until the app is removed. They hold ids, reasons and error text, not copies of source records. Dumps live outside the site and are deleted 90 days after the college accepts (INT-012 §8). This is an operations duty, not an app feature.

## 9. Frappe Design
- **App layout.** Under `heims_migrate/`:
  - `engine/`: source connection, step registry, runner, map, issues, reconcile;
  - `steps/`: one module per step, holding its mappers;
  - `defaults/hgp13_india.json`;
  - the DocTypes in module `heims_migrate`;
  - workspace "HiGrade Migration".
- **Mapper contract.** It is carried over from `mig-bk/heims_migrate/mappers/base.py`:
  - `rows`, `key`, `checks` (source-only rules), `transform` (raises `Skip` or `Fail(waits_for)`), `match`, `create`, `update`;
  - `owned_fields`, `sample_fields`, `mapping_version`.
- **Source access.** `psycopg2` (already in the bench environment), using a read-only `REPEATABLE READ` transaction per run that is never committed and reading in id order. The connection password is read with `get_password` on the Source.
- **Jobs.** `frappe.enqueue(queue="long", timeout=4h, job_id=...)`; progress through `frappe.publish_realtime` to the step form. One-run-at-a-time is enforced by checking open Migration Runs under a row lock on the Source.
- **Backup check.** Look for the newest database backup in the site's backup folder and its age. "Take Backup" calls the standard Frappe backup with files.
- **Forms.**
  - Migration Source and Migration Step use standard forms; the buttons are added in their form scripts and call whitelisted methods.
  - The step form shows the entity count table and links to filtered Issue and Map lists.
- **Workspace.** "HiGrade Migration" holds shortcuts to Sources, Steps (list grouped by status), Issues (open exceptions) and Runs.
- **Hooks.** `required_apps = ["heims_core"]`; `after_install` creates the role.
- **Not used.** A custom Desk page, a portal, notifications beyond the realtime progress and the standard Notification Log on job end, and fixtures for business data.

## 10. API Requirements
Whitelisted methods, each checking the role on the server:

| Method | Role |
|---|---|
| `check_source(source)` | Migration Manager |
| `check_step(step)` | Migration Manager |
| `migrate_step(step)` | Migration Manager and System Manager |
| `take_backup(source)` | Migration Manager and System Manager |
| `cancel_run(run)` | Migration Manager |
| `reconcile_step(step)` | Migration Manager |
| `accept_step(step, remarks)` | Migration Manager |
| `close_issue(issue, reason)` | Migration Manager |
| `export_settings(source)` / `import_settings(source, data)` | Migration Manager |

## 11. UX Requirements
Desk only. Shown in `docs/prototypes/migration-desk.html`:
- a Source form with a status indicator and a Check Source button;
- a Step list with the status colour (Not Started grey, Checked blue, Running orange, Migrated purple, Accepted green, Failed red);
- a Step form with buttons in this order: Check, Take Backup, Migrate, Reconcile, Accept, plus counts, the difference highlighted, and links to issues;
- an Issue list filtered to open exceptions of the step.

A button whose conditions are not met is shown disabled, with the reason on hover. The server enforces the same conditions.

**FR-1214 Migration Desk** (added during build, at the Product Owner's request, 2026-12-15). One Desk page, `/app/migration-desk`, ported from the mig-bk "HiGrade Migration" page and reshaped for steps, is the operator's main screen. It calls the same server actions as the forms, and only reads through `heims_migrate.page_api`. Its tabs:
- **Overview**: the source (status, database, read-only account, HiGrade base module, last check, age of the last site backup); the latest run with a progress bar, live between commits, and Cancel; one card per built step with a Checked / Migrated / Accepted stepper, HiGrade rows, migrated rows, open exceptions, and the buttons Check, Migrate, Readiness, Reconcile, Issues and Open; the later steps as chips.
- **Readiness**: the last Check of a step grouped by rule, in three totals: rows the college must fix, rows waiting for an earlier step, and rows that will use a default. Each rule expands to sample HiGrade ids. Export to CSV.
- **Issues**: filter by step, type, status and origin; a Migrate exception can be closed as Accepted Loss with a reason. Export to CSV.
- **Reconciliation**: counts per entity with the difference highlighted, Recount, random samples (HiGrade beside HEIMS), and the Accept box with its remarks.
- **Configuration**: settings (empty means the shipped default, shown as a placeholder), value maps (shipped rows marked "default"), skip rules, Save (stores only what differs from the defaults), Export and Import.

## 12. Notifications
At the end of a run, the operator who started it gets a standard Notification Log entry naming the step and its outcome. No emails.

## 13. Reporting and Analytics
- The step's entity table and the Issue list are the reports. They can be exported through standard report view.
- "Download readiness" gives one Excel file per step: open exceptions and defaults with the HiGrade row identifiers the college needs to correct them.

## 14. Audit and Compliance
- Migration Run records who ran what, when, against which backup, and the outcome.
- Acceptance records who, when and the remark.
- HEIMS records keep their own audit trail (`log_doc_change`, version history), created by the operator's user.
- Each HEIMS record can be traced to its HiGrade row through the Migration Map (BR-1206).

## 15. Security
- The source account must be read-only. Check Source refuses otherwise (FR-1202).
- The password is stored encrypted, never shown, logged or exported. The settings export leaves the connection out.
- Only Migration Manager and System Manager can see migration records. Issue text may contain names from HiGrade, which is personal data, so access stays with these roles.
- No dump, export or log is committed to a repository (INT-012 §8).

## 16. Non-Functional Requirements
- **NFR-1201** Steps 1 to 3 on the pilot finish in under 15 minutes, and step 4 takes under 5 seconds per employee (amended by OQ-1201: ERPNext's `Employee.on_update` clears the whole site cache on every save, about 4 seconds an employee, so step 4 takes about 20 to 25 minutes for 324 staff). All steps together finish overnight, in under 8 hours (SC-1206).
- **NFR-1202** A re-run of steps 1 to 4 on unchanged data finishes in under 5 minutes and writes nothing to HEIMS.
- **NFR-1203** Memory stays flat. Rows are streamed from the source, not loaded whole, apart from small lookup tables.
- **NFR-1204** Messages are plain English, and they name the HiGrade table, id and a recognisable value (code or name) so the college can find the row.

## 17. Edge Cases
- **EC-1201** The source has two top-level companies. Check stops with an Exception (FR-1221).
- **EC-1202** A department's parent is missing or in a cycle. The child waits for the parent, and a cycle is an Exception naming both rows.
- **EC-1203** The same staff member is head of two departments at once. This is allowed, because HEIMS forbids only an overlap for the same department.
- **EC-1204** A HiGrade value is not covered by a value map. Check reports a Default when the map has a fallback, otherwise an Exception.
- **EC-1205** A HEIMS record adopted by its natural key was created by hand before the migration. Re-runs then update only the fields the mapping owns.
- **EC-1206** A mapped HEIMS record was deleted by hand. Reconcile counts it as a difference, and the next Migrate creates it again.
- **EC-1207** An employee has no life-log row. The joining date uses `default_joining_date` (Default).

## 18. Error Conditions
- **ERR-1201** The connection fails, or the account can write. The Source goes Not Ready with the reason.
- **ERR-1202** A required table or column is missing. Check Source lists the differences.
- **ERR-1203** Migrate is refused, with the reason: no recent backup, a dependency not accepted, or another run active.
- **ERR-1204** The worker dies during a run. The run stays Running until Cancel. Running Migrate again is safe.
- **ERR-1205** Accept is refused, with the open exceptions or the difference named.

## 19. Acceptance Criteria
- **AC-1201** Given a Source pointing at a database account with write rights, Check Source marks it Not Ready and no step can run.
- **AC-1202** Given a dump without a column that step 3 reads, Check Source lists that column and the step's Check and Migrate are refused.
- **AC-1203** Running Check on any step writes no record outside `heims_migrate`, before or after earlier steps are migrated.
- **AC-1204** Migrate is refused without a backup from the last hour, while another run is active, and while a dependency is not Accepted.
- **AC-1205** After Migrate, every in-scope source row has exactly one Migration Map row, and the difference is 0.
- **AC-1206** Running Migrate twice on unchanged source data creates no record and changes no `modified` timestamp in HEIMS.
- **AC-1207** Changing one HiGrade value (for example an employee's mobile) and running Migrate again updates only that field on that record.
- **AC-1208** A row that fails a HEIMS rule becomes an Exception with the HEIMS message. The rest of the step loads. Fixing the source and running again closes the Exception.
- **AC-1209** Accept is refused while any Exception is open or the difference is not 0. Once accepted, the next step's Migrate is allowed.
- **AC-1210** On `hgp_dbcy`, steps 1 to 4 reconcile with difference 0. The pilot's 48 departments, 72 organisation units and 324 staff are each accounted for as migrated, skipped or exception.
- **AC-1211** Employees load as Active with the joining date from the life log. The five without a date of birth are Exceptions.
- **AC-1212** Each Unit is created with its Department through `create_unit`, and parents come before children.
- **AC-1213** No email is sent during a Migrate (the Email Queue is unchanged).
- **AC-1214** A user without Migration Manager cannot call any migration method, and a Migration Manager without System Manager cannot Migrate.
- **AC-1215** The settings export contains no connection details. Importing it into another Source reproduces the same overrides.
- **AC-1216** (A1) On `hgp_dbcy`, step 5 loads 16 Academic Years and 16 Academic Terms, difference 0; years 2011-12 to 2018-19 have no terms.
- **AC-1217** (A1) Every term lies inside its year; the 2022-23 year is widened to 2023-06-18 and that is a Default.
- **AC-1218** (A1) Years load Open and terms Planned; a second Migrate changes nothing.
- **AC-1219** (A2) On `hgp_dbcy`, step 6 accounts for 13 programmes, 58 versions, every course code and 1,089 curriculum rows as migrated, skipped or exception, difference 0.
- **AC-1220** (A2) Every Curriculum Course has credits above 0 taken from its Course Credit row for that version.
- **AC-1221** (A2) Course rows sharing a code and name become one Course; differing names get `-2`, `-3` and are listed.
- **AC-1222** (A2) All versions stay Draft after step 6; a second Migrate changes nothing.
- **AC-1223** (A3) On `hgp_dbcy`, step 7 accounts for all 5,716 students as migrated, skipped or exception, difference 0, and every migrated student has exactly one Programme Enrolment.
- **AC-1224** (A3) Every version used by a migrated enrolment is Active; versions that failed HEIMS's approval checks carry those checks as Defaults; versions no student uses stay Draft.
- **AC-1225** (A3) Batch codes follow `<PROGRAMME>-<YEAR>`, with a version suffix only where one programme and year hold two versions; CA batches have Sections A and B, other batches Section A.
- **AC-1226** (A3) Enrolment statuses follow the FR-1265 table; every exit status has an Exit Reason of its category and an exit date.
- **AC-1227** (A3) Students without a roll number get `MIG-<id>` and are listed; brothers and sisters are not loaded as guardians; a second Migrate changes nothing.
- **AC-1228** (A4) On `hgp_dbcy`, step 8 accounts for every regular and course-based group, faculty line, student row and class-teacher row of 2020-21 to 2026-27 as migrated, skipped or exception, difference 0.
- **AC-1229** (A4) Every Course Registration's student has a Term Enrolment in that term, in the Section of their class; CA students are in A or B as in HiGrade.
- **AC-1230** (A4) Every staffed group has exactly one Primary assignment; unstaffed groups are listed; no assignment is refused for workload limits.
- **AC-1231** (A4) No fee is raised by step 8; a second Migrate changes nothing.
- **AC-1232** (A5) Every teacher with an Active assignment in a migrated term has a HEIMS Workload Summary for it. Each difference from HiGrade's report is 0 or explained by step 8's listed causes; unexplained differences are 0 or closed by the Product Owner.
- **AC-1233** (A5) Every past term is Closed and the current term is Teaching. Every past year is Completed. In past terms: activations are Closed, term enrolments Completed with the term's end date, and term courses with all groups staffed are Completed; the others are listed.
- **AC-1234** (A5) Enrolment statuses match `final_outcome` for every student (on DBCY: Active 1,051, Completed 3,598, Discontinued 782, Dismissed 1). Every exit has a HEIMS exit reason of the right category and a HiGrade exit date. No exit date or completion date is today's date unless HiGrade says so.
- **AC-1235** (A5) HiGrade's exited staff are Left with a relieving date and an inactive Faculty Profile, except those teaching in the current term, who are listed. HiGrade-inactive courses are Inactive, departments disabled and versions Retired. A second run of steps 9 and 10 changes nothing.

## 20. Testability Matrix
| FR | AC | Test type |
|---|---|---|
| FR-1202 | AC-1201, AC-1202 | integration against a fixture Postgres database with a read-only and a writer account |
| FR-1205 | AC-1203 | integration (count of non-migration records before and after) |
| FR-1206, FR-1212 | AC-1204, AC-1209 | integration |
| FR-1207, FR-1208, FR-1211 | AC-1205 to AC-1207 | integration on the fixture, then the pilot |
| FR-1209, FR-1210 | AC-1208, AC-1213 | integration |
| FR-1220 to FR-1234 | AC-1210 to AC-1212 | unit tests for transforms; integration on the fixture; pilot run |
| §4 | AC-1214 | integration (permissions) |
| FR-1203 | AC-1215 | unit |

## 21. Migration Impact
This feature is itself the migration. It adds no data change to existing HEIMS sites. A site without `heims_migrate` is not affected.

## 22. Backward Compatibility
Nothing in `heims_core` changes. The archived `mig-bk` app is not installed alongside, so its DocTypes and this app's never meet on one site. Sites that had the old app (such as `hgdbcy.localhost`) are not used for this app.

## 23. Dependencies
- `heims_core` on `develop` (the structure helpers in `heims_structure/units.py`).
- ERPNext Company, Department and Designation; HRMS Employee.
- `psycopg2` in the bench environment (present: 2.9.13).
- A restored `hgp_dbcy` dump (present in the `hg-dev-db` container, port 5000) and a read-only account on it.

## 24. Risks
- **HEIMS validations on staff data.** These include HRMS date checks and the academic-department rule for Faculty Profile, which may produce more exceptions than expected. Mitigation: Check before Migrate, and early readiness exports to the college.
- **Name matching** may adopt a wrong existing record (for example two places with the same name). Mitigation: match within the parent (state, district), and list adopted records in the sample.

## 25. Areas of Concern
- **CONCERN-1201** HEIMS side effects on save: Role Assignments grant roles and User Permissions, Employee on_update syncs permissions, and audit logs are written. They are expected and run normally. Step 4 creates no users, so no permissions are granted to logins yet.
- **CONCERN-1202** `create_unit` is a whitelisted Desk action. If its signature changes in `heims_core`, step 3 breaks. Mitigation: a test in this app calls it directly.
- **CONCERN-1203** Faculty Profile requires an academic department. HiGrade staff who teach from non-academic departments will be exceptions. The college decides per case.

## 26. Open Decisions
- **BD-1** (confirmed by the Product Owner, 2026-12-15) Migrate runs as the operator and therefore needs System Manager as well as Migration Manager. This avoids a special migration user and `ignore_permissions`.
- **BD-2** (confirmed by the Product Owner, 2026-12-15) Steps 1 to 4 load reference values only when used by in-scope records, except divisions, disciplines and degrees, which load in full because they are small.
- **BD-3** (A2, taken as a default while building step 6; confirmed by the Product Owner, 2026-12-15) Rules the spec did not state: a course with no course type in HiGrade (226 on DBCY) loads as Theory, as a Default; the levels of an Annual programme are named "Year n" with expected term type Any (Semester programmes use "Semester n", Odd/Even); a programme with no duration but with semesters gets semesters ÷ 2 years, as a Default (not used on DBCY); a credit pair with zero credits that no curriculum uses is Skipped (42 on DBCY).
- **BD-4** (A4, taken as defaults while running step 8 on the pilot; confirmed by the Product Owner, 2026-12-18)
  - A regular group with no students in HEIMS, whose class has no students that term or year, loads as a course-based group without a section, as a Default, so its faculty and hours are kept.
  - HEIMS names a group `<course>-<code>-<term code>` and the term code (ODD, EVEN) has no year. When the same course meets the same batch in a third year the name clashes, so the group code gets a number (A2, A3…), as a Default (29 groups on DBCY). A heims_core fix (put the year in the name) is proposed separately.
  - Class-coordinator handovers overlap in HiGrade; HEIMS (coordinator type Single/Single) allows no overlap. A coordination that overlaps the same person's next one ends the day before it starts, as a Default; a short one lying inside a longer one of the same person is Skipped (FR-1273, as SR-1204 does for staff groups).
- **BD-5** (A5, taken as defaults while running steps 9 and 10 on the pilot, 2026-12-18; confirmed by the Product Owner, 2026-12-18)
  - Exit reasons (OQ-1240): step 10 uses the exit reasons step 1 already loads from the settings (`exit_reasons`), named after the outcome: Completed, Discontinued, Dismissed, Did not return. The names in OQ-1240 ("Completed programme", "Left of own accord", "Dismissed for misconduct") are HEIMS's demo data and are not on a migrated site; creating them would duplicate step 1's reasons.
  - Exit date in the current year: a student who left during the current year with no leaving date in HiGrade would get the year's end, a date still to come. Step 10 dates the exit at the start of the current term instead, as a Default (33 students on DBCY; 16 of them have a term enrolment in the current term, which HEIMS withdraws).
  - Shared courses (OQ-1244): step 6 loads duplicate HiGrade courses into one HEIMS course (83 on DBCY). A HEIMS course becomes Inactive only when every HiGrade course loaded into it is inactive; otherwise it stays Active (53 courses on DBCY).
  - Step 9 lists a teacher whose lines all loaded Ended, or were not loaded, as Skipped ("no assignment counts in HEIMS") rather than making a 0-hour summary; HEIMS itself made 4 such summaries during step 8.
- **OQ-1201** (resolved by the Product Owner, 2026-12-15) NFR-1201 could not be met for step 4 without changing ERPNext's behaviour, which this app must not patch. Decision: restate NFR-1201 as "steps 1 to 3 under 15 minutes; step 4 under 5 seconds per employee", and keep the overnight target for all steps (SC-1206).
- **OQ-1202** (A1, resolved 2026-12-15: recommendation accepted) Load the 2020-2021 "jan-feb" session as a term of type Other? Recommended: yes. It overlaps the Even term, but 58,300 HiGrade attendance days point at it, and a later attendance step would have nowhere to put them.
- **OQ-1203** (A1, resolved 2026-12-15: recommendation accepted) A term that runs past its year: widen the year (recommended, FR-1242), trim the term to the year, or make it an Exception?
- **OQ-1204** (A1, resolved 2026-12-15: recommendation accepted) Year codes in the HEIMS form `2026-27` and term names "Odd Semester 2026" (recommended, matches HEIMS templates and the demo), or keep HiGrade's `2026-2027` and "ODD"?
- **OQ-1205** (A1, resolved 2026-12-15: recommendation accepted) Load every year Open and every term Planned now, and set the real statuses in step 10 (recommended, BR-1211), or set final statuses in step 5? Final statuses now would close past terms, and HEIMS then refuses to change them when later steps load history.
- **OQ-1206** (A2, resolved 2026-12-15) Step 6 creates one Credit Scheme, because HiGrade has none, and uses it everywhere (FR-1249). The HEIMS India pack is not needed.
- **OQ-1207** (A2, resolved 2026-12-15) Course type and course category are different: HEIMS Course Categories come from HiGrade's course categories, one each (FR-1249); course type is not loaded.
- **OQ-1208** (A2, resolved 2026-12-15: recommendation accepted) BR-1218 makes a course with neither hours nor credits an Exception. HEIMS accepts a course with no hours, and the Product Owner asked to bring every record. Recommended: load it with no hours as a Default (149 courses on DBCY, mostly unused add-ons); it can still not enter a curriculum without credits.
- **OQ-1209** (A2, resolved 2026-12-15: recommendation accepted) Load all 2,158 courses, including the 568 never linked to any version (recommended: yes, per "bring all records"), or only courses used by a version?
- **OQ-1210** (A2, resolved 2026-12-15: recommendation accepted) Activate versions in step 10 (recommended: HEIMS approval needs the Principal's role and version checks that 27 curriculum-less versions cannot pass; those stay Draft and are listed), or approve and activate at the end of step 6? Step 7 will confirm whether batches and enrolments need an Active version; if they do, this comes back as a question then.
- **OQ-1211** (A2, resolved 2026-12-15: recommendation accepted) Skip HiGrade programme structure (minimum/maximum credits per category, 346 rows on 31 versions) in this step (recommended: HEIMS checks it at approval and it would block activation of versions whose HiGrade data does not add up; the college can enter it in HEIMS), or load it?
- **OQ-1212** (A2, resolved 2026-12-15: recommendation accepted) Programme Offerings only for versions in `batch_programme_version` (recommended, FR-1257; 21 versions on DBCY), or one per version?
- **OQ-1213** (A2, resolved 2026-12-15: recommendation accepted; setting `minimum_credits_fallback`) The four research versions (M.Phil. Computer Science v1 and v2, Ph.D. Computer Science v1 and v2) have no credit score, no curriculum, and no sibling version with credits; HEIMS refuses a credit-based version without minimum credits. 11 students use them. Recommended: a setting "minimum credits for a version without credits" (default 1), used as a Default, so the versions and their students can load; the college corrects the figure in HEIMS.
- **OQ-1214** (A2, resolved 2026-12-15: recommendation accepted) Ph.D. Management Studies V1 has no start year, and its programme no established year (2 students). Recommended: use the year the HiGrade row was created, as a Default.
- **OQ-1215** (A2, resolved 2026-12-15: recommendation accepted; the 96 closed as Accepted Loss, the 8 zero-credit rows left open for the college) 96 HiGrade "courses" are committees, clubs and associations (Admission Committee, Alumni, Anti-Drug Club…) with no department; none is in a curriculum, a credit table, a yearly offering or a student record. Recommended: close them as Accepted Loss ("Committee or club entered as a course; not academic"). Seven curriculum rows and one credit row have zero credits in HiGrade (for example MA v5-2023 English-IV and Tamil-II, which students take): recommended "college must fix" — the college enters the credits in HiGrade and step 6 is re-run; any it cannot fix are then closed as Accepted Loss.
- **OQ-1216** (A3, resolved 2026-12-15: recommendation accepted) Batches need Active versions, and only 8 of 58 versions pass HEIMS's approval checks. Activate every version students use, moving those that fail the checks through the version's controller and listing each failed check as a Default (recommended, FR-1258), or load only students of the 8 versions that pass (students of the other versions become exceptions), or first ask for a `heims_core` change that lets a migrated batch use a Draft version? Consequence of the recommendation: an Active version's levels and curriculum are frozen, so a later HiGrade curriculum change for it cannot be loaded by step 6 and appears as an exception; HEIMS's "duplicate to revise" is the way to change it.
- **OQ-1217** (A3, resolved 2026-12-15: recommendation accepted) HEIMS has no field for the university register number, reservation category, religion, Aadhaar, EMIS/UMIS/ABC ids, blood group or mother tongue. Recommended: leave them out of step 7 and raise one `heims_core` intent for the student identity fields the colleges need (the register number first); this app loads them once the fields exist. Adding custom fields from this app is not recommended: the migration would then own part of the student model.
- **OQ-1218** (A3, resolved 2026-12-15: recommendation accepted) Load brothers and sisters (3,502 rows)? Recommended: no; HEIMS guardians are Father, Mother or Guardian, and siblings are not guardians.
- **OQ-1219** (A3, resolved 2026-12-15: recommendation accepted) 100 students whose last history row is "inprogress" in a past year, and 74 whose last row is "completed" before the final year: Discontinued with exit reason "Did not return", listed as Defaults (recommended), or Exceptions for the college?
- **OQ-1220** (A3, resolved 2026-12-15: recommendation accepted) Roll numbers that collide after upper-casing (4 pairs): give the second a `-2` suffix as a Default (recommended, cooked values), or make it an Exception?
- **OQ-1221** (A3, resolved 2026-12-15: recommendation accepted) Load every batch Active and let step 10 mark finished batches Completed (recommended, BR-1211), or set Completed now for batches with no current student?
- **OQ-1222** (A3, resolved 2026-12-15: recommendation accepted) A student with no version (1,942 on DBCY, mostly before 2020) gets the version of their programme that started most recently on or before their batch year (recommended), instead of BR-1213's "exactly one covering version, else Exception"?
- **OQ-1223** (A3, resolved 2026-12-15: recommendation accepted) Skip the 284 records with no programme, no batch, no roll number and no history, registered or not (recommended: there is nothing to enrol them in), instead of BR-1214's Exception for the registered ones?
- **OQ-1224** (A3, resolved 2026-12-15: recommendation accepted) Missing date of birth: 1 June of (intake year − 18), as a Default (recommended; HEIMS requires a date and checks the minimum age). Missing gender (1 student): an Exception for the college, because it cannot be derived (recommended)?
- **OQ-1225** (A3, resolved 2026-12-15: recommendation accepted, applied in MRUN-00026; setting `default_credits`) Apply cooked values to step 6's 8 zero-credit rows, now closed as Accepted Loss: credits from the same course in another version, else the course's hours ÷ hours per credit, else the setting "default credits" (2), as a Default; then re-migrate step 6 (recommended). The 96 committees and clubs stay out: they are not courses.
- **OQ-1226** (A4, resolved 2026-12-17: recommendation accepted) Step 7 loaded enrolments with their final statuses, and HEIMS records term history only for an Active enrolment (3,598 are Completed, which can never return to Active). Recommended: load every enrolment Active (FR-1266) and set final statuses in step 10. On the pilot, restore the backup taken just before step 7 (`20261215_175211`, taken after step 6 was accepted again) and migrate step 7 again (about 4 hours). Alternatives: keep step 7 as loaded and load term history only for the 1,051 Active students (history of everyone else is lost); or change statuses outside HEIMS's API (not recommended). *Carried out 2026-12-17 differently:* that backup was deleted by Frappe's 24-hour backup cleanup before it was restored. The Product Owner chose instead to delete the 4,381 non-Active enrolments (with their Student Curriculum lines and map rows) and migrate step 7 again; students, batches, sections and version activations stayed as accepted. The state before the reset is kept in `restore-points/20261217_100417`.
- **OQ-1227** (A4, resolved 2026-12-17: recommendation accepted) Load the full teaching history, 2020-21 to 2026-27, including about 162,000 Course Registrations (recommended, INT-012 goal 4)? A registration costs HEIMS work (group strength, curriculum line), so the first two semesters will be timed; if the projected time is beyond an overnight run, this comes back with options before the rest runs.
- **OQ-1228** (A4, resolved 2026-12-17: recommendation accepted) Leave terms at Teaching in step 8 and close past terms in step 10 (recommended: HEIMS refuses changes to a closed term, and step 10 needs them open to complete courses and set final statuses in order)?
- **OQ-1229** (A4, resolved 2026-12-17: recommendation accepted) Repeated HiGrade offerings (81 pairs) become one Term Course, and twin groups for the same term, course and class become one Teaching Group, the extras listed (recommended)?
- **OQ-1230** (A4, resolved 2026-12-17: recommendation accepted) A Single group with several teachers becomes Split, with hours scaled to the group's and the first primary as Primary (recommended, cooked values), or an Exception?
- **OQ-1231** (A4, resolved 2026-12-17: recommendation accepted) The 861 unstaffed groups load without a teacher and are listed (recommended, BR-1220)?
- **OQ-1232** (A4, resolved 2026-12-17: recommendation accepted) A course a batch takes that is not in its version's curriculum (common for students given a cooked version): offer it without that batch's audience row and register the students anyway, listed as a Default (recommended); or turn on "allow additional courses" in the college's Academic Settings?
- **OQ-1233** (A4, resolved 2026-12-17: recommendation accepted) Inactive student rows in a group (5,799): Course Registration Dropped, reason "Inactive in HiGrade" (recommended), or not loaded?
- **OQ-1234** (A4, resolved 2026-12-17: recommendation accepted, step 6 follow-up) HEIMS cannot offer a course with no hours (31 courses on DBCY). Give a course with neither hours nor credits lecture hours of "default credits" × "hours per credit" (30), as a Default, and re-run step 6 (recommended)?
- **OQ-1235** (A4, resolved 2026-12-17: recommendation accepted) Refuse to run step 8 while HEIMS would bill late term enrolments (recommended), so the migration never raises fees?
- **Step 10 finding (for its spec):** HiGrade's exit data cannot decide "former staff" on its own: 23 of the 64 staff teaching in 2026-2027 have an exit-wizard row with no exit date, and 4 marked "resigned" still teach this year. Step 10 will need a rule that uses this year's allocations.
- **OQ-1236** (A5, resolved 2026-12-18: recommendation accepted) Results are not migrated yet. Complete past term courses with outcome **Attempted**: curriculum lines are marked attempted and no credits are earned, so nothing is invented. A later Results step, from a new intent, would carry HiGrade's PASS, RA and AAA per course and session, and earn credits from them (recommended). The alternative is to complete with outcome Completed and award every student the course's credits now, which credits students who failed.
- **OQ-1237** (A5, resolved 2026-12-18: recommendation accepted) HEIMS cannot run or complete a term course whose groups include an unstaffed one (838 groups). Leave such term courses Planned, listed as "unstaffed in HiGrade", and let the activation complete their registrations (recommended)? The alternative is to cancel their unstaffed groups, which would drop their registrations.
- **OQ-1238** (A5, resolved 2026-12-18: recommendation accepted) HEIMS stamps today's date when it completes a term enrolment. Correct it afterwards to the term's end date, by saving the term enrolment with HEIMS's system flag (recommended), or leave today's date?
- **OQ-1239** (A5, resolved 2026-12-18: recommendation accepted) Treat a term as past when it ended before the day step 10 runs: 2026-27 ODD closes, and 2026-27 EVEN stays Teaching (recommended)? The alternative is to keep the whole current year open.
- **OQ-1240** (A5, resolved 2026-12-18: recommendation accepted) Map exits to HEIMS exit reasons:
  - Completed → "Completed programme";
  - discontinued → "Left of own accord";
  - dismissed → "Dismissed for misconduct";
  - absent, and stale or early-finished rows → a new reason "Did not return" (category Discontinued), created by the migration.

  HiGrade's 221 free-text reasons stay in the remarks (recommended)?
- **OQ-1241** (A5, resolved 2026-12-18: recommendation accepted) Former staff = HiGrade's `exit_staff` (230). Relieving date = their latest life-log end date, else `former_staff_end_date` as a Default. Keep anyone with an Active assignment in the current term Active, and list them (recommended)?
- **OQ-1242** (A5, resolved 2026-12-18: recommendation accepted) Step 9 compares with HiGrade's report rule: all line statuses, regular and course-based classes, by term. It leaves summaries Draft for the college to review and approve (recommended)?
- **OQ-1243** (A5, resolved 2026-12-18: recommendation accepted) Move years with no terms (2011-12 to 2019-20) to Completed, so that only the current year is open (recommended)?
- **OQ-1244** (A5, resolved 2026-12-18: recommendation accepted) A course is inactive when HiGrade's `active` is false (207), ignoring the second flag `active_course` (recommended)?
- **OQ-1245** (A5, resolved 2026-12-18: recommendation accepted) A batch moves to Completed when none of its enrolments is Active or On Leave after step 10 (recommended)?

## 27. Out of Scope
Steps 5 to 10 (later versions of this spec), user accounts, and everything in INT-012 §10.

## 28. Definition of Done
- AC-1201 to AC-1215 pass: automated tests on the fixture, and a pilot run on the site `dbcy.localhost` (chosen by the Product Owner; backed up before each Migrate) with the reconciliation of steps 1 to 4 at difference 0 and accepted.
- Test evidence written, ruff clean, docs updated in the same change as the code.

## 29. Traceability Matrix
| Intent | BR | FR | Data | UI | AC | Test |
|---|---|---|---|---|---|---|
| Outcome 1 | BR-1202, BR-1208 | FR-1201, FR-1203 | Migration Source | Source form | AC-1215 | TC-1215 |
| Outcome 2 | BR-1226 | FR-1204 to FR-1206 | Migration Step, Run | Step form | AC-1203, AC-1204 | TC-1203, TC-1204 |
| Outcome 3 | BR-1206, BR-1228 | FR-1207, FR-1208, FR-1211 | Migration Map | Step form | AC-1205 to AC-1207 | TC-1205 to TC-1207 |
| BR-1205 | BR-1211 | FR-1209, FR-1210 | Migration Issue | Issue list | AC-1208, AC-1213 | TC-1208, TC-1213 |
| Outcome 5 | BR-1227 | FR-1212 | Migration Step | Accept | AC-1209 | TC-1209 |
| Outcome 4 | BR-1209, BR-1212, BR-1220 | FR-1220 to FR-1234 | Map | Step form | AC-1210 to AC-1212 | TC-1210 to TC-1212 |
| Security | BR-1204 | FR-1202, §4 | Source | — | AC-1201, AC-1202, AC-1214 | TC-1201, TC-1202, TC-1214 |
