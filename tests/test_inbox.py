import tempfile
import unittest
from email import message_from_bytes, policy
from pathlib import Path

from support import (
    campaign,
    connect,
    receive,
    reply_message,
    sent_thread,
    write_mbox,
)

from acq import inbox


def status_for(raw):
    return inbox.delivery_status(message_from_bytes(raw.encode("utf-8"), policy=policy.default))


class InboxSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.fixture = sent_thread(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def test_in_reply_to_threads_to_the_sent_message(self):
        data = receive(
            self.home,
            self.fixture.campaign["id"],
            [reply_message(in_reply_to=self.fixture.provider_id)],
        )
        self.assertEqual(data["new"], 1)
        self.assertEqual(data["matched"], 1)
        self.assertEqual(data["unmatched"], 0)

        conn = connect(self.home)
        reply = conn.execute("SELECT * FROM replies").fetchone()
        self.assertEqual(reply["opportunity_id"], self.fixture.opportunity_id)
        self.assertIsNone(reply["classification"])
        stage = conn.execute("SELECT stage FROM opportunities").fetchone()["stage"]
        inbox_row = conn.execute("SELECT * FROM inbox_messages").fetchone()
        conn.close()

        self.assertEqual(stage, "REPLIED")
        self.assertEqual(inbox_row["reply_id"], reply["id"])
        self.assertTrue(Path(inbox_row["raw_path"]).exists())

    def test_auto_submitted_reply_is_recorded_without_moving_the_stage(self):
        data = receive(
            self.home,
            self.fixture.campaign["id"],
            [
                reply_message(
                    in_reply_to=self.fixture.provider_id,
                    headers={"Auto-Submitted": "auto-replied"},
                )
            ],
        )
        self.assertEqual(data["auto_submitted"], 1)

        conn = connect(self.home)
        reply = conn.execute("SELECT * FROM replies").fetchone()
        stage = conn.execute("SELECT stage FROM opportunities").fetchone()["stage"]
        conn.close()
        self.assertEqual(reply["auto_submitted"], 1)
        self.assertEqual(stage, "CONTACTED")

    def test_unknown_sender_is_kept_with_the_reason_it_did_not_match(self):
        data = receive(
            self.home,
            self.fixture.campaign["id"],
            [reply_message(from_email="stranger@elsewhere.test", message_id="<in-2@elsewhere.test>")],
        )
        self.assertEqual(data["unmatched"], 1)
        self.assertIn("not a known contact", data["unmatched_messages"][0]["reason"])

        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM replies").fetchone()["n"], 0)
        row = conn.execute("SELECT reply_id, unmatched_reason FROM inbox_messages").fetchone()
        stage = conn.execute("SELECT stage FROM opportunities").fetchone()["stage"]
        conn.close()
        self.assertIsNone(row["reply_id"])
        self.assertIn("not a known contact", row["unmatched_reason"])
        self.assertEqual(stage, "CONTACTED")

    def test_second_sync_of_the_same_mailbox_changes_nothing(self):
        message = reply_message(in_reply_to=self.fixture.provider_id)
        first = receive(self.home, self.fixture.campaign["id"], [message])
        second = receive(self.home, self.fixture.campaign["id"], [message])
        self.assertEqual(first["new"], 1)
        self.assertEqual(second["new"], 0)
        self.assertEqual(second["duplicates"], 1)

        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM replies").fetchone()["n"], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM inbox_messages").fetchone()["n"], 1)
        conn.close()

    def test_delivery_failure_marks_the_opportunity_bounced(self):
        data = receive(
            self.home,
            self.fixture.campaign["id"],
            [
                {
                    "from": "MAILER-DAEMON@mail.example.test",
                    "to": "dana@studio.test",
                    "subject": "Undeliverable: Quick question about booking",
                    "body": "The mailbox does not exist.",
                    "message_id": "<dsn-1@mail.example.test>",
                    "in_reply_to": self.fixture.provider_id,
                    "headers": {"X-Failed-Recipients": "hello@example-dental.test"},
                }
            ],
        )
        self.assertEqual(data["bounces"], 1)

        conn = connect(self.home)
        reply = conn.execute("SELECT * FROM replies").fetchone()
        stage = conn.execute("SELECT stage FROM opportunities").fetchone()["stage"]
        conn.close()
        self.assertEqual(reply["delivery_status"], "failed")
        self.assertEqual(stage, "BOUNCED")

    def test_unmatched_mail_is_retried_on_the_next_sync(self):
        other = campaign(self.home, niche="veterinary clinic", location="Davao City")
        message = reply_message(message_id="<in-4@example-dental.test>")

        wrong_scope = receive(self.home, other["id"], [message])
        self.assertEqual(wrong_scope["unmatched"], 1)
        self.assertIn("another campaign", wrong_scope["unmatched_messages"][0]["reason"])

        right_scope = receive(self.home, self.fixture.campaign["id"], [message])
        self.assertEqual(right_scope["duplicates"], 1)
        self.assertEqual(right_scope["matched"], 1)

        conn = connect(self.home)
        reply = conn.execute("SELECT * FROM replies").fetchone()
        inbox_row = conn.execute("SELECT * FROM inbox_messages").fetchone()
        conn.close()
        self.assertEqual(inbox_row["reply_id"], reply["id"])
        self.assertIsNone(inbox_row["unmatched_reason"])

    def test_mail_sent_by_the_campaign_identity_is_skipped(self):
        own = campaign(self.home, sender_identity="dana@studio.test")
        data = receive(
            self.home,
            own["id"],
            [
                reply_message(
                    from_email="dana@studio.test",
                    message_id="<own-1@studio.test>",
                )
            ],
        )
        self.assertEqual(data["own_messages"], 1)
        self.assertEqual(data["new"], 0)

    def test_unmatched_mail_for_another_campaign_stays_out(self):
        other = campaign(self.home, niche="veterinary clinic", location="Davao City")
        data = receive(
            self.home,
            other["id"],
            [reply_message(message_id="<in-3@example-dental.test>")],
        )
        self.assertEqual(data["unmatched"], 1)
        self.assertIn("another campaign", data["unmatched_messages"][0]["reason"])


