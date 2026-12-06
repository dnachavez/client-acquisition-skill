import tempfile
import unittest
from pathlib import Path

from support import campaign, connect, contact, init, lead, run


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        init(self.home)
        self.cmp = campaign(self.home)
        self.record = {
            "name": "Example Dental Studio",
            "domain": "example-dental.test",
            "email": "hello@example-dental.test",
            "city": "Cebu City",
            "country_code": "PH",
        }
        added = lead(self.home, self.cmp["id"], self.record)
        self.business_id = added.data["results"][0]["business_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def score(self):
        result = run(["leads", "score", "--campaign", self.cmp["id"]], self.home)
        self.assertEqual(result.code, 0, result.out + result.err)
        return result.data["leads"][0]

    def research(self, argv_extra):
        return run(
            ["research", "add", "--business", self.business_id] + argv_extra, self.home
        )

    def test_observed_need_cites_evidence(self):
        added = self.research(
            [
                "--claim",
                "Homepage offers booking by telephone only; no online form.",
                "--source-url",
                "https://example-dental.test/",
                "--field",
                "need",
            ]
        )
        self.assertEqual(added.code, 0, added.out + added.err)
        scored = self.score()
        self.assertGreater(scored["components"]["observed_need"], 0)
        self.assertEqual(scored["components"]["niche_fit"], 0.6)
        self.assertGreater(scored["score"], 0)
        self.assertGreater(scored["confidence"], 0)

        conn = connect(self.home)
        evidence = conn.execute(
            "SELECT evidence_json FROM lead_scores WHERE business_id = ?", (self.business_id,)
        ).fetchone()
        conn.close()
        self.assertTrue(evidence["evidence_json"])

    def test_hypothesis_does_not_raise_the_score(self):
        before = self.score()
        added = self.research(
            [
                "--type",
                "hypothesis",
                "--claim",
                "Online booking would probably reduce phone workload.",
                "--basis",
                "ev_does_not_exist",
            ]
        )
        self.assertNotEqual(added.code, 0)
        self.assertEqual(added.data["error"]["code"], "not_found")

        with_fact = self.research(
            [
                "--claim",
                "Site lists a single phone number on every page.",
                "--source-url",
                "https://example-dental.test/",
                "--field",
                "observation",
            ]
        )
        fact_id = with_fact.data["id"]
        hypothesis = self.research(
            [
                "--type",
                "hypothesis",
                "--claim",
                "Online booking could reduce phone load.",
                "--basis",
                fact_id,
            ]
        )
        self.assertEqual(hypothesis.code, 0, hypothesis.out + hypothesis.err)
        after = self.score()
        conn = connect(self.home)
        hypotheses = conn.execute("SELECT COUNT(*) AS n FROM hypotheses").fetchone()["n"]
        conn.close()
        self.assertEqual(hypotheses, 1)
        self.assertEqual(before["components"]["observed_need"], 0)
        self.assertGreater(after["components"]["observed_need"], 0)

    def test_verified_contact_raises_contactability(self):
        added = lead(
            self.home,
            self.cmp["id"],
            {"name": "Phone Only Dental", "domain": "phoneonly.test", "city": "Cebu City"},
        )
        business_id = added.data["results"][0]["business_id"]
        self.assertIsNone(added.data["results"][0]["contact_id"])

        def score_for():
            rows = self.score_all()
            return [row for row in rows if row["business_id"] == business_id][0]

        before = score_for()
        self.assertEqual(before["components"]["contactability"], 0)
        contact(self.home, business_id, email="desk@phoneonly.test")
        after = score_for()
        self.assertEqual(after["components"]["contactability"], 1.0)
        self.assertGreater(after["score"], before["score"])

    def score_all(self):
        result = run(["leads", "score", "--campaign", self.cmp["id"]], self.home)
        self.assertEqual(result.code, 0, result.out + result.err)
        return result.data["leads"]

    def test_location_outside_campaign_scores_zero(self):
        second = campaign(self.home, location="Davao City", name="davao")
        added = lead(self.home, second["id"], self.record)
        business_id = added.data["results"][0]["business_id"]
        result = run(["leads", "score", "--campaign", second["id"]], self.home)
        scored = [row for row in result.data["leads"] if row["business_id"] == business_id][0]
        self.assertEqual(scored["components"]["location_fit"], 0.0)


if __name__ == "__main__":
    unittest.main()
