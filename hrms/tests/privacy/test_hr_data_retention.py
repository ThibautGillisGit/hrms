"""PIA issue #1 - HR data is kept indefinitely and has no erasure or access path.

Scenarios: S1 (check-in retention), S5 (applicants' CVs), S6 (version history)
LINDDUN: NR2 (non-repudiation), NC3 and NC4 (non-compliance), UU4 (unawareness)
GDPR: Art. 5(1)(e) storage limitation, Art. 15 right of access, Art. 17 right to erasure
DFD: D1 (MariaDB) and D2 (file storage), P4 (scheduler)

Frappe offers built-in "Personal Data Download Request" and "Personal Data Deletion Request"
flows, but they only reach record types that an app registers in the `user_data_fields` hook.
Frappe HR registers none (the hook is commented out in hrms/hooks.py), so an employee's or
applicant's request never touches their HR records. Frappe HR also has no retention job: exact
check-in coordinates and rejected applicants' CVs stay in the database forever.

Both test classes fail today and pass once:
- HR record types are registered in `user_data_fields` (access + erasure), and
- a scheduled job strips check-in coordinates and removes or anonymises rejected applicants
  after a retention period.
"""

import json

import frappe
from frappe.utils import add_days, now_datetime
from frappe.website.doctype.personal_data_download_request.personal_data_download_request import (
	get_user_data,
)

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.tests.utils import HRMSTestSuite

# Retention periods the recommendation should satisfy. They are deliberately generous:
# - coordinates are only needed until attendance for the day has been processed;
#   the check-in time itself may be kept for the legal retention of working-time records;
# - a rejected applicant's data is only needed for the recruitment procedure.
CHECKIN_LOCATION_RETENTION_DAYS = 365
REJECTED_APPLICANT_RETENTION_DAYS = 365
AGE_OF_OLD_RECORDS_DAYS = 730  # older than both periods

EMPLOYEE_USER = "privacy_retention_employee@example.com"
APPLICANT_EMAIL = "privacy_applicant@example.com"
APPLICANT_PII = {
	"applicant_name": "Jane Privacytest",
	"email_id": APPLICANT_EMAIL,
	"phone_number": "+32 470 12 34 56",
	"cover_letter": "I am applying while on sick leave from my current employer.",
	"resume_link": "https://cv.example.com/jane-privacytest.pdf",
}


def make_job_applicant(status="Open", **overrides):
	doc = frappe.get_doc({"doctype": "Job Applicant", "status": status, **APPLICANT_PII, **overrides})
	doc.insert(ignore_permissions=True)
	return doc


def make_user(email):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)


def backdate(doctype, name, days):
	when = add_days(now_datetime(), -days)
	frappe.db.set_value(doctype, name, {"creation": when, "modified": when}, update_modified=False)


def run_hrms_scheduled_jobs():
	"""Run every daily/weekly/monthly job Frappe HR registers, as the scheduler would.

	The list comes from the hooks, so a retention job added by the fix is picked up automatically.
	Returns the jobs that raised, so a failure can be told apart from a missing retention job.
	"""
	errors = []
	events = frappe.get_hooks("scheduler_events", app_name="hrms")
	for frequency in ("daily", "daily_long", "weekly", "monthly"):
		for method in events.get(frequency, []):
			try:
				frappe.get_attr(method)()
			except Exception as e:
				errors.append(f"{method}: {e!r}")
	return errors


