import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import connect, init, run

from acq import db, migrations
from acq.errors import AcqError


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"

    def tearDown(self):
        self.tmp.cleanup()

    def test_rerun_applies_nothing(self):
        init(self.home)
        conn = connect(self.home)
        self.assertEqual(migrations.apply_pending(conn), [])
        conn.close()

    def test_failed_migration_rolls_back_and_keeps_previous_version(self):
        init(self.home)
        conn = connect(self.home)
        baseline = db.schema_version(conn)
        conn.close()
        bad = Path(self.tmp.name) / "0099_broken.sql"
        bad.write_text("CREATE TABLE half_done (id TEXT);\nTHIS IS NOT SQL;\n", encoding="utf-8")
        real = migrations.discovered
        with mock.patch.object(
            migrations, "discovered", side_effect=lambda: real() + [(99, bad)]
        ):
            conn = connect(self.home)
            with self.assertRaises(AcqError) as raised:
                migrations.apply_pending(conn, self.home / "x.db", Path(self.tmp.name) / "backups")
            self.assertIn("0099_broken.sql", str(raised.exception))
            version = db.schema_version(conn)
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE name = 'half_done'"
            ).fetchone()
            conn.close()
        self.assertEqual(version, baseline)
        self.assertIsNone(table)

    def test_backup_is_taken_before_applying_pending_migrations(self):
        conn = db.connect(Path(self.tmp.name) / "fresh.db")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY,"
            " applied_at TEXT NOT NULL)"
        )
        backups = Path(self.tmp.name) / "backups"
        migrations.apply_pending(conn, Path(self.tmp.name) / "fresh.db", backups)
        conn.close()
        self.assertTrue(list(backups.glob("pre-migration-*.db")))


if __name__ == "__main__":
    unittest.main()
