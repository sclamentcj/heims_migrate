-- A tiny HiGrade 13 database for heims_migrate tests (TASK-1213). Generated: the tables and columns every built
-- step reads (`registry.layout()`), typed as in HiGrade 13, with invented rows for steps 1 to 4. Never put client
-- data here. Deliberate defects (docs/test-plan.md): employee #4 has no date of birth, departments #2 and #6 share
-- the code MPHY, unit head #6 overlaps #1, departments #7 and #8 are each other's parent, district #3 has no state.
-- Load: docs/test-plan.md, "Fixture". Tables of steps 5 to 10 are present and empty.

drop table if exists academic_batch, academic_bound_class_student, academic_class, academic_class_staff_course_allocation_rel, academic_class_teacher, academic_course, academic_credits_version, academic_credits_version_academic_programme_version_rel, academic_degree, academic_discipline, academic_division, academic_program_level, academic_programme, academic_programme_curriculum, academic_programme_version, academic_sub_division, academic_term, academic_term_conf, academic_year, academic_year_term, admission_board_study_list, allocate_membership, batch_programme_version, course_allocation_line, employee_life_log, hgp_academic_course_category, hgp_community, hgp_designation, hgp_occupation, hgp_relation, hgp_student, hgp_unit_heads, hr_department, hr_employee, hr_job, ir_module_module, management_type, org_category, org_unit, programme_sanctioned_strength, res_company, res_company_principal, res_country, res_country_state, res_district, res_family, res_partner, res_partner_category, res_partner_life_log, res_place, res_post, res_taluk, staff_course_allocation, wizard_employee_exit cascade;

