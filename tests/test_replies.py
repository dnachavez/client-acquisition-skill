import tempfile
import unittest
from pathlib import Path

from support import connect, receive, reply_message, run, sent_thread


class ReplyClassificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.fixture = sent_thread(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def reply_id(self, messages=None):
        data = receive(
            self.home,
            self.fixture.campaign["id"],
            messages or [reply_message(in_reply_to=self.fixture.provider_id)],
        )
        self.assertEqual(data["matched"], 1, data)
        return data["replies"][0]

    def classify(self, reply_id, classification, *extra):
        return run(
            ["replies", "classify", "--reply", reply_id, "--class", classification, *extra],
            self.home,
        )

    def stage(self):
        conn = connect(self.home)
        stage = conn.execute("SELECT stage FROM opportunities").fetchone()["stage"]
        conn.close()
        return stage

    def test_positive_interest_reaches_interested(self):
        reply_id = self.reply_id()
        result = self.classify(reply_id, "POSITIVE_INTEREST", "--confidence", "0.8", "--note", "asked for a call")
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["stage"], "INTERESTED")
        self.assertEqual(self.stage(), "INTERESTED")

        conn = connect(self.home)
        reply = conn.execute("SELECT * FROM replies WHERE id = ?", (reply_id,)).fetchone()
        conn.close()
        self.assertEqual(reply["classification"], "POSITIVE_INTEREST")
        self.assertAlmostEqual(reply["confidence"], 0.8)
        self.assertIsNotNone(reply["reviewed_at"])

    def test_question_reaches_needs_followup(self):
        reply_id = self.reply_id([reply_message(body="What would that cost?", in_reply_to=self.fixture.provider_id)])
        result = self.classify(reply_id, "QUESTION")
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(self.stage(), "NEEDS_FOLLOWUP")

    def test_auto_reply_cannot_be_classified_as_a_human_reply(self):
        reply_id = self.reply_id(
            [
                reply_message(
                    in_reply_to=self.fixture.provider_id,
                    headers={"Auto-Submitted": "auto-replied"},
                )
            ]
        )
        blocked = self.classify(reply_id, "POSITIVE_INTEREST")
        self.assertEqual(blocked.code, 3)
        self.assertEqual(blocked.data["error"]["field"], "--class")
        self.assertEqual(self.stage(), "CONTACTED")

        allowed = self.classify(reply_id, "AUTO_REPLY")
        self.assertEqual(allowed.code, 0, allowed.out + allowed.err)
        self.assertEqual(self.stage(), "CONTACTED")

    def test_human_reply_cannot_be_classified_as_auto_reply(self):
        reply_id = self.reply_id()
        blocked = self.classify(reply_id, "AUTO_REPLY")
        self.assertEqual(blocked.code, 3)
        self.assertIn("Auto-Submitted", blocked.data["error"]["message"])

    def test_delivery_report_cannot_be_classified_as_interest(self):
        reply_id = self.reply_id(
            [
                {
                    "from": "MAILER-DAEMON@mail.example.test",
                    "to": "dana@studio.test",
                    "subject": "Undeliverable: Quick question",
                    "body": "no such mailbox",
                    "message_id": "<dsn-2@mail.example.test>",
                    "in_reply_to": self.fixture.provider_id,
                    "headers": {"X-Failed-Recipients": "hello@example-dental.test"},
                }
            ]
        )
        blocked = self.classify(reply_id, "POSITIVE_INTEREST")
        self.assertEqual(blocked.code, 3)
        self.assertIn("delivery report", blocked.data["error"]["message"])

        bounced = self.classify(reply_id, "BOUNCE")
        self.assertEqual(bounced.code, 0, bounced.out + bounced.err)
        self.assertEqual(self.stage(), "BOUNCED")

        conn = connect(self.home)
        suppression = conn.execute("SELECT * FROM suppressions").fetchone()
        conn.close()
        self.assertEqual(suppression["destination"], "hello@example-dental.test")
        self.assertEqual(suppression["reason"], "hard bounce")

    def test_bounce_requires_a_delivery_failure(self):
        reply_id = self.reply_id()
        blocked = self.classify(reply_id, "BOUNCE")
        self.assertEqual(blocked.code, 3)
        self.assertIn("permanent delivery failure", blocked.data["error"]["message"])

    def test_opt_out_writes_a_suppression(self):
        reply_id = self.reply_id([reply_message(body="Please stop emailing me.", in_reply_to=self.fixture.provider_id)])
        result = self.classify(reply_id, "OPT_OUT")
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(self.stage(), "OPTED_OUT")

        conn = connect(self.home)
        suppression = conn.execute("SELECT * FROM suppressions").fetchone()
        conn.close()
        self.assertEqual(suppression["destination"], "hello@example-dental.test")
        self.assertEqual(suppression["reason"], "opt-out reply")

    def test_reclassification_needs_the_explicit_flag(self):
        reply_id = self.reply_id()
        self.assertEqual(self.classify(reply_id, "NOT_NOW").code, 0)
        blocked = self.classify(reply_id, "POSITIVE_INTEREST")
        self.assertEqual(blocked.code, 3)
        self.assertEqual(blocked.data["error"]["field"], "--reclassify")

        allowed = self.classify(reply_id, "POSITIVE_INTEREST", "--reclassify")
        self.assertEqual(allowed.code, 0, allowed.out + allowed.err)
        self.assertEqual(self.stage(), "INTERESTED")

    def test_listing_filters_unclassified_replies(self):
        reply_id = self.reply_id()
        listed = run(["replies", "list", "--unclassified"], self.home)
        self.assertEqual([row["id"] for row in listed.data["replies"]], [reply_id])

        self.assertEqual(self.classify(reply_id, "NOT_INTERESTED").code, 0)
        after = run(["replies", "list", "--unclassified"], self.home)
        self.assertEqual(after.data["replies"], [])

        classified = run(["replies", "list", "--classification", "NOT_INTERESTED"], self.home)
        self.assertEqual(len(classified.data["replies"]), 1)
        self.assertEqual(classified.data["replies"][0]["subject"], "Re: Quick question about booking")


if __name__ == "__main__":
    unittest.main()
