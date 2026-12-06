import tempfile
import unittest
from pathlib import Path

from support import (
    approved_setup,
    connect,
    receive,
    reply_message,
    run,
    sent_thread,
)

from acq.config import Workspace


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.fixture = sent_thread(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def create(self, *extra):
        return run(
            ["followups", "create", "--opportunity", self.fixture.opportunity_id, *extra],
            self.home,
        )

    def test_followup_is_scheduled_with_a_reminder_job(self):
        result = self.create("--delay-hours", "0")
        self.assertEqual(result.code, 0, result.out + result.err)
        followup = result.data["followup"]
        self.assertEqual(followup["sequence_index"], 1)
        self.assertEqual(followup["status"], "pending")

        due = run(["followups", "due"], self.home)
        self.assertEqual(due.data["count"], 1)
        self.assertEqual(due.data["followups"][0]["business_name"], "Example Dental Studio")

        conn = connect(self.home)
        job = conn.execute("SELECT * FROM jobs").fetchone()
        conn.close()
        self.assertEqual(job["job_type"], "followup.remind")
        self.assertEqual(job["status"], "pending")

    def test_future_followup_is_not_due_yet(self):
        self.assertEqual(self.create("--delay-hours", "72").code, 0)
        self.assertEqual(run(["followups", "due"], self.home).data["count"], 0)
        self.assertEqual(run(["followups", "due", "--all"], self.home).data["count"], 1)

    def test_followup_needs_an_accepted_first_message(self):
        other_home = Path(self.tmp.name) / "unsent"
        approved_setup(other_home)
        conn = connect(other_home)
        opportunity_id = conn.execute("SELECT id FROM opportunities").fetchone()["id"]
        conn.close()
        result = run(["followups", "create", "--opportunity", opportunity_id], other_home)
        self.assertEqual(result.code, 3)
        self.assertIn("APPROVED_TO_SEND", result.data["error"]["message"])

    def test_configured_limit_stops_the_second_followup(self):
        workspace = Workspace(self.home)
        settings = workspace.load_config()
        settings["max_followups"] = 1
        workspace.write_config(settings)

        self.assertEqual(self.create("--delay-hours", "0").code, 0)
        blocked = self.create("--delay-hours", "0")
        self.assertEqual(blocked.code, 3)
        self.assertIn("max_followups", blocked.data["error"]["message"])

    def test_reply_cancels_the_pending_followup_and_its_job(self):
        created = self.create("--delay-hours", "0")
        self.assertEqual(created.code, 0, created.out + created.err)
        followup_id = created.data["followup"]["id"]

        data = receive(
            self.home,
            self.fixture.campaign["id"],
            [reply_message(in_reply_to=self.fixture.provider_id)],
        )
        self.assertEqual(data["matched"], 1)

        conn = connect(self.home)
        followup = conn.execute("SELECT status FROM followups WHERE id = ?", (followup_id,)).fetchone()
        job = conn.execute("SELECT status FROM jobs").fetchone()
        conn.close()
        self.assertEqual(followup["status"], "cancelled")
        self.assertEqual(job["status"], "cancelled")

    def test_auto_reply_leaves_the_followup_pending(self):
        created = self.create("--delay-hours", "0")
        followup_id = created.data["followup"]["id"]
        receive(
            self.home,
            self.fixture.campaign["id"],
            [
                reply_message(
                    in_reply_to=self.fixture.provider_id,
                    headers={"Auto-Submitted": "auto-replied"},
                )
            ],
        )
        conn = connect(self.home)
        status = conn.execute(
            "SELECT status FROM followups WHERE id = ?", (followup_id,)
        ).fetchone()["status"]
        conn.close()
        self.assertEqual(status, "pending")


if __name__ == "__main__":
    unittest.main()