class TestDataSubjectRightsCoverHRData(HRMSTestSuite):
	"""Art. 15 and 17: Frappe's data-subject request flows must reach HR records."""

	longMessage = False

	def setUp(self):
		self.employee = make_employee(EMPLOYEE_USER, company="_Test Company")
		checkin = frappe.get_doc(
			{
				"doctype": "Employee Checkin",
				"employee": self.employee,
				"time": now_datetime(),
				"log_type": "IN",
				"latitude": 50.8798123,
				"longitude": 4.7005456,
			}
		).insert()
		# A check-in made by the employee from the mobile app is owned by their user.
		frappe.db.set_value("Employee Checkin", checkin.name, "owner", EMPLOYEE_USER, update_modified=False)

	def test_access_request_returns_hr_records(self):
		"""'Download my data' must include the HR records about the requester."""
		employee_data = json.loads(get_user_data(EMPLOYEE_USER))
		make_job_applicant()
		applicant_data = json.loads(get_user_data(APPLICANT_EMAIL))

		for requester, data, doctype in [
			(EMPLOYEE_USER, employee_data, "Employee"),
			(EMPLOYEE_USER, employee_data, "Employee Checkin"),
			(APPLICANT_EMAIL, applicant_data, "Job Applicant"),
		]:
			with self.subTest(doctype=doctype):
				self.assertIn(
					doctype,
					data,
					f"PRIVACY ISSUE (#1 / NC3, GDPR Art. 15): a personal data download request by "
					f"{requester} does not include their '{doctype}' records.",
				)

	def test_erasure_request_anonymises_job_applicant(self):
		"""An applicant who withdraws must be able to have their application erased."""
		make_user(APPLICANT_EMAIL)  # Frappe's deletion flow requires an account
		applicant = make_job_applicant()

		request = frappe.get_doc({"doctype": "Personal Data Deletion Request", "email": APPLICANT_EMAIL})
		request.save(ignore_permissions=True)
		request.status = "Pending Approval"  # the applicant confirmed the request by e-mail
		request.save()
		request.trigger_data_deletion()

		if not frappe.db.exists("Job Applicant", applicant.name):
			return  # deleting the application also satisfies the request
		stored = frappe.db.get_value("Job Applicant", applicant.name, list(APPLICANT_PII), as_dict=True)
		still_present = [field for field, value in APPLICANT_PII.items() if stored.get(field) == value]
		self.assertFalse(
			still_present,
			"PRIVACY ISSUE (#1 / NC3, GDPR Art. 17): after a completed personal data deletion request, "
			f"the Job Applicant record still holds the applicant's {', '.join(still_present)}.",
		)


class TestHRDataRetention(HRMSTestSuite):
	"""Art. 5(1)(e): HR data must not be kept longer than its purpose requires."""

	longMessage = False

	def setUp(self):
		self.employee = make_employee(EMPLOYEE_USER, company="_Test Company")

	def test_old_checkin_coordinates_are_removed(self):
		checkin = frappe.get_doc(
			{
				"doctype": "Employee Checkin",
				"employee": self.employee,
				"time": add_days(now_datetime(), -AGE_OF_OLD_RECORDS_DAYS),
				"log_type": "IN",
				"latitude": 50.8798123,
				"longitude": 4.7005456,
			}
		).insert()
		backdate("Employee Checkin", checkin.name, AGE_OF_OLD_RECORDS_DAYS)

		errors = run_hrms_scheduled_jobs()

		if not frappe.db.exists("Employee Checkin", checkin.name):
			return  # deleting the old check-in also removes the location
		lat, lng = frappe.db.get_value("Employee Checkin", checkin.name, ["latitude", "longitude"])
		self.assertFalse(
			lat or lng,
			f"PRIVACY ISSUE (#1 / S1, GDPR Art. 5(1)(e)): a check-in from {AGE_OF_OLD_RECORDS_DAYS} days ago "
			f"still stores the employee's exact location ({lat}, {lng}) after the scheduled jobs ran; "
			f"expected coordinates to be removed after {CHECKIN_LOCATION_RETENTION_DAYS} days."
			+ (f" Scheduled jobs that raised: {errors}" if errors else ""),
		)

	def test_old_rejected_applicant_is_removed_or_anonymised(self):
		applicant = make_job_applicant(status="Rejected")
		backdate("Job Applicant", applicant.name, AGE_OF_OLD_RECORDS_DAYS)

		errors = run_hrms_scheduled_jobs()

		if not frappe.db.exists("Job Applicant", applicant.name):
			return
		stored = frappe.db.get_value("Job Applicant", applicant.name, list(APPLICANT_PII), as_dict=True)
		still_present = [field for field, value in APPLICANT_PII.items() if stored.get(field) == value]
		self.assertFalse(
			still_present,
			f"PRIVACY ISSUE (#1 / S5, GDPR Art. 5(1)(e)): an application rejected {AGE_OF_OLD_RECORDS_DAYS} days "
			f"ago still holds the applicant's {', '.join(still_present)}; expected removal or anonymisation "
			f"after {REJECTED_APPLICANT_RETENTION_DAYS} days."
			+ (f" Scheduled jobs that raised: {errors}" if errors else ""),
		)