create table academic_batch (id serial primary key, name varchar, academic_year_id integer);
create table academic_bound_class_student (id serial primary key, student_id integer, active_class_id integer, student_status varchar);
create table academic_class (id serial primary key, acronym varchar, name varchar, programme_id integer, year varchar);
create table academic_class_staff_course_allocation_rel (staff_course_allocation_id integer, academic_class_id integer);
create table academic_class_teacher (id serial primary key, staff_id integer, academic_class_id integer, start_date date, end_date date, status varchar, academic_year_id integer);
create table academic_course (id serial primary key, course_code varchar, name varchar, department_id integer, course_type varchar, course_category_id integer, enrollment_method varchar, lecture_hrs integer, tutorial_hrs integer, practical_hrs integer, credit_count integer, start_year varchar, end_year varchar, active boolean);
create table academic_credits_version (id serial primary key, course_id integer, credits float8);
create table academic_credits_version_academic_programme_version_rel (academic_credits_version_id integer, academic_programme_version_id integer);
create table academic_degree (id serial primary key, name varchar, acronym varchar, level varchar, programme_level varchar);
create table academic_discipline (id serial primary key, name varchar, division_id integer);
create table academic_division (id serial primary key, name varchar);
create table academic_program_level (id serial primary key, name varchar, code varchar);
create table academic_programme (id serial primary key, name varchar, acronym varchar, department_id integer, degree_id integer, duration integer, duration_type varchar, no_of_semester integer, established_year varchar, term_unit varchar, active boolean);
create table academic_programme_curriculum (id serial primary key, programme_version_id integer, course_id integer, semester_from varchar, semester_to varchar, paper_no integer, course_category_id integer);
create table academic_programme_version (id serial primary key, programme_id integer, programme_version varchar, start_date varchar, credit_score integer, active boolean, create_date timestamp);
create table academic_sub_division (id serial primary key, name varchar, division_id integer);
create table academic_term (id serial primary key, course_id integer, year_term_id integer);
create table academic_term_conf (id serial primary key, name varchar);
create table academic_year (id serial primary key, start_date date, name varchar, end_date date, active boolean);
create table academic_year_term (id serial primary key, name varchar, code varchar, term_type varchar, start_date date, end_date date, academic_year_id integer, term_conf_id integer);
create table admission_board_study_list (id serial primary key, name varchar);
create table allocate_membership (id serial primary key, employee_id integer, org_unit_id integer, tag_id integer, from_date date, to_date date);
create table batch_programme_version (id serial primary key, programme_version_id integer);
create table course_allocation_line (id serial primary key, staff_id integer, allocation_id integer, hrs integer, is_primary boolean, status varchar, start_date date, end_date date);
create table employee_life_log (id serial primary key, employee_id integer, deignation_id integer, start_date date, end_date date);
create table hgp_academic_course_category (id serial primary key, name varchar, code varchar);
create table hgp_community (id serial primary key, name varchar);
create table hgp_designation (id serial primary key, name varchar);
create table hgp_occupation (id serial primary key, name varchar);
create table hgp_relation (id serial primary key, name varchar, acronym varchar);
create table hgp_student (id serial primary key, partner_id integer, board_of_examination_id integer, state varchar, programme_id integer, programme_version_id integer, batch_id integer, roll_nb varchar, admission_nb varchar, admission_date date, date_of_leaving date, personal_mail varchar);
create table hgp_unit_heads (id serial primary key, unit_head_id integer, start_date date, end_date date, department_id integer);
create table hr_department (id serial primary key, name varchar, acronym varchar, parent_id integer, category_id integer, is_academic_department boolean, established_year varchar, active boolean);
create table hr_employee (id serial primary key, state_id integer, res_state_id integer, district_id integer, res_district_id integer, taluk_id integer, res_taluk_id integer, place_id integer, res_place_id integer, community_id integer, job_id integer, job_title varchar, name varchar, last_name varchar, middle_name varchar, gender varchar, birthday date, department_id integer, active boolean, staff_status varchar, work_email varchar, mobile_phone varchar, acronym varchar, is_teaching_staff boolean, staff_job_type varchar, job_type varchar, exit_staff boolean);
create table hr_job (id serial primary key, name varchar);
create table ir_module_module (id serial primary key, name varchar, latest_version varchar, state varchar);
create table management_type (id serial primary key, name varchar);
create table org_category (id serial primary key, name varchar, code varchar, level varchar, nature varchar);
create table org_unit (id serial primary key, name varchar, code varchar, parent_id integer, category_id integer, dept_id integer);
create table programme_sanctioned_strength (id serial primary key, san_strength integer, academic_year_id integer, programme_id integer);
create table res_company (id serial primary key, name varchar, parent_id integer, institute_code varchar, establishment_year varchar, college_nature varchar, management_type_id integer, is_evening_college_insti boolean, is_college_running_diploma boolean);
create table res_company_principal (id serial primary key, staff_id integer, start_date date, end_date date);
create table res_country (id serial primary key, name varchar);
create table res_country_state (id serial primary key, name varchar, country_id integer);
create table res_district (id serial primary key, name varchar, state_id integer);
create table res_family (id serial primary key, student_id integer, relation_id integer, name varchar, mobile varchar, email varchar, occupation_id integer);
create table res_partner (id serial primary key, state_id integer, res_state_id integer, district_id integer, res_district_id integer, taluk_id integer, res_taluk_id integer, place_id integer, res_place_id integer, community_id integer, name varchar, last_name varchar, regional_first_name varchar, regional_last_name varchar, gender varchar, birthday date, mobile varchar, email varchar, nationality_id integer, street varchar, street2 varchar, zip varchar, country_id integer, res_street varchar, res_street2 varchar, res_zip varchar, res_country_id integer);
create table res_partner_category (id serial primary key, name varchar, active boolean);
create table res_partner_life_log (id serial primary key, student_id integer, admitted_academic_year_id integer, academic_class_id integer, status varchar, exit_reason text);
create table res_place (id serial primary key, name varchar, post_office_id integer);
create table res_post (id serial primary key, taluk_id integer);
create table res_taluk (id serial primary key, name varchar, district_id integer);
create table staff_course_allocation (id serial primary key, cls_type varchar, term_id integer, year_term_id integer, course_id integer, hrs integer, workload_type varchar, start_date date, end_date date);
create table wizard_employee_exit (id serial primary key, employee_id integer, exit_date date);

insert into ir_module_module (name, latest_version, state) values
	('hgp_base', '13.0.1.0.0', 'installed'),
	('hgp_student', '13.0.1.0.0', 'installed'),
	('hgp_fees', '13.0.1.0.0', 'uninstalled');
