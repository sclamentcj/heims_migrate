app_name = "heims_migrate"
app_title = "HEIMS Migrate"
app_publisher = "HEIMS"
app_description = "Migrate HiGrade (Odoo 13) college data into HEIMS, one step at a time (INT-012)"
app_email = "dev@heims.example"
app_license = "gpl-3.0"

required_apps = ["heims_core"]

after_install = "heims_migrate.setup.install.after_install"
after_migrate = "heims_migrate.setup.install.after_migrate"