class DeliveryStatusTests(unittest.TestCase):
    def test_permanent_failure_is_failed(self):
        raw = (
            "From: MAILER-DAEMON@mail.example.test\n"
            "To: dana@studio.test\n"
            "Subject: Delivery Status Notification\n"
            "MIME-Version: 1.0\n"
            'Content-Type: multipart/report; report-type=delivery-status; boundary="b"\n'
            "\n--b\nContent-Type: text/plain\n\nthe mailbox does not exist\n"
            "\n--b\nContent-Type: message/delivery-status\n\n"
            "Reporting-MTA: dns; mail.example.test\n\n"
            "Final-Recipient: rfc822; hello@example-dental.test\n"
            "Action: failed\n"
            "Status: 5.1.1\n"
            "\n--b--\n"
        )
        self.assertEqual(status_for(raw), "failed")

    def test_transient_delay_is_delayed(self):
        raw = (
            "From: MAILER-DAEMON@mail.example.test\n"
            "To: dana@studio.test\n"
            "Subject: Delivery Status Notification (Delay)\n"
            "MIME-Version: 1.0\n"
            'Content-Type: multipart/report; report-type=delivery-status; boundary="b"\n'
            "\n--b\nContent-Type: text/plain\n\nstill trying\n"
            "\n--b\nContent-Type: message/delivery-status\n\n"
            "Final-Recipient: rfc822; hello@example-dental.test\n"
            "Action: delayed\n"
            "Status: 4.2.2\n"
            "\n--b--\n"
        )
        self.assertEqual(status_for(raw), "delayed")


if __name__ == "__main__":
    unittest.main()
