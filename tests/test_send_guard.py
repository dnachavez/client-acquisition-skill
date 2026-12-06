import json
import tempfile
import unittest
from pathlib import Path

from support import (
    FailingAdapter,
    SpyAdapter,
    approved_setup,
    campaign,
    connect,
    contact,
    draft,
    init,
    lead,
    run,
)


class SendGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        SpyAdapter.calls = []
        FailingAdapter.calls = 0

    def tearDown(self):
        self.tmp.cleanup()

    def send(self, draft_id, key=None, adapter="spy", dry_run=False):
        argv = ["outreach", "send", "--draft", draft_id, "--adapter", adapter]
        if key:
            argv.extend(["--idempotency-key", key])
        if dry_run:
            argv.append("--dry-run")
        return run(argv, self.home)

    def test_approved_verified_unsuppressed_send_reaches_the_adapter_once(self):
        fixture = approved_setup(self.home)
        result = self.send(fixture.draft_id)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["status"], "ACCEPTED")
        self.assertEqual(len(SpyAdapter.calls), 1)

        conn = connect(self.home)
        message = conn.execute("SELECT status, provider_id FROM messages").fetchone()
        stage = conn.execute("SELECT stage FROM opportunities").fetchone()["stage"]
        conn.close()
        self.assertEqual(message["status"], "ACCEPTED")
        self.assertEqual(message["provider_id"], "spy:1")
        self.assertEqual(stage, "CONTACTED")

    def test_unapproved_draft_never_calls_the_adapter(self):
        init(self.home)
        cmp = campaign(self.home)
        added = lead(
            self.home,
            cmp["id"],
            {
                "name": "Example Dental Studio",
                "domain": "example-dental.test",
                "email": "hello@example-dental.test",
                "city": "Cebu City",
            },
        )
        row = added.data["results"][0]
        created = draft(self.home, row["opportunity_id"], row["contact_id"])
        result = self.send(created.data["draft"]["id"])
        self.assertEqual(result.code, 3)
        self.assertEqual(len(SpyAdapter.calls), 0)
        self.assertIn("no approval", result.data["error"]["message"])

    def test_editing_after_approval_voids_the_approval(self):
        fixture = approved_setup(self.home)
        edited = run(
            [
                "outreach",
                "draft-record",
                "--opportunity",
                fixture.opportunity_id,
                "--contact",
                fixture.contact_id,
                "--subject",
                "Quick question about booking",
                "--body-file",
                "-",
                "--draft",
                fixture.draft_id,
            ],
            self.home,
            stdin="Completely different body.\n",
        )
        self.assertEqual(edited.code, 0, edited.err)
        self.assertNotEqual(edited.data["draft"]["body_hash"], None)

        result = self.send(fixture.draft_id)
        self.assertEqual(result.code, 3)
        self.assertEqual(len(SpyAdapter.calls), 0)

    def test_approved_send_is_allowed_again_after_reapproval(self):
        fixture = approved_setup(self.home)
        run(
            [
                "outreach",
                "draft-record",
                "--opportunity",
                fixture.opportunity_id,
                "--contact",
                fixture.contact_id,
                "--subject",
                "Quick question about booking",
                "--body-file",
                "-",
                "--draft",
                fixture.draft_id,
            ],
            self.home,
            stdin="Edited body.\n",
        )
        reapproved = run(
            ["outreach", "approve", "--draft", fixture.draft_id, "--by", "tester"], self.home
        )
        self.assertEqual(reapproved.code, 0, reapproved.err)
        result = self.send(fixture.draft_id)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(len(SpyAdapter.calls), 1)

    def test_dry_run_writes_nothing_and_calls_no_adapter(self):
        fixture = approved_setup(self.home)
        result = self.send(fixture.draft_id, dry_run=True)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertTrue(result.data["dry_run"])
        self.assertEqual(len(SpyAdapter.calls), 0)
        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM idempotency").fetchone()["n"], 0)
        conn.close()

    def test_idempotency_key_replays_without_a_second_send(self):
        fixture = approved_setup(self.home)
        first = self.send(fixture.draft_id, key="opp-initial-1")
        second = self.send(fixture.draft_id, key="opp-initial-1")
        self.assertEqual(first.code, 0, first.err)
        self.assertEqual(second.code, 0, second.err)
        self.assertTrue(second.data["replay"])
        self.assertEqual(second.data["message_id"], first.data["message_id"])
        self.assertEqual(len(SpyAdapter.calls), 1)

        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"], 1)
        conn.close()

    def test_idempotency_key_reuse_for_different_content_conflicts(self):
        fixture = approved_setup(self.home)
        self.send(fixture.draft_id, key="opp-initial-2")
        run(
            [
                "outreach",
                "draft-record",
                "--opportunity",
                fixture.opportunity_id,
                "--contact",
                fixture.contact_id,
                "--subject",
                "A different subject",
                "--body-file",
                "-",
                "--draft",
                fixture.draft_id,
            ],
            self.home,
            stdin="Different body.\n",
        )
        run(["outreach", "approve", "--draft", fixture.draft_id, "--by", "tester"], self.home)
        reused = self.send(fixture.draft_id, key="opp-initial-2")
        self.assertEqual(reused.code, 6)
        self.assertEqual(reused.data["error"]["code"], "conflict")
        self.assertEqual(len(SpyAdapter.calls), 1)

    def test_inferred_contact_requires_explicit_config_and_flag(self):
        init(self.home)
        cmp = campaign(self.home)
        added = lead(
            self.home,
            cmp["id"],
            {
                "name": "Inferred Dental",
                "domain": "inferred-dental.test",
                "city": "Cebu City",
            },
        )
        business_id = added.data["results"][0]["business_id"]
        made = contact(self.home, business_id, verification="unverified_inference")
        self.assertNotEqual(made.code, 0)
        self.assertEqual(made.data["error"]["field"], "--pattern-note")

        made = run(
            [
                "contact",
                "add",
                "--business",
                business_id,
                "--email",
                "guess@inferred-dental.test",
                "--verification",
                "unverified_inference",
                "--pattern-note",
                "site lists firstname@domain for staff",
                "--source-url",
                "https://inferred-dental.test/team",
            ],
            self.home,
        )
        self.assertEqual(made.code, 0, made.out + made.err)

        opportunity_id = added.data["results"][0]["opportunity_id"]
        contact_id = made.data["contact"]["id"]
        created = draft(self.home, opportunity_id, contact_id)

        blocked = run(
            [
                "outreach",
                "approve",
                "--draft",
                created.data["draft"]["id"],
                "--by",
                "tester",
                "--accept-inferred",
            ],
            self.home,
        )
        self.assertEqual(blocked.code, 3)
        self.assertIn("inferred", blocked.data["error"]["message"])

        from support import connect as _connect
        from acq import config as acq_config
        from acq.config import Workspace

        ws = Workspace(self.home)
        cfg = ws.load_config()
        cfg["allow_guessed_contacts"] = True
        ws.write_config(cfg)

        approved = run(
            [
                "outreach",
                "approve",
                "--draft",
                created.data["draft"]["id"],
                "--by",
                "tester",
                "--accept-inferred",
            ],
            self.home,
        )
        self.assertEqual(approved.code, 0, approved.out + approved.err)
        result = self.send(created.data["draft"]["id"])
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(len(SpyAdapter.calls), 1)

    def test_campaign_without_jurisdiction_cannot_send(self):
        init(self.home)
        cmp = campaign(self.home, omit_jurisdiction=True)
        added = lead(
            self.home,
            cmp["id"],
            {
                "name": "No Jurisdiction Dental",
                "domain": "nj.test",
                "email": "hi@nj.test",
                "city": "Cebu City",
            },
        )
        row = added.data["results"][0]
        created = draft(self.home, row["opportunity_id"], row["contact_id"])
        run(["outreach", "approve", "--draft", created.data["draft"]["id"], "--by", "t"], self.home)
        result = self.send(created.data["draft"]["id"])
        self.assertEqual(result.code, 3)
        self.assertIn("target_jurisdiction", json.dumps(result.data["error"]))
        self.assertEqual(len(SpyAdapter.calls), 0)

    def test_adapter_failure_records_unknown_and_never_retries(self):
        fixture = approved_setup(self.home)
        result = self.send(fixture.draft_id, adapter="failing", key="uncertain-1")
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["status"], "UNKNOWN")
        self.assertEqual(FailingAdapter.calls, 1)

        listed = run(["outreach", "reconcile", "--list"], self.home)
        self.assertEqual(len(listed.data["unresolved"]), 1)
        message_id = listed.data["unresolved"][0]["id"]

        missing_note = run(
            ["outreach", "reconcile", "--message", message_id, "--outcome", "accepted"], self.home
        )
        self.assertEqual(missing_note.code, 2)

        resolved = run(
            [
                "outreach",
                "reconcile",
                "--message",
                message_id,
                "--outcome",
                "accepted",
                "--note",
                "checked the sent folder; message left the outbox",
            ],
            self.home,
        )
        self.assertEqual(resolved.code, 0, resolved.out + resolved.err)
        self.assertEqual(resolved.data["status"], "ACCEPTED")

        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"], 1)
        conn.close()
        self.assertEqual(FailingAdapter.calls, 1, "reconcile must never send again")

    def test_conflicting_contact_business_is_rejected(self):
        fixture = approved_setup(self.home)
        added = lead(
            self.home,
            fixture.campaign["id"],
            {"name": "Other Dental", "domain": "other-dental.test", "city": "Cebu City"},
        )
        other = added.data["results"][0]
        result = run(
            [
                "outreach",
                "draft-record",
                "--opportunity",
                other["opportunity_id"],
                "--contact",
                fixture.contact_id,
                "--subject",
                "Hello",
                "--body-file",
                "-",
            ],
            self.home,
            stdin="body\n",
        )
        self.assertEqual(result.code, 3)
        self.assertIn("does not belong", result.data["error"]["message"])


if __name__ == "__main__":
    unittest.main()