insert into res_country (id, name) values
	(1, 'Miniland');
insert into res_country_state (id, name, country_id) values
	(1, 'Mini State', 1),
	(2, 'Other Mini State', 1);
insert into res_district (id, name, state_id) values
	(1, 'Mini District', 1),
	(2, 'Far District', 2),
	(3, 'Lost District', null);
insert into res_taluk (id, name, district_id) values
	(1, 'Mini Taluk', 1),
	(2, 'Far Taluk', 2);
insert into res_post (id, taluk_id) values
	(1, 1),
	(2, 2);
insert into res_place (id, name, post_office_id) values
	(1, 'Mini Town', 1),
	(2, 'Far Village', 2);
insert into hgp_community (id, name) values
	(1, 'Mini Community A'),
	(2, 'Mini Community B');
insert into hgp_designation (id, name) values
	(1, 'Mini Assistant Professor'),
	(2, 'Mini Associate Professor'),
	(3, 'Mini Clerk');
insert into hr_job (id, name) values
	(1, 'Mini Assistant Professor'),
	(2, 'Mini Associate Professor'),
	(3, 'Mini Clerk'),
	(4, 'Mini Principal');
insert into academic_division (id, name) values
	(1, 'Mini Sciences'),
	(2, 'Mini Humanities');
insert into academic_sub_division (id, name, division_id) values
	(1, 'Mini Physical Sciences', 1),
	(2, 'Mini Languages', 2);
insert into academic_discipline (id, name, division_id) values
	(1, 'Mini Physics', 1),
	(2, 'Mini Chemistry', 1),
	(3, 'Mini English', 2);
insert into academic_program_level (id, name, code) values
	(1, 'Mini Undergraduate', 'UG'),
	(2, 'Mini Postgraduate', 'PG');
insert into academic_degree (id, name, acronym, level, programme_level) values
	(1, 'Mini Bachelor of Science', 'MBSC', 'ug', 1),
	(2, 'Mini Master of Science', 'MMSC', 'pg', 2);
insert into admission_board_study_list (id, name) values
	(1, 'Mini State Board'),
	(2, 'Mini Central Board');
insert into res_partner (id, state_id, district_id, taluk_id, place_id, community_id) values
	(1, 1, 1, 1, 1, 1),
	(2, 2, 2, 2, 2, 2),
	(3, 1, 3, null, null, null);
insert into hgp_student (id, partner_id, board_of_examination_id) values
	(1, 1, 1),
	(2, 2, 2),
	(3, 3, null);
insert into management_type (id, name) values
	(1, 'UnAided'),
	(2, 'Aided');
insert into res_company (id, name, parent_id, institute_code, establishment_year, college_nature, management_type_id, is_evening_college_insti, is_college_running_diploma) values
	(1, 'Mini Arts and Science College', null, 'MINIAS', '1998', 'coed', 1, false, false);
insert into org_category (id, name, code, level, nature) values
	(1, 'Mini Faculty', 'MFAC', 'unit', 'faculty'),
	(2, 'Mini Department', 'MDEP', 'unit', 'department'),
	(3, 'Mini Office', 'MOFF', 'unit', 'office'),
	(4, 'Mini Committee', 'MCOM', 'group', 'committee'),
	(5, 'Mini Club', 'MCLB', 'group', 'clubs'),
	(6, 'Mini Unused', 'MUNU', 'group', 'association');
insert into hr_department (id, name, acronym, parent_id, category_id, is_academic_department, established_year, active) values
	(1, 'Mini Faculty of Science', 'MFS', null, 1, true, '1998', true),
	(2, 'Mini Physics', 'MPHY', 1, 2, true, '1999', true),
	(3, 'Mini Chemistry', 'M-CHEM', 1, 2, true, null, true),
	(4, 'Mini Accounts Section', null, 5, null, false, null, true),
	(5, 'Mini Office', 'MOFFICE', null, 3, false, null, false),
	(6, 'Mini Applied Physics', 'MPHY', 1, 2, true, null, true),
	(7, 'Mini Loop A', 'MLA', 8, 2, true, null, true),
	(8, 'Mini Loop B', 'MLB', 7, 2, true, null, true);
