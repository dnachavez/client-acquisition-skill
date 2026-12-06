import json
import tempfile
import unittest
from pathlib import Path

from support import campaign, connect, init, run

CSV_ROWS = """business_name,website,email,city,phone
Example Dental Studio,https://example-dental.test,hello@example-dental.test,Cebu City,
Example Dental Studio,https://www.example-dental.test,hello@example-dental.test,Cebu City,
Cebu Dental Studio North,https://north-dental.test,hi@north-dental.test,Cebu City,
"""


class DedupeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.csv = Path(self.tmp.name) / "leads.csv"
        init(self.home)
        self.cmp = campaign(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def import_rows(self, text=CSV_ROWS):
        self.csv.write_text(text, encoding="utf-8")
        return run(["leads", "import-csv", "--campaign", self.cmp["id"], str(self.csv)], self.home)

    def test_duplicate_domain_does_not_create_a_second_business(self):
        result = self.import_rows()
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["created"], 2)
        self.assertEqual(result.data["existing"], 1)

        conn = connect(self.home)
        count = conn.execute("SELECT COUNT(*) AS n FROM businesses").fetchone()["n"]
        conn.close()
        self.assertEqual(count, 2)

    def test_two_distinct_clinics_with_similar_names_both_persist(self):
        result = self.import_rows()
        self.assertEqual(result.code, 0, result.out + result.err)
        conn = connect(self.home)
        names = sorted(
            row["canonical_name"] for row in conn.execute("SELECT canonical_name FROM businesses")
        )
        conn.close()
        self.assertEqual(names, ["Cebu Dental Studio North", "Example Dental Studio"])

    def test_probable_fuzzy_match_goes_to_review_not_merge(self):
        text = """business_name,website,city
Example Dental Studio,https://example-dental.test,Cebu City
Example Dental Studios,https://other-dental.test,Cebu City
"""
        result = self.import_rows(text)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["needs_review"], 1)
        conn = connect(self.home)
        rows = conn.execute("SELECT status, review_reason FROM businesses").fetchall()
        conn.close()
        self.assertEqual(len(rows), 2)
        self.assertEqual(sorted(row["status"] for row in rows), ["active", "needs_review"])
        review = [row for row in rows if row["status"] == "needs_review"][0]
        self.assertIn("probable match", review["review_reason"])

    def test_reimport_is_idempotent(self):
        self.import_rows()
        again = self.import_rows()
        self.assertEqual(again.data["created"], 0)
        self.assertEqual(again.data["existing"], 3)
        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM businesses").fetchone()["n"], 2)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"], 0)
        conn.close()

    def test_import_with_idempotency_key_replays(self):
        argv = ["leads", "add", "--campaign", self.cmp["id"], "--json-file", "-"]
        record = json.dumps({"name": "Solo Dental", "domain": "solo.test"})
        argv.extend(["--idempotency-key", "import-solo-1"])
        first = run(argv, self.home, stdin=record)
        second = run(argv, self.home, stdin=record)
        self.assertEqual(first.code, 0, first.err)
        self.assertEqual(second.code, 0, second.err)
        self.assertTrue(second.data["replay"])
        conn = connect(self.home)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM businesses").fetchone()["n"], 1)
        conn.close()


if __name__ == "__main__":
    unittest.main()
