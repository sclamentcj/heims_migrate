-- Fixture-only accounts for hgp13_mini (TASK-1213): hgmini_ro can only read, hgmini_rw can change every table.
-- The password is passed in, never stored: psql -v pw="$HEIMS_MIGRATE_PG_PASSWORD" (docs/test-plan.md, "Fixture").
select format('create role %I login', r) from unnest(array['hgmini_ro', 'hgmini_rw']) r
	where not exists (select 1 from pg_roles where rolname = r) \gexec
alter role hgmini_ro with login password :'pw';
alter role hgmini_rw with login password :'pw';
revoke all on all tables in schema public from hgmini_ro, hgmini_rw;
grant connect on database hgp13_mini to hgmini_ro, hgmini_rw;
grant usage on schema public to hgmini_ro, hgmini_rw;
grant select on all tables in schema public to hgmini_ro;
grant select, insert, update, delete on all tables in schema public to hgmini_rw;