insert into org_unit (id, name, code, parent_id, category_id, dept_id) values
	(1, 'Mini Committees', 'MCOMS', null, 4, null),
	(2, 'Mini Anti-Ragging Committee', 'MARC', 1, 4, null),
	(3, 'Mini Science Club', 'MSCI CLUB', null, 5, 2),
	(4, 'MINI SCIENCE CLUB', null, null, 5, null);
insert into hr_employee (id, name, middle_name, last_name, acronym, gender, birthday, department_id, job_id, job_title, active, staff_status, work_email, mobile_phone, is_teaching_staff, staff_job_type, job_type, state_id, district_id, community_id) values
	(1, 'Mini Asha', null, 'Principal', 'MA', 'female', '1970-03-12', 1, 4, 'Mini Principal', true, 'active', 'asha@mini.example', '9000000001', true, 'teaching', 'FT', 1, 1, 1),
	(2, 'Mini Bala', 'K', 'Physicist', 'MB', 'male', '1980-07-01', 2, 1, 'Mini Assistant Professor', true, 'active', 'bala@mini.example', null, true, 'teaching', 'FT', 1, 1, 2),
	(3, 'Mini Chitra', null, 'Chemist', 'MC', 'female', '1985-11-20', 3, 1, 'Mini Assistant Professor', true, 'active', 'not-an-email', null, true, 'teaching', 'FT', 2, 2, null),
	(4, 'Mini Dev', null, 'Clerk', 'MD', 'male', null, 4, 3, 'Mini Clerk', true, 'active', null, null, false, 'non_teaching', null, 1, 3, null),
	(5, 'Mini Esther', null, 'Former', 'ME', 'female', '1975-01-05', 2, 2, 'Mini Associate Professor', false, 'resigned', null, null, true, 'teaching', 'FT', null, null, null),
	(6, 'Mini Farid', null, 'Office', 'MF', 'male', '1982-02-14', 5, 3, null, true, 'active', null, 'farid@mini.example', false, 'non_teaching', null, null, null, null),
	(7, 'Mini Gita', null, 'Chemist', 'MG', 'female', '1990-09-09', 3, 1, 'Mini Assistant Professor', true, 'active', null, null, true, 'teaching', 'GL', null, null, null),
	(8, 'Mini Hari', null, 'Physicist', 'MH', 'male', '1988-04-04', 2, 1, 'Mini Assistant Professor', true, 'contract-closed', null, null, true, 'teaching', 'FT', null, null, null),
	(9, 'Mini Ira', null, 'Placeholder', 'MI', 'female', '2023-01-01', 3, 1, null, true, 'active', null, null, true, 'teaching', null, null, null, null);
insert into employee_life_log (id, employee_id, deignation_id, start_date, end_date) values
	(1, 2, 1, '2015-06-01', null),
	(2, 5, 2, '2010-06-01', '2022-06-30'),
	(3, 8, 1, '2019-06-01', null);
insert into hgp_unit_heads (id, department_id, unit_head_id, start_date, end_date) values
	(1, 2, 2, '2022-06-01', '2023-05-31'),
	(2, 2, 8, '2023-06-01', null),
	(3, 4, 4, '2022-06-01', null),
	(4, 3, 5, '2021-06-01', '2022-05-31'),
	(5, null, 2, '2022-06-01', null),
	(6, 2, 7, '2023-01-01', '2023-08-31');
insert into res_company_principal (id, staff_id, start_date, end_date) values
	(1, 1, '2015-06-01', null);
insert into res_partner_category (id, name, active) values
	(1, 'Mini Convener', true),
	(2, 'Mini Member', true),
	(3, 'Mini Former Role', false);
