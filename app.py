"""
Zero-dependency HTTP server & REST API for HR Attendance Hub.
Run with: python app.py
"""

from __future__ import annotations

import json
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

from src.db import HRDatabase

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
DB_PATH = BASE_DIR / "data" / "hr_hub.db"


def create_handler(db: HRDatabase):
    class HRRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            if os.environ.get("QUIET_SERVER") != "1":
                super().log_message(format, *args)

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            return json.loads(raw)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                html = (WEB_DIR / "index.html").read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            if path == "/api/summary":
                self._send_json(db.get_summary())
                return
            if path == "/api/employees":
                self._send_json(db.list_employees())
                return
            if path == "/api/attendance":
                self._send_json(db.list_attendance())
                return
            if path == "/api/leaves":
                self._send_json(db.list_leaves())
                return
            if path == "/api/export/csv":
                csv_bytes = db.export_attendance_csv().encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="attendance_report.csv"')
                self.send_header("Content-Length", str(len(csv_bytes)))
                self.end_headers()
                self.wfile.write(csv_bytes)
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                self._send_json({"error": "Invalid JSON"}, status=HTTPStatus.BAD_REQUEST)
                return

            try:
                if path == "/api/employees":
                    emp = db.create_employee(
                        body["full_name"], body["email"], body["department"], body["role_title"]
                    )
                    self._send_json(emp, status=HTTPStatus.CREATED)
                    return
                if path == "/api/attendance/clock-in":
                    rec = db.clock_in(int(body["employee_id"]), body.get("timestamp"))
                    self._send_json(rec, status=HTTPStatus.CREATED)
                    return
                if path == "/api/attendance/clock-out":
                    rec = db.clock_out(int(body["employee_id"]), body.get("timestamp"))
                    self._send_json(rec, status=HTTPStatus.OK)
                    return
                if path == "/api/leaves":
                    rec = db.create_leave_request(
                        int(body["employee_id"]),
                        body["leave_type"],
                        body["start_date"],
                        int(body["days"]),
                        body.get("reason", ""),
                    )
                    self._send_json(rec, status=HTTPStatus.CREATED)
                    return
                if path == "/api/leaves/decision":
                    rec = db.update_leave_status(int(body["leave_id"]), body["status"])
                    self._send_json(rec, status=HTTPStatus.OK)
                    return
            except (KeyError, ValueError) as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    return HRRequestHandler


def run_server(host: str = "127.0.0.1", port: int = 8081) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = HRDatabase(DB_PATH)
    db.seed_if_empty()
    server = ThreadingHTTPServer((host, port), create_handler(db))
    print(f"HR Attendance Hub running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    run_server(port=int(os.environ.get("PORT", "8081")))
