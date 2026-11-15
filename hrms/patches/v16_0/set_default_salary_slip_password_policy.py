import frappe


def execute():
	"""Give sites without a password policy the default one, so encryption of e-mailed salary slips
	(now on by default) can be enabled without a validation error."""
	if not frappe.db.get_single_value("Payroll Settings", "password_policy"):
		frappe.db.set_single_value("Payroll Settings", "password_policy", "{date_of_birth}")
