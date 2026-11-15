"""Fictional demo data for the PIA screenshots. Never run this on a real site.

Usage (inside the bench container):
  bench --site hrms.localhost execute hrms.tests.privacy.seed_demo_site.seed

Creates three employees with app accounts, a week of check-ins with exact coordinates,
an HR officer, and three job applicants with a CV (one rejected 400 days ago). Every person,
e-mail address and location is made up. The script is idempotent.
"""

import random

import frappe
from frappe.utils import add_days, add_to_date, get_datetime, getdate, today

ALLOWED_SITES = {"hrms.localhost"}
# Test credentials for the local demo site only.
DEMO_PASSWORD = "Demo-Checkin-2026!"
COMPANY = "Test"

# first name, last name, e-mail, gender, date of birth, designation, usual check-in location
EMPLOYEES = [
	("Lena", "Peeters", "lena.peeters@example.com", "Female", "1991-04-12", "Analyst", (50.8774512, 4.7004987)),
	("Tom", "Janssens", "tom.janssens@example.com", "Male", "1986-09-30", "Associate", (50.8812345, 4.7151234)),
	("Sara", "El Amrani", "sara.elamrani@example.com", "Female", "1995-01-08", "Accountant", (50.8650123, 4.6801234)),
]
HR_OFFICER = ("Hanne", "Willems", "hr.officer@example.com")

# name, e-mail, phone, status, days since last update, cover letter
APPLICANTS = [
	("Pieter Claes", "pieter.claes@example.com", "+32 470 11 22 33", "Open", 3,
	 "I would like to apply for the analyst position."),
	("Ines Vermeulen", "ines.vermeulen@example.com", "+32 471 44 55 66", "Rejected", 400,
	 "I am applying while on sick leave from my current employer."),
	("Yusuf Demir", "yusuf.demir@example.com", "+32 472 77 88 99", "Accepted", 30,
	 "Attached is my CV and a reference from my previous job."),
]


def fake_cv(name: str) -> bytes:
	"""A blank one-page PDF, used as a stand-in CV (unique per applicant)."""
	from io import BytesIO

	from pypdf import PdfWriter

	writer = PdfWriter()
	writer.add_blank_page(width=200, height=200)
	writer.add_metadata({"/Title": f"CV {name}"})
	buffer = BytesIO()
	writer.write(buffer)
	return buffer.getvalue()


def seed():
	if frappe.local.site not in ALLOWED_SITES:
		frappe.throw(f"Refusing to seed demo data on {frappe.local.site}")

	random.seed(2026)
	frappe.db.set_single_value("HR Settings", "allow_geolocation_tracking", 1)
	frappe.db.set_single_value("HR Settings", "allow_employee_checkin_from_mobile_app", 1)

	make_user(*HR_OFFICER, roles=["HR User", "Employee"])
	for first, last, email, gender, dob, designation, location in EMPLOYEES:
		make_user(first, last, email, roles=["Employee"])
		employee = make_employee(first, last, email, gender, dob, designation)
		make_checkins(employee, email, location)

	for applicant in APPLICANTS:
		make_applicant(*applicant)

	frappe.db.commit()
	print("Demo data ready.")


def make_user(first, last, email, roles):
	if frappe.db.exists("User", email):
		return
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": first,
			"last_name": last,
			"send_welcome_email": 0,
			"new_password": DEMO_PASSWORD,
		}
	)
	user.insert(ignore_permissions=True)
	user.add_roles(*roles)


def make_employee(first, last, email, gender, dob, designation):
	existing = frappe.db.get_value("Employee", {"user_id": email})
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": first,
				"last_name": last,
				"gender": gender,
				"date_of_birth": dob,
				"date_of_joining": "2022-02-01",
				"company": COMPANY,
				"designation": designation,
				"user_id": email,
				"prefered_contact_email": "User ID",
				"status": "Active",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def make_checkins(employee, owner, location):
	if frappe.db.exists("Employee Checkin", {"employee": employee}):
		return
	day = getdate(today())
	days_done = 0
	while days_done < 5:
		day = add_days(day, -1)
		if day.weekday() >= 5:  # weekend
			continue
		days_done += 1
		for log_type, hour in (("IN", 8), ("OUT", 17)):
			lat = location[0] + random.uniform(-0.00005, 0.00005)
			lng = location[1] + random.uniform(-0.00005, 0.00005)
			time = add_to_date(get_datetime(day), hours=hour, minutes=random.randint(0, 40))
			doc = frappe.get_doc(
				{
					"doctype": "Employee Checkin",
					"employee": employee,
					"log_type": log_type,
					"time": time,
					"latitude": round(lat, 7),
					"longitude": round(lng, 7),
					"geolocation": frappe.as_json(
						{
							"type": "FeatureCollection",
							"features": [
								{
									"type": "Feature",
									"properties": {},
									"geometry": {"type": "Point", "coordinates": [round(lng, 7), round(lat, 7)]},
								}
							],
						}
					),
				}
			).insert(ignore_permissions=True)
			frappe.db.set_value("Employee Checkin", doc.name, "owner", owner, update_modified=False)


def make_applicant(name, email, phone, status, days_ago, cover_letter):
	if frappe.db.exists("Job Applicant", {"email_id": email}):
		return
	doc = frappe.get_doc(
		{
			"doctype": "Job Applicant",
			"applicant_name": name,
			"email_id": email,
			"phone_number": phone,
			"status": status,
			"cover_letter": cover_letter,
			"country": "Belgium",
		}
	).insert(ignore_permissions=True)
	cv = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"CV {name}.pdf",
			"content": fake_cv(name),
			"is_private": 1,
			"attached_to_doctype": "Job Applicant",
			"attached_to_name": doc.name,
			"attached_to_field": "resume_attachment",
		}
	).insert(ignore_permissions=True)
	when = add_days(get_datetime(), -days_ago)
	frappe.db.set_value(
		"Job Applicant",
		doc.name,
		{"resume_attachment": cv.file_url, "creation": when, "modified": when},
		update_modified=False,
	)
