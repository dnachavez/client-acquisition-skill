import tempfile
import unittest
from pathlib import Path

from support import booked, connect, qualified, run


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.source = Path(self.tmp.name) / "proposal.md"
        self.source.write_text("# Scope\n\nBooking automation for March.\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def create(self, fixture, amount="45000"):
        argv = [
            "proposals",
            "create",
            "--opportunity",
            fixture.opportunity_id,
            "--file",
            str(self.source),
        ]
        if amount:
            argv += ["--amount", amount, "--terms", "50% on signature"]
        return run(argv, self.home)

    def sent_proposal(self, fixture):
        created = self.create(fixture)
        self.assertEqual(created.code, 0, created.out + created.err)
        proposal_id = created.data["proposal"]["id"]
        marked = run(
            [
                "proposals",
                "mark-sent",
                "--proposal",
                proposal_id,
                "--message",
                fixture.message_id,
            ],
            self.home,
        )
        self.assertEqual(marked.code, 0, marked.out + marked.err)
        return proposal_id

    def test_create_writes_a_version_and_moves_the_stage(self):
        fixture = booked(self.home)
        result = self.create(fixture)
        self.assertEqual(result.code, 0, result.out + result.err)
        proposal = result.data["proposal"]
        self.assertEqual(proposal["version"], 1)
        self.assertEqual(proposal["status"], "draft")
        self.assertEqual(proposal["amount"], 45000)
        artifact = Path(proposal["artifact_path"])
        self.assertTrue(artifact.exists())
        self.assertEqual(
            artifact.read_text(encoding="utf-8"), self.source.read_text(encoding="utf-8")
        )
        self.assertTrue(str(artifact).startswith(str(self.home / "proposals")))

        shown = run(["opportunities", "show", "--id", fixture.opportunity_id], self.home)
        self.assertEqual(shown.data["opportunity"]["stage"], "PROPOSAL_DRAFT")

    def test_a_second_proposal_points_at_revise(self):
        fixture = booked(self.home)
        self.assertEqual(self.create(fixture).code, 0)
        again = self.create(fixture)
        self.assertEqual(again.code, 3)
        self.assertIn("revise", again.data["error"]["next_command"])

    def test_a_proposal_without_a_meeting_is_refused(self):
        fixture = qualified(self.home)
        result = self.create(fixture)
        self.assertEqual(result.code, 3)
        self.assertEqual(result.data["error"]["field"], "--opportunity")
        self.assertIn("QUALIFIED", result.data["error"]["message"])

    def test_revise_supersedes_the_previous_version(self):
        fixture = booked(self.home)
        first = self.create(fixture).data["proposal"]
        self.source.write_text("# Scope v2\n\nAdded the reminder flow.\n", encoding="utf-8")
        revised = run(
            ["proposals", "revise", "--proposal", first["id"], "--file", str(self.source)],
            self.home,
        )
        self.assertEqual(revised.code, 0, revised.out + revised.err)
        second = revised.data["proposal"]
        self.assertEqual(second["version"], 2)
        self.assertEqual(second["status"], "draft")
        self.assertEqual(second["amount"], first["amount"])

        conn = connect(self.home)
        old = conn.execute(
            "SELECT status, superseded_at FROM proposals WHERE id = ?", (first["id"],)
        ).fetchone()
        conn.close()
        self.assertEqual(old["status"], "superseded")
        self.assertIsNotNone(old["superseded_at"])

    def test_mark_sent_needs_a_message_or_an_approval(self):
        fixture = booked(self.home)
        created = self.create(fixture).data["proposal"]
        result = run(["proposals", "mark-sent", "--proposal", created["id"]], self.home)
        self.assertEqual(result.code, 3)
        self.assertEqual(result.data["error"]["field"], "--message")

    def test_mark_sent_refuses_an_unknown_message(self):
        fixture = booked(self.home)
        created = self.create(fixture).data["proposal"]
        result = run(
            ["proposals", "mark-sent", "--proposal", created["id"], "--message", "msg_missing"],
            self.home,
        )
        self.assertEqual(result.code, 4)

    def test_mark_sent_with_an_accepted_message_moves_the_stage(self):
        fixture = booked(self.home)
        proposal_id = self.sent_proposal(fixture)
        shown = run(["opportunities", "show", "--id", fixture.opportunity_id], self.home)
        self.assertEqual(shown.data["opportunity"]["stage"], "PROPOSAL_SENT")
        listing = run(
            ["proposals", "list", "--opportunity", fixture.opportunity_id], self.home
        )
        self.assertEqual(listing.data["proposals"][0]["id"], proposal_id)
        self.assertEqual(listing.data["proposals"][0]["status"], "sent")
        self.assertIsNotNone(listing.data["proposals"][0]["sent_at"])

    def test_marking_a_sent_proposal_again_conflicts(self):
        fixture = booked(self.home)
        proposal_id = self.sent_proposal(fixture)
        again = run(
            [
                "proposals",
                "mark-sent",
                "--proposal",
                proposal_id,
                "--message",
                fixture.message_id,
            ],
            self.home,
        )
        self.assertEqual(again.code, 6)

    def test_win_records_value_and_closes_the_proposal(self):
        fixture = booked(self.home)
        proposal_id = self.sent_proposal(fixture)
        result = run(
            [
                "opportunities",
                "win",
                "--id",
                fixture.opportunity_id,
                "--value",
                "45000",
                "--reason",
                "signed the March scope",
                "--evidence",
                fixture.evidence_id,
            ],
            self.home,
        )
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["stage"], "WON")
        shown = run(["opportunities", "show", "--id", fixture.opportunity_id], self.home)
        self.assertEqual(shown.data["opportunity"]["value_estimate"], 45000)
        conn = connect(self.home)
        status = conn.execute(
            "SELECT status FROM proposals WHERE id = ?", (proposal_id,)
        ).fetchone()["status"]
        conn.close()
        self.assertEqual(status, "won")

    def test_loss_marks_the_proposal_lost(self):
        fixture = booked(self.home)
        proposal_id = self.sent_proposal(fixture)
        result = run(
            [
                "opportunities",
                "lose",
                "--id",
                fixture.opportunity_id,
                "--reason",
                "budget moved to Q3",
                "--evidence",
                fixture.evidence_id,
            ],
            self.home,
        )
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["stage"], "LOST")
        conn = connect(self.home)
        status = conn.execute(
            "SELECT status FROM proposals WHERE id = ?", (proposal_id,)
        ).fetchone()["status"]
        conn.close()
        self.assertEqual(status, "lost")

    def test_win_without_evidence_is_refused(self):
        fixture = booked(self.home)
        self.sent_proposal(fixture)
        result = run(["opportunities", "win", "--id", fixture.opportunity_id], self.home)
        self.assertEqual(result.code, 3)
        self.assertEqual(result.data["error"]["field"], "--evidence")


if __name__ == "__main__":
    unittest.main()
