"""Privacy test suite for the Frappe HR Privacy Impact Assessment (KU Leuven, Privacy and Big Data).

Each test captures one privacy issue from the PIA. A failing test means the privacy issue
is still present; the test passes once the corresponding recommendation is implemented.

Run with:
    bench --site <site> run-tests --module hrms.tests.privacy.test_geolocation_third_party
    bench --site <site> run-tests --module hrms.tests.privacy.test_salary_slip_email_encryption
    bench --site <site> run-tests --module hrms.tests.privacy.test_guest_access
    bench --site <site> run-tests --module hrms.tests.privacy.test_hr_data_retention
"""
