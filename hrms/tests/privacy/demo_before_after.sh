#!/usr/bin/env bash
# Show the privacy tests failing on the original Frappe HR code and passing with the fixes.
#
# Usage (on the host, from anywhere):
#   bash ~/hrms/hrms/tests/privacy/demo_before_after.sh before   # original code: fixes #1 and #3 removed
#   bash ~/hrms/hrms/tests/privacy/demo_before_after.sh after    # code with the fixes
#
# The bench container does not mount the repository, so this script copies the right version of
# the changed files into it, reloads the two settings doctypes, clears the cache and runs the suite.
# The static Google Maps test (#2) fails in both modes: it is not fixed.
#
# Environment: SITE (default test.localhost), CONTAINER (default docker-frappe-1),
#              BASE (upstream commit for "before", default 1f9c87404).
set -euo pipefail

MODE="${1:-}"
if [[ "$MODE" != "before" && "$MODE" != "after" ]]; then
	echo "usage: $0 before|after" >&2
	exit 2
fi
SITE="${SITE:-test.localhost}"
CONTAINER="${CONTAINER:-docker-frappe-1}"
BASE="${BASE:-1f9c87404}"
REPO="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
APP=/home/frappe/frappe-bench/apps/hrms

# Files the fixes change. New files (data_retention.py, patches) are copied in both modes:
# they do nothing unless hooks.py refers to them.
CHANGED=(
	hrms/hooks.py
	hrms/hr/doctype/hr_settings/hr_settings.json
	hrms/hr/doctype/hr_settings/hr_settings.py
	hrms/payroll/doctype/payroll_settings/payroll_settings.json
)
ADDED=(hrms/hr/data_retention.py hrms/tests/privacy)

STAGE="$(mktemp -d)"
for f in "${CHANGED[@]}"; do
	mkdir -p "$STAGE/$(dirname "$f")"
	if [[ "$MODE" == "before" ]]; then
		git -C "$REPO" show "$BASE:$f" > "$STAGE/$f"
	else
		cp "$REPO/$f" "$STAGE/$f"
	fi
done
for f in "${ADDED[@]}"; do
	mkdir -p "$STAGE/$(dirname "$f")"
	cp -R "$REPO/$f" "$STAGE/$f"
done

echo "== Installing the '$MODE' code into $CONTAINER"
docker cp "$STAGE/hrms/." "$CONTAINER:$APP/hrms/"
docker exec -u root "$CONTAINER" chown -R frappe:frappe "$APP/hrms"

echo "== Reloading HR Settings and Payroll Settings on $SITE"
docker exec -w /home/frappe/frappe-bench "$CONTAINER" bash -c "
	bench --site $SITE execute frappe.reload_doc --kwargs '{\"module\": \"HR\", \"dt\": \"DocType\", \"dn\": \"HR Settings\", \"force\": True}' &&
	bench --site $SITE execute frappe.reload_doc --kwargs '{\"module\": \"Payroll\", \"dt\": \"DocType\", \"dn\": \"Payroll Settings\", \"force\": True}' &&
	bench --site $SITE clear-cache" >/dev/null

echo "== Running the privacy tests ($MODE)"
docker exec -w /home/frappe/frappe-bench "$CONTAINER" bash apps/hrms/hrms/tests/privacy/run_privacy_tests.sh "$SITE"
