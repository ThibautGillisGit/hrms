"""Control test - unauthenticated (Guest) users cannot access HR data in D1.

Linked privacy issues: confidentiality of employee data in D1 (DD3 location precision, DD1 salary
data, UU4 applicants' CVs) and the trust assumption that employees and external applicants are
untrusted users (TB2: unauthenticated users, e.g. job applicants using the public job portal).

Guests legitimately interact with Frappe HR through the public job application web form, so the
REST API is reachable without login. This test calls the same whitelisted API methods the REST
endpoints use (/api/method/frappe.client.*) as the Guest user and asserts that reading or writing
personal HR records is refused. It is a regression/control test: it is expected to PASS today and
must keep passing after the privacy recommendations are implemented.
"""

import frappe
from frappe.client import get as client_get
from frappe.client import get_count, get_list
from frappe.client import insert as client_insert
from frappe.client import set_value as client_set_value
from frappe.utils import now_datetime

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.tests.utils import HRMSTestSuite

# Doctypes holding personal data, mapped to the PIA data category.
PERSONAL_DATA_DOCTYPES = {
	"Employee": "identity / contact / bank details",
	"Employee Checkin": "check-in time and GPS coordinates (S1)",
	"Attendance": "attendance history",
	"Leave Application": "leave reasons (possibly health related)",
	"Salary Slip": "remuneration (S4)",
	"Job Applicant": "applicants' CVs and contact data (S5)",
}


class TestGuestCannotAccessHRData(HRMSTestSuite):
	def setUp(self):
		self.employee = make_employee("privacy_guest_test@example.com", company="_Test Company")
		self.checkin = frappe.get_doc(
			{
				"doctype": "Employee Checkin",
				"employee": self.employee,
				"time": now_datetime(),
				"log_type": "IN",
				"latitude": 50.8798,
				"longitude": 4.7005,
			}
		).insert()

	def assertDenied(self, fn, *args, **kwargs):
		frappe.clear_messages()
		with self.assertRaises(frappe.PermissionError):
			fn(*args, **kwargs)

	def test_guest_cannot_list_or_count_personal_data(self):
		with self.set_user("Guest"):
			for doctype, category in PERSONAL_DATA_DOCTYPES.items():
				with self.subTest(doctype=doctype, data=category):
					self.assertDenied(get_list, doctype, fields=["name"])
					self.assertDenied(get_count, doctype)

	def test_guest_cannot_read_a_known_record(self):
		with self.set_user("Guest"):
			self.assertDenied(client_get, "Employee", self.employee)
			self.assertDenied(client_get, "Employee Checkin", self.checkin.name)

	def test_guest_cannot_write_checkins(self):
		"""A forged check-in would create false location/attendance records for an employee."""
		with self.set_user("Guest"):
			self.assertDenied(
				client_insert,
				{
					"doctype": "Employee Checkin",
					"employee": self.employee,
					"time": now_datetime(),
					"log_type": "OUT",
					"latitude": 0,
					"longitude": 0,
				},
			)

	def test_guest_cannot_modify_employee_record(self):
		"""E.g. redirecting salary payments by changing the bank account (see NC4)."""
		with self.set_user("Guest"):
			self.assertDenied(client_set_value, "Employee", self.employee, "bank_ac_no", "BE00 0000 0000 0000")
		self.assertNotEqual(
			frappe.db.get_value("Employee", self.employee, "bank_ac_no"), "BE00 0000 0000 0000"
		)
