import tempfile
import unittest
from pathlib import Path

from support import booked, qualified, run, sent_thread


class MeetingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"

    def tearDown(self):
        self.tmp.cleanup()

    def test_booking_moves_the_stage_and_writes_an_ics(self):
        fixture = booked(self.home)
        # CRLF survives on disk; universal newlines would hide it.
        ics = Path(fixture.ics_path).read_bytes().decode("utf-8")
        self.assertIn("BEGIN:VCALENDAR\r\n", ics)
        self.assertIn("BEGIN:VEVENT\r\n", ics)
        self.assertIn(f"UID:{fixture.meeting_id}@client-acquisition.local\r\n", ics)
        self.assertIn("DTSTART:20260115T010000Z\r\n", ics)
        self.assertIn("DTEND:20260115T013000Z\r\n", ics)
        self.assertIn(
            "ATTENDEE;ROLE=REQ-PARTICIPANT:mailto:maria@example-dental.test", ics
        )
        self.assertTrue(ics.endswith("END:VCALENDAR\r\n"))

        shown = run(["opportunities", "show", "--id", fixture.opportunity_id], self.home)
        self.assertEqual(shown.data["opportunity"]["stage"], "MEETING_BOOKED")

    def test_booking_without_evidence_is_refused(self):
        fixture = qualified(self.home)
        result = run(
            [
                "meetings",
                "create",
                "--opportunity",
                fixture.opportunity_id,
                "--start",
                "2026-01-15T09:00:00+08:00",
            ],
            self.home,
        )
        self.assertEqual(result.code, 3)
        self.assertEqual(result.data["error"]["field"], "--evidence")

    def test_an_unqualified_opportunity_cannot_be_booked(self):
        fixture = sent_thread(self.home)
        result = run(
            [
                "meetings",
                "create",
                "--opportunity",
                fixture.opportunity_id,
                "--start",
                "2026-01-15T09:00:00+08:00",
                "--evidence",
                "ev_unused",
            ],
            self.home,
        )
        self.assertEqual(result.code, 3)
        self.assertEqual(result.data["error"]["field"], "--opportunity")
        self.assertIn("CONTACTED", result.data["error"]["message"])

    def test_a_naive_time_needs_a_known_timezone(self):
        fixture = qualified(self.home)
        common = [
            "meetings",
            "create",
            "--opportunity",
            fixture.opportunity_id,
            "--start",
            "2026-01-15T09:00:00",
            "--evidence",
            fixture.evidence_id,
        ]
        invalid = run(common + ["--timezone", "Mars/Base"], self.home)
        self.assertEqual(invalid.code, 2)
        self.assertEqual(invalid.data["error"]["field"], "--timezone")

        valid = run(common + ["--timezone", "Asia/Manila"], self.home)
        self.assertEqual(valid.code, 0, valid.out + valid.err)

    def test_an_end_before_the_start_is_a_usage_error(self):
        fixture = qualified(self.home)
        result = run(
            [
                "meetings",
                "create",
                "--opportunity",
                fixture.opportunity_id,
                "--start",
                "2026-01-15T09:00:00+08:00",
                "--end",
                "2026-01-15T08:00:00+08:00",
                "--evidence",
                fixture.evidence_id,
            ],
            self.home,
        )
        self.assertEqual(result.code, 2)
        self.assertEqual(result.data["error"]["field"], "--end")

    def test_a_second_meeting_at_the_same_time_conflicts(self):
        fixture = booked(self.home)
        result = run(
            [
                "meetings",
                "create",
                "--opportunity",
                fixture.opportunity_id,
                "--start",
                "2026-01-15T09:00:00+08:00",
            ],
            self.home,
        )
        self.assertEqual(result.code, 6)
        self.assertEqual(result.data["error"]["field"], "--start")

    def test_cancelling_twice_conflicts(self):
        fixture = booked(self.home)
        first = run(["meetings", "cancel", "--meeting", fixture.meeting_id], self.home)
        self.assertEqual(first.code, 0, first.out + first.err)
        self.assertEqual(first.data["meeting"]["status"], "cancelled")
        second = run(["meetings", "cancel", "--meeting", fixture.meeting_id], self.home)
        self.assertEqual(second.code, 6)

    def test_listing_filters_by_opportunity(self):
        fixture = booked(self.home)
        result = run(
            ["meetings", "list", "--opportunity", fixture.opportunity_id], self.home
        )
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertEqual(result.data["count"], 1)
        self.assertEqual(result.data["meetings"][0]["business_name"], "Example Dental Studio")

    def test_unknown_meeting_is_not_found(self):
        booked(self.home)
        result = run(["meetings", "cancel", "--meeting", "mtg_missing"], self.home)
        self.assertEqual(result.code, 4)


if __name__ == "__main__":
    unittest.main()
