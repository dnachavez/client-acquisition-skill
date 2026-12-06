import tempfile
import unittest
from pathlib import Path

from support import campaign, connect, init, run

from acq import migrations


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_creates_database_and_schema(self):
        result = init(Path(self.home))
        self.assertTrue(Path(result.data["db"]).exists())
        self.assertEqual(
            result.data["schema_version"], max(version for version, _ in migrations.discovered())
        )
        self.assertTrue(result.data["migrations_applied"])

    def test_init_is_idempotent_and_keeps_data(self):
        init(self.home)
        first = campaign(self.home)
        second = run(["init"], self.home)
        self.assertEqual(second.code, 0)
        self.assertFalse(second.data["created"])
        self.assertEqual(second.data["migrations_applied"], [])
        listed = run(["campaign", "list"], self.home)
        self.assertEqual([row["id"] for row in listed.data["campaigns"]], [first["id"]])

    def test_backup_and_restore_round_trip(self):
        init(self.home)
        cmp = campaign(self.home)
        backup = run(["backup"], self.home)
        self.assertEqual(backup.code, 0, backup.err)
        self.assertTrue(Path(backup.data["path"]).exists())

        conn = connect(self.home)
        conn.execute("DELETE FROM campaigns")
        conn.commit()
        conn.close()

        restored = run(["restore", "--from", backup.data["path"]], self.home)
        self.assertEqual(restored.code, 0, restored.err)
        listed = run(["campaign", "list"], self.home)
        self.assertEqual(listed.data["campaigns"][0]["id"], cmp["id"])

    def test_restore_rejects_corrupted_backup(self):
        init(self.home)
        backup = run(["backup"], self.home)
        Path(backup.data["path"]).write_bytes(b"not a database")
        restored = run(["restore", "--from", backup.data["path"]], self.home)
        self.assertNotEqual(restored.code, 0)
        self.assertIn("checksum", restored.data["error"]["message"])

    def test_status_counts_reflect_state(self):
        init(self.home)
        campaign(self.home)
        status = run(["status"], self.home)
        self.assertEqual(status.data["campaigns"], 1)
        self.assertEqual(status.data["unresolved_sends"], 0)


if __name__ == "__main__":
    unittest.main()
