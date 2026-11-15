"""Retention and erasure of personal data in Frappe HR.

GDPR Art. 5(1)(e) (storage limitation) and Art. 17 (right to erasure).

A daily job removes personal data once it is no longer needed for its purpose:
- the latitude, longitude and geolocation of employee check-ins older than
  "Check-in Location Retention (Days)" in HR Settings. The check-in time itself is kept,
  because it can be a working-time record that has to be retained by law;
- rejected job applicants not updated for "Rejected Applicant Retention (Days)": their personal
  fields are anonymised, their CV files are deleted and the record is renamed, because the
  record name is the applicant's e-mail address.
A retention period of 0 days keeps the data indefinitely.
"""

import frappe
from frappe.query_builder.functions import IfNull
from frappe.utils import add_days, cint, now_datetime

REDACTED = "[REDACTED]"

# Job Applicant fields that identify or describe the applicant.
JOB_APPLICANT_PERSONAL_FIELDS = {
	"applicant_name": REDACTED,
	"email_id": None,  # set to the anonymised record name
	"phone_number": None,
	"cover_letter": None,
	"resume_link": None,
	"resume_attachment": None,
	"notes": None,
	"country": None,
	"lower_range": 0,
	"upper_range": 0,
}


def apply_hr_data_retention():
	"""Daily scheduler job."""
	erase_old_checkin_locations(
		cint(frappe.db.get_single_value("HR Settings", "checkin_location_retention_days"))
	)
	anonymise_old_rejected_applicants(
		cint(frappe.db.get_single_value("HR Settings", "rejected_applicant_retention_days"))
	)


def erase_old_checkin_locations(retention_days: int):
	if retention_days <= 0:
		return

	cutoff = add_days(now_datetime(), -retention_days)
	checkin = frappe.qb.DocType("Employee Checkin")
	(
		frappe.qb.update(checkin)
		.set(checkin.latitude, 0)
		.set(checkin.longitude, 0)
		.set(checkin.geolocation, None)
		.where(checkin.time < cutoff)
		.where((checkin.latitude != 0) | (checkin.longitude != 0) | checkin.geolocation.isnotnull())
	).run()

	# Employee Checkin tracks changes: an edit of the location keeps the old value in its version history.
	version = frappe.qb.DocType("Version")
	(
		frappe.qb.from_(version)
		.delete()
		.where(version.ref_doctype == "Employee Checkin")
		.where(version.creation < cutoff)
		.where(
			version.data.like("%latitude%")
			| version.data.like("%longitude%")
			| version.data.like("%geolocation%")
		)
	).run()


def anonymise_old_rejected_applicants(retention_days: int):
	if retention_days <= 0:
		return

	cutoff = add_days(now_datetime(), -retention_days)
	applicant = frappe.qb.DocType("Job Applicant")
	names = (
		frappe.qb.from_(applicant)
		.select(applicant.name)
		.where(applicant.status == "Rejected")
		.where(applicant.modified < cutoff)
		.where(IfNull(applicant.applicant_name, "") != REDACTED)
	).run(pluck=True)

	for name in names:
		anonymise_job_applicant(name)


def anonymise_job_applicant(name: str):
	delete_applicant_files(name)

	new_name = f"anonymised-{frappe.generate_hash(length=10)}"
	values = dict(JOB_APPLICANT_PERSONAL_FIELDS, email_id=new_name)
	frappe.db.set_value("Job Applicant", name, values, update_modified=False)
	frappe.rename_doc("Job Applicant", name, new_name, force=True, show_alert=False)


def delete_applicant_files(*names: str):
	"""Delete the CV and any other file attached to the given Job Applicant records."""
	file_urls = [
		url
		for url in frappe.get_all(
			"Job Applicant", filters={"name": ("in", names)}, pluck="resume_attachment"
		)
		if url
	]
	files = set(
		frappe.get_all(
			"File",
			filters={"attached_to_doctype": "Job Applicant", "attached_to_name": ("in", names)},
			pluck="name",
		)
	)
	if file_urls:
		# Identical uploads share one file_url, so only take copies that are not attached to another record.
		files.update(
			frappe.get_all(
				"File",
				filters={"file_url": ("in", file_urls), "attached_to_name": ("is", "not set")},
				pluck="name",
			)
		)

	for file in files:
		frappe.delete_doc("File", file, force=True, ignore_permissions=True)

	if file_urls:
		frappe.db.set_value("Job Applicant", {"name": ("in", names)}, "resume_attachment", None)


def delete_files_after_erasure_request(doc, method=None, old=None, new=None, merge=False):
	"""Job Applicant `after_rename` hook.

	A Personal Data Deletion Request redacts the fields listed in `user_data_fields` and then
	renames the record to the request's name. Frappe does not remove attached files, so the CV
	is deleted here.
	"""
	if new and frappe.db.exists("Personal Data Deletion Request", new):
		delete_applicant_files(old, new)
