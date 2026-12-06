import tempfile
import unittest
from pathlib import Path

from support import connect, run, sent_thread


class JobRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.fixture = sent_thread(self.home)
        created = run(
            [
                "followups",
                "create",
                "--opportunity",
                self.fixture.opportunity_id,
                "--delay-hours",
                "0",
            ],
            self.home,
        )
        assert created.code == 0, created.out + created.err
        self.followup_id = created.data["followup"]["id"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_due_job_runs_once_and_readies_the_followup(self):
        listed = run(["jobs", "due"], self.home)
        self.assertEqual(len(listed.data["due"]), 1)
        self.assertEqual(listed.data["due"][0]["job_type"], "followup.remind")

        result = run(["jobs", "run"], self.home)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(len(result.data["ran"]), 1)
        self.assertEqual(result.data["ran"][0]["status"], "done")

        second = run(["jobs", "run"], self.home)
        self.assertEqual(second.data["ran"], [])

        conn = connect(self.home)
        followup = conn.execute("SELECT status FROM followups WHERE id = ?", (self.followup_id,)).fetchone()
        job = conn.execute("SELECT status, attempts FROM jobs").fetchone()
        conn.close()
        self.assertEqual(followup["status"], "ready")
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["attempts"], 1)

    def test_dry_run_claims_nothing(self):
        result = run(["jobs", "run", "--dry-run"], self.home)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(len(result.data["would_run"]), 1)

        conn = connect(self.home)
        status = conn.execute("SELECT status FROM jobs").fetchone()["status"]
        conn.close()
        self.assertEqual(status, "pending")
        self.assertEqual(run(["jobs", "due"], self.home).data["due"][0]["attempts"], 0)

    def test_expired_lease_is_reclaimed(self):
        self.assertEqual(len(run(["jobs", "run"], self.home).data["ran"]), 1)

        conn = connect(self.home)
        conn.execute(
            "UPDATE jobs SET status = 'running', lease_until = ?",
            ("2000-01-01T00:00:00+00:00",),
        )
        conn.close()

        stalled = run(["jobs", "due"], self.home)
        self.assertEqual(len(stalled.data["stalled"]), 1)

        result = run(["jobs", "run"], self.home)
        self.assertEqual(len(result.data["ran"]), 1)
        self.assertEqual(result.data["ran"][0]["attempts"], 2)

        conn = connect(self.home)
        job = conn.execute("SELECT status FROM jobs").fetchone()
        followup = conn.execute("SELECT status FROM followups WHERE id = ?", (self.followup_id,)).fetchone()
        conn.close()
        self.assertEqual(job["status"], "done")
        self.assertEqual(followup["status"], "ready")

    def test_unknown_job_type_fails_with_its_error_recorded(self):
        conn = connect(self.home)
        conn.execute(
            "INSERT INTO jobs (id, job_type, due_at, payload_json, attempts, status, created_at)"
            " VALUES ('job_manual', 'nope', ?, '{}', 0, 'pending', ?)",
            ("2000-01-01T00:00:00+00:00", "2000-01-01T00:00:00+00:00"),
        )
        conn.close()

        result = run(["jobs", "run", "--type", "nope"], self.home)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["ran"][0]["status"], "failed")
        self.assertIn("no handler", result.data["ran"][0]["error"])

        conn = connect(self.home)
        job = conn.execute("SELECT status, last_error FROM jobs WHERE id = 'job_manual'").fetchone()
        conn.close()
        self.assertEqual(job["status"], "failed")
        self.assertIn("no handler", job["last_error"])


if __name__ == "__main__":
    unittest.main()
