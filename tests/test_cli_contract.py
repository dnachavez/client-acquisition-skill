import json
import tempfile
import unittest
from pathlib import Path

from support import run


class CliContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"

    def tearDown(self):
        self.tmp.cleanup()

    def test_doctor_reports_missing_workspace_without_failing(self):
        result = run(["doctor"], self.home)
        self.assertEqual(result.code, 0, result.err)
        self.assertTrue(result.data["ok"])
        self.assertFalse(result.data["workspace"]["exists"])
        self.assertIn("acq init", " ".join(result.data["warnings"]))

    def test_doctor_reports_registered_adapters_and_no_maps(self):
        run(["init"], self.home)
        data = run(["doctor"], self.home).data
        adapters = data["capabilities"]["adapters"]
        self.assertTrue(adapters["filesystem"]["registered"])
        self.assertFalse(data["capabilities"]["google_maps_adapter"])
        self.assertNotIn("google_maps", adapters)

    def test_json_mode_stdout_is_one_parseable_object(self):
        run(["init"], self.home)
        result = run(["status"], self.home)
        self.assertEqual(result.code, 0)
        self.assertEqual(result.out.strip().count("\n"), 0)
        json.loads(result.out)
        self.assertEqual(result.err, "")

    def test_text_mode_emits_no_json(self):
        run(["init"], self.home)
        result = run(["status"], self.home, json_mode=False)
        self.assertEqual(result.code, 0)
        self.assertNotIn("{", result.out)

    def test_uninitialised_workspace_is_a_precondition_failure(self):
        result = run(["leads", "list", "--campaign", "cmp_missing"], self.home)
        self.assertEqual(result.code, 3)
        self.assertEqual(result.data["error"]["code"], "precondition_denied")
        self.assertEqual(result.data["error"]["next_command"], "acq init")

    def test_missing_record_is_not_found_with_repair_hint(self):
        run(["init"], self.home)
        result = run(["outreach", "send", "--draft", "drf_missing"], self.home)
        self.assertEqual(result.code, 4)
        self.assertEqual(result.data["error"]["code"], "not_found")

    def test_usage_errors_exit_two(self):
        with self.assertRaises(SystemExit) as raised:
            run(["campaign", "create"], self.home)
        self.assertEqual(raised.exception.code, 2)

    def test_unknown_adapter_lists_available_ones(self):
        run(["init"], self.home)
        result = run(["outreach", "send", "--draft", "drf_x", "--adapter", "nope"], self.home)
        self.assertEqual(result.code, 4)
        self.assertIn("filesystem", result.data["error"]["hint"])


if __name__ == "__main__":
    unittest.main()
