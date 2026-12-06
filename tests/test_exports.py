import csv
import tempfile
import unittest
from pathlib import Path

from support import approved_setup, connect, run

from acq.export import LEADS_COLUMNS, PROVENANCE_COLUMNS


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.fixture = approved_setup(self.home)
        run(["leads", "score", "--campaign", self.fixture.campaign["id"]], self.home)
        self.result = run(
            ["export", "--campaign", self.fixture.campaign["id"], "--out", str(Path(self.tmp.name) / "out")],
            self.home,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self, path):
        with open(path, encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))

    def test_export_writes_both_files(self):
        self.assertEqual(self.result.code, 0, self.result.out + self.result.err)
        self.assertTrue(Path(self.result.data["leads"]).exists())
        self.assertTrue(Path(self.result.data["provenance"]).exists())

    def test_leads_header_matches_the_documented_contract(self):
        with open(self.result.data["leads"], encoding="utf-8", newline="") as handle:
            header = next(csv.reader(handle))
        self.assertEqual(header, LEADS_COLUMNS)

    def test_provenance_header_matches_the_documented_contract(self):
        with open(self.result.data["provenance"], encoding="utf-8", newline="") as handle:
            header = next(csv.reader(handle))
        self.assertEqual(header, PROVENANCE_COLUMNS)

    def test_rows_carry_scoring_and_provenance(self):
        lead = self.rows(self.result.data["leads"])[0]
        self.assertEqual(lead["business_name"], "Example Dental Studio")
        self.assertEqual(lead["pipeline_stage"], "APPROVED_TO_SEND")
        self.assertEqual(lead["suppressed"], "no")
        self.assertNotEqual(lead["fit_score"], "")
        provenance = self.rows(self.result.data["provenance"])
        self.assertTrue(provenance)
        self.assertEqual(provenance[0]["business_name"], "Example Dental Studio")
        fields = {row["field_name"] for row in provenance}
        self.assertIn("name", fields)
        self.assertIn("domain", fields)
        self.assertIn("license", provenance[0])

    def test_export_contains_no_credentials(self):
        with open(self.result.data["leads"], encoding="utf-8") as handle:
            text = handle.read().lower()
        for forbidden in ("password", "api_key", "token"):
            self.assertNotIn(forbidden, text)

    def test_suppressed_lead_is_flagged_in_export(self):
        run(["suppress", "--destination", "hello@example-dental.test", "--reason", "opt_out"], self.home)
        again = run(
            ["export", "--campaign", self.fixture.campaign["id"], "--out", str(Path(self.tmp.name) / "out2")],
            self.home,
        )
        row = self.rows(again.data["leads"])[0]
        self.assertEqual(row["suppressed"], "yes")
        self.assertEqual(row["suppression_reason"], "opt_out")


if __name__ == "__main__":
    unittest.main()