insert into allocate_membership (id, employee_id, org_unit_id, tag_id, from_date, to_date) values
	(1, 2, 2, 1, '2022-06-01', null),
	(2, 3, 2, 2, '2022-06-01', '2023-05-31'),
	(3, 7, 3, null, '2023-06-01', null),
	(4, 4, 3, 2, '2023-06-01', null),
	(5, 5, 2, 2, '2021-06-01', '2022-05-31'),
	(6, 5, 3, 2, '2021-06-01', null),
	(7, 2, 2, 2, '2023-06-01', null),
	(8, 7, 2, 3, '2022-06-01', '2023-05-31');
insert into wizard_employee_exit (id, employee_id, exit_date) values
	(1, 5, null),
	(2, 5, '2022-06-30');
insert into course_allocation_line (id, staff_id) values
	(1, 2),
	(2, 3),
	(3, 7);
insert into academic_class_teacher (id, staff_id) values
	(1, 2);
insert into academic_year (id, start_date) values
	(1, '2022-06-01'),
	(2, '2023-06-01');
select setval(pg_get_serial_sequence('res_country', 'id'), (select max(id) from res_country));
select setval(pg_get_serial_sequence('res_country_state', 'id'), (select max(id) from res_country_state));
select setval(pg_get_serial_sequence('res_district', 'id'), (select max(id) from res_district));
select setval(pg_get_serial_sequence('res_taluk', 'id'), (select max(id) from res_taluk));
select setval(pg_get_serial_sequence('res_post', 'id'), (select max(id) from res_post));
select setval(pg_get_serial_sequence('res_place', 'id'), (select max(id) from res_place));
select setval(pg_get_serial_sequence('hgp_community', 'id'), (select max(id) from hgp_community));
select setval(pg_get_serial_sequence('hgp_designation', 'id'), (select max(id) from hgp_designation));
select setval(pg_get_serial_sequence('hr_job', 'id'), (select max(id) from hr_job));
select setval(pg_get_serial_sequence('academic_division', 'id'), (select max(id) from academic_division));
select setval(pg_get_serial_sequence('academic_sub_division', 'id'), (select max(id) from academic_sub_division));
select setval(pg_get_serial_sequence('academic_discipline', 'id'), (select max(id) from academic_discipline));
select setval(pg_get_serial_sequence('academic_program_level', 'id'), (select max(id) from academic_program_level));
select setval(pg_get_serial_sequence('academic_degree', 'id'), (select max(id) from academic_degree));
select setval(pg_get_serial_sequence('admission_board_study_list', 'id'), (select max(id) from admission_board_study_list));
select setval(pg_get_serial_sequence('res_partner', 'id'), (select max(id) from res_partner));
select setval(pg_get_serial_sequence('hgp_student', 'id'), (select max(id) from hgp_student));
select setval(pg_get_serial_sequence('management_type', 'id'), (select max(id) from management_type));
select setval(pg_get_serial_sequence('res_company', 'id'), (select max(id) from res_company));
select setval(pg_get_serial_sequence('org_category', 'id'), (select max(id) from org_category));
select setval(pg_get_serial_sequence('hr_department', 'id'), (select max(id) from hr_department));
select setval(pg_get_serial_sequence('org_unit', 'id'), (select max(id) from org_unit));
select setval(pg_get_serial_sequence('hr_employee', 'id'), (select max(id) from hr_employee));
select setval(pg_get_serial_sequence('employee_life_log', 'id'), (select max(id) from employee_life_log));
select setval(pg_get_serial_sequence('hgp_unit_heads', 'id'), (select max(id) from hgp_unit_heads));
select setval(pg_get_serial_sequence('res_company_principal', 'id'), (select max(id) from res_company_principal));
select setval(pg_get_serial_sequence('res_partner_category', 'id'), (select max(id) from res_partner_category));
select setval(pg_get_serial_sequence('allocate_membership', 'id'), (select max(id) from allocate_membership));
select setval(pg_get_serial_sequence('wizard_employee_exit', 'id'), (select max(id) from wizard_employee_exit));
select setval(pg_get_serial_sequence('course_allocation_line', 'id'), (select max(id) from course_allocation_line));
select setval(pg_get_serial_sequence('academic_class_teacher', 'id'), (select max(id) from academic_class_teacher));
select setval(pg_get_serial_sequence('academic_year', 'id'), (select max(id) from academic_year));
