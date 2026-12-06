import tempfile
import unittest
from pathlib import Path

from support import approved_setup, connect, run


class SuppressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.fixture = approved_setup(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def test_suppress_is_idempotent(self):
        first = run(["suppress", "--destination", "Hello@Example-Dental.test"], self.home)
        second = run(["suppress", "--destination", "hello@example-dental.test"], self.home)
        self.assertEqual(first.code, 0, first.err)
        self.assertTrue(first.data["suppression"]["created"])
        self.assertFalse(second.data["suppression"]["created"])
        self.assertEqual(
            first.data["suppression"]["destination"], second.data["suppression"]["destination"]
        )

    def test_suppressed_contact_blocks_send(self):
        run(["suppress", "--destination", "hello@example-dental.test", "--reason", "opt_out"], self.home)
        result = run(
            ["outreach", "send", "--draft", self.fixture.draft_id, "--adapter", "spy"], self.home
        )
        self.assertEqual(result.code, 3)
        self.assertEqual(result.data["error"]["message"], "destination is suppressed")

        from support import SpyAdapter

        self.assertEqual(len(SpyAdapter.calls), 0)
        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"], 0)
        conn.close()

    def test_suppression_records_audit_event(self):
        run(["suppress", "--destination", "x@y.test"], self.home)
        events = run(["audit"], self.home).data["events"]
        self.assertEqual(events[0]["action"], "suppression.add")


if __name__ == "__main__":
    unittest.main()
