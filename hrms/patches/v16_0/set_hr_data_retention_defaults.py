import frappe


def execute():
	"""Turn on the retention periods for check-in locations and rejected applicants (GDPR Art. 5(1)(e))."""
	stored = frappe.db.get_singles_dict("HR Settings")
	for fieldname, days in (
		("checkin_location_retention_days", 90),
		("rejected_applicant_retention_days", 180),
	):
		if stored.get(fieldname) is None:
			frappe.db.set_single_value("HR Settings", fieldname, days)
