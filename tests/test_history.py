import tempfile
import unittest
from pathlib import Path

from support import (
    approved_setup,
    connect,
    receive,
    reply_message,
    run,
    write_mbox,
)


class SentHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.fixture = approved_setup(self.home)
        self.mbox = write_mbox(
            Path(self.tmp.name) / "sent.mbox",
            [
                {
                    "from": "dana@studio.test",
                    "to": "hello@example-dental.test",
                    "subject": "Booking patients after hours",
                    "body": "Hi Maria, one thought about your after-hours bookings.\n",
                    "message_id": "<sent-1@studio.test>",
                }
            ],
        )

    def tearDown(self):
        self.tmp.cleanup()

    def import_history(self):
        return run(
            [
                "leads",
                "import-sent-history",
                "--campaign",
                self.fixture.campaign["id"],
                "--mbox",
                str(self.mbox),
            ],
            self.home,
        )

    def test_import_records_the_message_and_moves_the_stage(self):
        result = self.import_history()
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["imported"], 1)

        conn = connect(self.home)
        message = conn.execute("SELECT * FROM messages").fetchone()
        stage = conn.execute("SELECT stage FROM opportunities").fetchone()["stage"]
        conn.close()
        self.assertEqual(message["status"], "ACCEPTED")
        self.assertEqual(message["provider_id"], "<sent-1@studio.test>")
        self.assertEqual(stage, "CONTACTED")

    def test_imported_message_id_threads_a_later_reply(self):
        self.assertEqual(self.import_history().data["imported"], 1)
        data = receive(
            self.home,
            self.fixture.campaign["id"],
            [
                reply_message(
                    message_id="<in-9@example-dental.test>",
                    in_reply_to="<sent-1@studio.test>",
                )
            ],
        )
        self.assertEqual(data["matched"], 1)

        conn = connect(self.home)
        reply = conn.execute("SELECT * FROM replies").fetchone()
        conn.close()
        self.assertEqual(reply["opportunity_id"], self.fixture.opportunity_id)

    def test_second_import_is_a_no_op(self):
        self.import_history()
        second = self.import_history()
        self.assertEqual(second.data["imported"], 0)
        self.assertEqual(second.data["duplicates"], 1)

        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"], 1)
        conn.close()

    def test_unknown_recipient_is_skipped_with_a_reason(self):
        self.mbox = write_mbox(
            Path(self.tmp.name) / "sent-unknown.mbox",
            [
                {
                    "from": "dana@studio.test",
                    "to": "someone@unknown.test",
                    "subject": "Hello",
                    "body": "body\n",
                    "message_id": "<sent-2@studio.test>",
                }
            ],
        )
        result = self.import_history()
        self.assertEqual(result.data["imported"], 0)
        self.assertEqual(result.data["skipped"][0]["reason"], "recipient is not a known contact")

        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"], 0)
        conn.close()


if __name__ == "__main__":
    unittest.main()
