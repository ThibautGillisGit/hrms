"""PIA scenario S4 - Unencrypted salary slips sent to the SMTP e-mail provider.

LINDDUN: DD1 (data disclosure), UU3 (unawareness), NC5 (non-compliance, GDPR Art. 25(2))
DFD flow: P4 -> F16 -> F17 (background worker -> SMTP provider -> employee mailbox), crossing TB3 -> TB4.

When "Email Salary Slip to Employee" is enabled, every submitted salary slip is e-mailed as a PDF.
Encryption of that PDF is an opt-in setting ("Encrypt Salary Slips in Emails") which is off by
default. With default settings the SMTP provider, and anyone with access to the mailbox, can read
the employee's salary, deductions and bank details. Data protection by default (Art. 25(2) GDPR)
requires the protective option to be the default one.

The test keeps Payroll Settings at their defaults (only turning on the e-mail feature itself),
submits a salary slip, takes the queued e-mail from the Email Queue, extracts the attachment and
fails if the salary slip is not an encrypted PDF.
"""

import email
from email import policy
from io import BytesIO

import frappe
from frappe.utils import cint
from pypdf import PdfReader

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.payroll.doctype.salary_slip.test_salary_slip import make_employee_salary_slip, make_payroll_period
from hrms.tests.utils import HRMSTestSuite

EMPLOYEE_EMAIL = "privacy_salary_slip@example.com"


def get_default_value(doctype: str, fieldname: str):
	"""Default as shipped in the DocType definition (not the value currently stored on the site)."""
	return frappe.get_meta(doctype).get_field(fieldname).default


def get_queued_attachments(reference_name: str) -> list[tuple[str, str, bytes]]:
	"""Return (filename, content_type, payload) for every attachment of the queued e-mail."""
	queue_name = frappe.db.get_value(
		"Email Queue",
		{"reference_doctype": "Salary Slip", "reference_name": reference_name},
		"name",
		order_by="creation desc",
	)
	if not queue_name:
		return []
	raw = frappe.db.get_value("Email Queue", queue_name, "message")
	msg = email.message_from_string(raw, policy=policy.default)
	return [
		(part.get_filename(), part.get_content_type(), part.get_payload(decode=True))
		for part in msg.iter_attachments()
	]


class TestSalarySlipEmailEncryption(HRMSTestSuite):
	# Only show the privacy explanation, not the raw value dump.
	longMessage = False

	def setUp(self):
		make_payroll_period(company="_Test Company")
		frappe.db.delete("Email Queue", {"reference_doctype": "Salary Slip"})

	def test_encryption_is_enabled_by_default(self):
		"""Privacy by default: the shipped default of the encryption setting must be 'on'."""
		default = get_default_value("Payroll Settings", "encrypt_salary_slips_in_emails")
		self.assertTrue(
			cint(default),
			"PRIVACY ISSUE (S4 / NC5): 'Encrypt Salary Slips in Emails' is off by default "
			"(GDPR Art. 25(2) data protection by default).",
		)

	@HRMSTestSuite.change_settings(
		"Payroll Settings",
		{
			"email_salary_slip_to_employee": 1,
			# keep the shipped default for encryption, i.e. what a fresh installation does
			"encrypt_salary_slips_in_emails": cint(
				get_default_value("Payroll Settings", "encrypt_salary_slips_in_emails")
			),
		},
	)
	def test_emailed_salary_slip_pdf_is_encrypted(self):
		emp_id = make_employee(EMPLOYEE_EMAIL, company="_Test Company")
		frappe.db.set_value("Employee", emp_id, "prefered_email", EMPLOYEE_EMAIL)

		ss = make_employee_salary_slip(emp_id, "Monthly", "Privacy Test Salary Slip Email")
		ss.company = "_Test Company"
		ss.save()
		ss.submit()  # on_submit -> email_salary_slip() -> Email Queue (F16)

		attachments = get_queued_attachments(ss.name)
		self.assertTrue(attachments, "No salary slip e-mail with attachment found in the Email Queue")

		for filename, content_type, payload in attachments:
			with self.subTest(attachment=filename):
				self.assertEqual(
					content_type,
					"application/pdf",
					f"PRIVACY ISSUE (S4 / DD1): salary slip sent as {content_type}, readable in plain text",
				)
				self.assertTrue(
					PdfReader(BytesIO(payload)).is_encrypted,
					f"PRIVACY ISSUE (S4 / DD1): salary slip '{filename}' is e-mailed as an UNENCRYPTED "
					"PDF; the SMTP provider and mailbox can read salary and bank details.",
				)
