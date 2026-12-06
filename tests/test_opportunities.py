import tempfile
import unittest
from pathlib import Path

from support import connect, receive, reply_message, run, sent_thread


class OpportunityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.fixture = sent_thread(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def interested(self):
        data = receive(
            self.home,
            self.fixture.campaign["id"],
            [reply_message(in_reply_to=self.fixture.provider_id)],
        )
        reply_id = data["replies"][0]
        result = run(
            ["replies", "classify", "--reply", reply_id, "--class", "POSITIVE_INTEREST"],
            self.home,
        )
        self.assertEqual(result.code, 0, result.out + result.err)
        return reply_id

    def test_show_returns_everything_known_about_the_opportunity(self):
        result = run(["opportunities", "show", "--id", self.fixture.opportunity_id], self.home)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["business"]["canonical_name"], "Example Dental Studio")
        self.assertEqual(len(result.data["contacts"]), 1)
        self.assertEqual(len(result.data["messages"]), 1)
        self.assertEqual(result.data["opportunity"]["stage"], "CONTACTED")

    def test_judgment_transition_requires_evidence(self):
        self.interested()
        blocked = run(
            [
                "opportunities",
                "transition",
                "--id",
                self.fixture.opportunity_id,
                "--stage",
                "QUALIFIED",
                "--reason",
                "asked about pricing",
            ],
            self.home,
        )
        self.assertEqual(blocked.code, 3)
        self.assertEqual(blocked.data["error"]["field"], "--evidence")

    def test_evidence_from_another_business_is_refused(self):
        self.interested()
        missing = run(
            [
                "opportunities",
                "transition",
                "--id",
                self.fixture.opportunity_id,
                "--stage",
                "QUALIFIED",
                "--evidence",
                "ev_not_real",
            ],
            self.home,
        )
        self.assertEqual(missing.code, 4)

    def test_transition_with_evidence_is_recorded(self):
        self.interested()
        conn = connect(self.home)
        evidence_id = conn.execute("SELECT id FROM business_evidence LIMIT 1").fetchone()["id"]
        conn.close()

        result = run(
            [
                "opportunities",
                "transition",
                "--id",
                self.fixture.opportunity_id,
                "--stage",
                "QUALIFIED",
                "--reason",
                "asked for a proposal",
                "--evidence",
                evidence_id,
            ],
            self.home,
        )
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["stage"], "QUALIFIED")

    def test_illegal_transition_conflicts(self):
        self.interested()
        result = run(
            [
                "opportunities",
                "transition",
                "--id",
                self.fixture.opportunity_id,
                "--stage",
                "WON",
            ],
            self.home,
        )
        self.assertEqual(result.code, 6)
        self.assertEqual(result.data["error"]["code"], "conflict")

    def test_unknown_opportunity_is_not_found(self):
        result = run(["opportunities", "show", "--id", "opp_missing"], self.home)
        self.assertEqual(result.code, 4)


if __name__ == "__main__":
    unittest.main()
