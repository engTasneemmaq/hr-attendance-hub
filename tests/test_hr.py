import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

from app import create_handler
from src.db import HRDatabase, compute_hours_and_flags


class TestHRLogic(unittest.TestCase):
    def test_overtime_and_late_flags(self):
        ot = compute_hours_and_flags("2026-12-28T08:30:00+00:00", "2026-12-28T18:00:00+00:00")
        self.assertEqual(ot["hours_worked"], 9.5)
        self.assertEqual(ot["overtime_hours"], 1.5)
        self.assertEqual(ot["attendance_flag"], "Overtime")

        late = compute_hours_and_flags("2026-12-28T09:30:00+00:00", "2026-12-28T17:30:00+00:00")
        self.assertEqual(late["attendance_flag"], "Late")

    def test_double_clock_in_prevented_and_leave_deduction(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        try:
            db = HRDatabase(tmp.name)
            emp = db.create_employee("Test User", "test@hr.dev", "Eng", "Dev", annual_leave_balance=10)
            db.clock_in(emp["id"], "2026-12-28T09:00:00+00:00")
            with self.assertRaises(ValueError):
                db.clock_in(emp["id"], "2026-12-28T09:05:00+00:00")
            closed = db.clock_out(emp["id"], "2026-12-28T17:00:00+00:00")
            self.assertEqual(closed["hours_worked"], 8.0)

            req = db.create_leave_request(emp["id"], "Annual", "2027-01-20", 3, "Vacation")
            db.update_leave_status(req["id"], "Approved")
            updated_emp = [e for e in db.list_employees() if e["id"] == emp["id"]][0]
            self.assertEqual(updated_emp["annual_leave_balance"], 7)
        finally:
            os.unlink(tmp.name)


class TestHRAPI(unittest.TestCase):
    def setUp(self):
        os.environ["QUIET_SERVER"] = "1"
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db = HRDatabase(self.tmp.name)
        self.db.seed_if_empty()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(self.db))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        os.unlink(self.tmp.name)

    def test_summary_and_csv_export(self):
        with urlopen(f"http://127.0.0.1:{self.port}/api/summary") as r:
            summary = json.loads(r.read().decode("utf-8"))
        self.assertEqual(summary["total_employees"], 4)
        self.assertEqual(summary["active_shifts"], 1)

        with urlopen(f"http://127.0.0.1:{self.port}/api/export/csv") as r:
            csv_text = r.read().decode("utf-8")
        self.assertIn("Tasnim Makableh", csv_text)


if __name__ == "__main__":
    unittest.main()
