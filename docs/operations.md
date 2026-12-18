# Operations: HiGrade Migration (heims_migrate)

## Metadata
- Module: `heims_migrate` (INT-012, SPEC-012). Owner: the implementation team running college migrations.
- Environment: one college's HEIMS site, with the college's HiGrade (Odoo 13) database restored into Postgres.
- Proven on: `dbcy.localhost` with `hgp_dbcy`, steps 0 to 4 (2026-12-15, `docs/test-evidence.md`).

## Before a college starts
1. **HEIMS site ready.** erpnext, hrms, payments and heims_core installed, HEIMS setup done for the Institution (the Company), and the Faculty Workload entitlement on. Then:
   `bench --site <site> install-app heims_migrate`
2. **Operator roles.** Give the operator *Migration Manager*. Whoever presses Migrate or Take Backup also needs *System Manager* (BD-1).
3. **HiGrade database.** Restore the college's dump into the Postgres container, then create a read-only account for it. The migration refuses an account that can write.
   ```sql
   CREATE ROLE <reader> LOGIN PASSWORD '<generated>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
   ALTER ROLE <reader> SET default_transaction_read_only = on;
   GRANT CONNECT ON DATABASE <db> TO <reader>;
   GRANT USAGE ON SCHEMA public TO <reader>;
   GRANT SELECT ON ALL TABLES IN SCHEMA public TO <reader>;
   ```
   Type the password straight into the Source form; do not put it in chat, tickets or files.
4. **Migration Source.** On the Migration Desk (`/app/migration-desk`), menu → New College Source: college code (letters and digits, for example `DBCY`), host, port, database, the reader account and its password. Saving creates steps 0 to 10.
5. **Settings.** Configuration tab: campus code and name, and any value map the college needs. To reuse another college's settings, Export there and Import here (the file never holds connection details).

## Running the steps
Work from the **Migration Desk**. For each step, in order:
1. **Check Source** (header button) until the source shows *Ready*; then Accept step 0.
2. **Check** the step. Read the *Readiness* tab:
   - *Rows the college must fix*: send the export to the college; they correct HiGrade, you take a new dump and Check again.
   - *Rows waiting for an earlier step*: these load once that step is migrated; ignore them until then.
   - *Rows that will use a default*: confirm the defaults with the college, or change the value maps.
3. **Take Backup** (needed: one from the last hour), then **Migrate**. You can leave the page; a notification arrives at the end.
4. **Reconciliation** tab: the difference must be 0 in every entity. Look at a few samples.
5. **Issues** tab: for each open exception, either the college fixes HiGrade and you Migrate again (the row loads and its issue closes itself), or you close it as *Accepted Loss* with a reason the college can act on. To close many with one reason, tick them (or tick the header box to select all shown) and use **Accept loss for selected**; filter by step and type first so only the rows you mean are shown.
6. **Accept** the step. This opens the steps that depend on it.

Running a step again is always safe: unchanged rows are left alone and nothing is duplicated.

## Expected Baseline (pilot, 324 staff)
| Step | First Migrate | Re-run |
|---|---|---|
| 1 Reference lists (1,158 rows) | under 1 minute | under 30 s |
| 2 Institution | under 10 s | under 10 s |
| 3 Structure (133 rows) | under 1 minute | under 10 s |
| 4 Staff (791 rows, 324 employees) | about 15 minutes | under 1 minute |

Step 4 is slow by design of ERPNext: every Employee save clears the whole site cache (about 4 seconds per employee). Budget about 5 seconds per employee (NFR-1201 as amended by OQ-1201). Progress on the Desk moves every 25 rows.

## Failure Symptoms and Diagnosis
| Symptom | Likely cause | What to do |
|---|---|---|
| Source *Not Ready*: "Cannot connect" | Wrong host, port, database or password; container stopped. | Fix the Source and Check Source again. |
| Source *Not Ready*: "Refused: the account can change … table(s)" | The Source uses a writer account. | Create the read-only account (above). |
| Source *Not Ready*: "Missing in the source: …" | The dump is from another HiGrade version or is incomplete. | Get a full dump of HiGrade 13; report the missing names to the team. |
| Migrate disabled: "Take a backup first" | No site backup in the last hour. | Take Backup; wait for "Backup finished". |
| Migrate disabled: "Run … is still in progress" | Another run is active on the site. | Wait, or Cancel it from the Overview. |
| Run stays at *Running* with no progress for more than 10 minutes | The worker stopped, or the long queue has no worker. | Check that the bench worker for the `long` queue is running; Cancel the run and Migrate again. |
| Run *Failed* | An error outside a single row (see the run's error). | Open the run, read the last error line, fix, Migrate again. |
| Many exceptions "is not migrated yet" | An earlier step is not migrated, or its rows failed. | Migrate the earlier step, or fix its exceptions first. |

## Recovery Procedure
- **A step loaded wrong data:** fix the value map or the HiGrade data, and Migrate the step again: changed rows are updated in place.
- **A run was cancelled or failed half-way:** Migrate again. Committed rows are recognised; the rest load.
- **The site must go back:** restore the backup the run names (`Migration Run` → backup file):
  `bench --site <site> restore sites/<site>/private/backups/<file>-database.sql.gz`
- **Keep restore points out of the backups folder.** Every new Frappe backup deletes the site's backups older than
  24 hours (`keep_backups_for_hours`). Before a step whose backup you may need later (step 7 or 8 above all), copy its
  backup to `sites/<site>/private/restore-points/`. On the pilot, the backup taken before step 7 was lost this way
  (2026-12-17).
- **Enrolments loaded with final statuses (pilot only, before A4):** HEIMS never lets a Completed enrolment return to
  Active, so these enrolments were deleted, along with their Student Curriculum lines and map rows, and step 7 was
  migrated again (OQ-1226, Product Owner 2026-12-17). Colleges migrated after A4 never need this.
- **Running a step from a shell:** the worker must be running (`bench start`, or `bench worker` with both Redis
  servers). Frappe refuses new jobs on a queue that already holds 700 or more.

## Background Job Monitoring
Runs are background jobs on the `long` queue (`heims_migrate.engine.runner.execute`). The *Migration Run* list shows each run's status, rows done, summary and error.

## Security
- The HiGrade database is read through a read-only account only.
- Passwords live only in the Source's password field (encrypted by Frappe). Settings exports never include connection details.
- No email is sent during a Migrate.

## After cut-over
When every step is accepted and the college has signed off, `heims_migrate` can be uninstalled. Migrated HEIMS records stay valid; only the migration's own records (sources, steps, runs, issues, map) are removed.
