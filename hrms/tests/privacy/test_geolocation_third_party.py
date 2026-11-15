"""PIA scenario S2 - Check-in location sent to Google from the employee's browser.

LINDDUN: L2 (linking), I2 (identifying), DD2 (data disclosure), UU1 (unawareness), NC1 (non-compliance)
DFD flow: F21 (employee browser -> Google Maps), crossing trust boundary TB1 -> TB4.

When geolocation tracking is enabled, the mobile check-in panel and the generic field renderer
embed an <iframe> pointing at maps.google.com with the employee's exact latitude/longitude in the
query string. Every check-in therefore leaks the employee's location, IP address and (if logged in)
Google account to a third party that the employer has no processing agreement with.

The test statically scans the frontend sources and fails if any file builds a third-party map URL
that contains coordinates. It passes once the map is self-hosted (e.g. own tile server) or the
coordinates are no longer sent to an external map provider.
"""

import re
from pathlib import Path

import frappe

from hrms.tests.utils import HRMSTestSuite

# Hosts of third-party map providers that would receive the coordinates.
THIRD_PARTY_MAP_HOSTS = re.compile(
	r"(maps\.google\.[a-z.]+|google\.[a-z.]+/maps|maps\.googleapis\.com|"
	r"api\.mapbox\.com|bing\.com/maps|openstreetmap\.org|maps\.apple\.com|here\.com)",
	re.IGNORECASE,
)
# Signs that location data is interpolated into the URL.
COORDINATE_HINT = re.compile(r"(lat(itude)?|lng|lon(gitude)?|coordinates?|geolocation)", re.IGNORECASE)

FRONTEND_DIRS = ("frontend/src", "roster/src", "hrms/public/js")
SOURCE_SUFFIXES = {".vue", ".js", ".ts", ".html"}
# A URL template can be split over a few lines (see FormattedField.vue).
WINDOW = 3


def find_coordinate_leaks(root: Path) -> list[str]:
	findings = []
	for rel_dir in FRONTEND_DIRS:
		base = root / rel_dir
		if not base.exists():
			continue
		for path in sorted(base.rglob("*")):
			if path.suffix not in SOURCE_SUFFIXES or "node_modules" in path.parts:
				continue
			lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
			for i, line in enumerate(lines):
				if not THIRD_PARTY_MAP_HOSTS.search(line):
					continue
				window = " ".join(lines[i : i + WINDOW])
				if COORDINATE_HINT.search(window):
					findings.append(f"{path.relative_to(root)}:{i + 1}: {line.strip()[:120]}")
	return findings


class TestGeolocationThirdPartyDisclosure(HRMSTestSuite):
	# Only show the privacy explanation, not the raw value dump.
	longMessage = False

	def setUp(self):
		# apps/hrms (repository root that contains frontend/ and roster/)
		self.app_root = Path(frappe.get_app_path("hrms")).parent

	def test_frontend_sources_are_scanned(self):
		"""Guard: make sure the scan actually looks at the check-in component."""
		self.assertTrue(
			(self.app_root / "frontend/src/components/CheckInPanel.vue").exists(),
			"CheckInPanel.vue not found - the scan would silently pass",
		)

	def test_checkin_coordinates_not_sent_to_third_party_maps(self):
		findings = find_coordinate_leaks(self.app_root)
		self.assertFalse(
			findings,
			"PRIVACY ISSUE (S2 / F21): employee check-in coordinates are embedded in a third-party "
			"map URL, disclosing location + IP to the map provider:\n  " + "\n  ".join(findings),
		)
