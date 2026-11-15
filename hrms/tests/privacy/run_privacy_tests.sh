#!/usr/bin/env bash
# Runs the Frappe HR privacy test suite (PIA, Privacy and Big Data, KU Leuven).
# Usage (inside the bench container):  bash apps/hrms/hrms/tests/privacy/run_privacy_tests.sh [site]
# Requires a dedicated test site with `allow_tests: true` (tests insert fixture data).
SITE="${1:-test.localhost}"
cd "$(dirname "$0")/../../../../.." || exit 1   # -> frappe-bench
status=0
for module in test_hr_data_retention test_geolocation_third_party test_salary_slip_email_encryption test_guest_access; do
	echo
	echo "================ hrms.tests.privacy.${module} ================"
	bench --site "$SITE" run-tests --module "hrms.tests.privacy.${module}" 2>&1 \
		| grep -E "✔|✖|^ ERROR |^AssertionError|^  frontend/|^Ran |^OK|^FAILED" || true
	[ "${PIPESTATUS[0]}" -ne 0 ] && status=1
done
exit $status
