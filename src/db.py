"""
SQLite persistence & HR business logic for HR Attendance Hub.
Supports employee management, daily clock-in/clock-out with late & overtime
flags, leave approval workflows, analytics, and CSV payroll export.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

SHIFT_START_HOUR = 9
SHIFT_START_MIN = 15  # Grace period up to 09:15
STANDARD_HOURS = 8.0


def compute_hours_and_flags(
    clock_in_iso: str,
    clock_out_iso: Optional[str],
) -> Dict[str, Any]:
    t_in = datetime.fromisoformat(clock_in_iso)
    is_late = (t_in.hour > SHIFT_START_HOUR) or (
        t_in.hour == SHIFT_START_HOUR and t_in.minute > SHIFT_START_MIN
    )
    if not clock_out_iso:
        return {
            "hours_worked": 0.0,
            "overtime_hours": 0.0,
            "attendance_flag": "Late (Active)" if is_late else "On Time (Active)",
        }

    t_out = datetime.fromisoformat(clock_out_iso)
    if t_out < t_in:
        raise ValueError("Clock-out time cannot be earlier than clock-in time.")

    hours = round((t_out - t_in).total_seconds() / 3600.0, 2)
    overtime = round(max(0.0, hours - STANDARD_HOURS), 2)
    if is_late:
        flag = "Late"
    elif overtime > 0:
        flag = "Overtime"
    else:
        flag = "On Time"

    return {
        "hours_worked": hours,
        "overtime_hours": overtime,
        "attendance_flag": flag,
    }


class HRDatabase:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS employees (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    department TEXT NOT NULL,
                    role_title TEXT NOT NULL,
                    annual_leave_balance INTEGER NOT NULL DEFAULT 14
                );

                CREATE TABLE IF NOT EXISTS attendance_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    employee_id INTEGER NOT NULL,
                    work_date TEXT NOT NULL,
                    clock_in TEXT NOT NULL,
                    clock_out TEXT,
                    hours_worked REAL NOT NULL DEFAULT 0.0,
                    overtime_hours REAL NOT NULL DEFAULT 0.0,
                    attendance_flag TEXT NOT NULL DEFAULT 'On Time (Active)',
                    FOREIGN KEY(employee_id) REFERENCES employees(id)
                );

                CREATE TABLE IF NOT EXISTS leave_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    employee_id INTEGER NOT NULL,
                    leave_type TEXT NOT NULL,
                    start_date TEXT NOT NULL,
                    days INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Pending',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(employee_id) REFERENCES employees(id)
                );
                """
            )

    def seed_if_empty(self) -> None:
        with self._connect() as conn:
            if conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0] > 0:
                return

        e1 = self.create_employee("Tasnim Makableh", "tasnim@demo-hr.dev", "Engineering", "Senior Software Engineer")
        e2 = self.create_employee("Omar Al-Khatib", "omar@demo-hr.dev", "AI Evaluation", "Lead QA Reviewer")
        e3 = self.create_employee("Lina Haddad", "lina@demo-hr.dev", "Product", "Product Manager")
        e4 = self.create_employee("Zaid Mansour", "zaid@demo-hr.dev", "Engineering", "Backend Developer")

        self.clock_in(e1["id"], "2026-12-28T08:55:00+00:00")
        self.clock_out(e1["id"], "2026-12-28T17:30:00+00:00")
        self.clock_in(e2["id"], "2026-12-28T09:25:00+00:00")
        self.clock_out(e2["id"], "2026-12-28T17:20:00+00:00")
        self.clock_in(e3["id"], "2026-12-28T09:00:00+00:00")
        self.clock_out(e3["id"], "2026-12-28T17:00:00+00:00")
        self.clock_in(e4["id"], "2026-12-29T08:50:00+00:00")

        self.create_leave_request(e2["id"], "Annual", "2027-01-10", 2, "Family trip")
        lr = self.create_leave_request(e3["id"], "Remote", "2027-01-05", 1, "Working remotely from Amman")
        self.update_leave_status(lr["id"], "Approved")

    def create_employee(
        self, full_name: str, email: str, department: str, role_title: str, annual_leave_balance: int = 14
    ) -> Dict[str, Any]:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO employees (full_name, email, department, role_title, annual_leave_balance)
                VALUES (?, ?, ?, ?, ?)
                """,
                (full_name.strip(), email.strip().lower(), department.strip(), role_title.strip(), annual_leave_balance),
            )
            row = conn.execute("SELECT * FROM employees WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def list_employees(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM employees ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]

    def clock_in(self, employee_id: int, timestamp_iso: Optional[str] = None) -> Dict[str, Any]:
        ts = timestamp_iso or datetime.now(timezone.utc).isoformat()
        work_date = ts[:10]
        with self._connect() as conn:
            open_shift = conn.execute(
                "SELECT id FROM attendance_logs WHERE employee_id = ? AND clock_out IS NULL",
                (employee_id,),
            ).fetchone()
            if open_shift:
                raise ValueError("Employee already has an active open shift. Clock out first.")

            calc = compute_hours_and_flags(ts, None)
            cur = conn.execute(
                """
                INSERT INTO attendance_logs
                (employee_id, work_date, clock_in, clock_out, hours_worked, overtime_hours, attendance_flag)
                VALUES (?, ?, ?, NULL, ?, ?, ?)
                """,
                (employee_id, work_date, ts, calc["hours_worked"], calc["overtime_hours"], calc["attendance_flag"]),
            )
            row = conn.execute("SELECT * FROM attendance_logs WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def clock_out(self, employee_id: int, timestamp_iso: Optional[str] = None) -> Dict[str, Any]:
        ts = timestamp_iso or datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            open_shift = conn.execute(
                "SELECT * FROM attendance_logs WHERE employee_id = ? AND clock_out IS NULL ORDER BY id DESC LIMIT 1",
                (employee_id,),
            ).fetchone()
            if not open_shift:
                raise ValueError("No active shift found for this employee.")

            calc = compute_hours_and_flags(open_shift["clock_in"], ts)
            conn.execute(
                """
                UPDATE attendance_logs
                SET clock_out = ?, hours_worked = ?, overtime_hours = ?, attendance_flag = ?
                WHERE id = ?
                """,
                (ts, calc["hours_worked"], calc["overtime_hours"], calc["attendance_flag"], open_shift["id"]),
            )
            row = conn.execute("SELECT * FROM attendance_logs WHERE id = ?", (open_shift["id"],)).fetchone()
        return dict(row)

    def list_attendance(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT a.*, e.full_name, e.department
                FROM attendance_logs a
                JOIN employees e ON e.id = a.employee_id
                ORDER BY a.id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def create_leave_request(
        self, employee_id: int, leave_type: str, start_date: str, days: int, reason: str
    ) -> Dict[str, Any]:
        if days <= 0:
            raise ValueError("Leave days must be positive.")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO leave_requests (employee_id, leave_type, start_date, days, reason, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'Pending', ?)
                """,
                (employee_id, leave_type.strip(), start_date.strip(), int(days), reason.strip(), now),
            )
            row = conn.execute("SELECT * FROM leave_requests WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def update_leave_status(self, leave_id: int, new_status: str) -> Dict[str, Any]:
        if new_status not in ("Approved", "Rejected"):
            raise ValueError("Status must be 'Approved' or 'Rejected'.")
        with self._connect() as conn:
            req = conn.execute("SELECT * FROM leave_requests WHERE id = ?", (leave_id,)).fetchone()
            if not req:
                raise ValueError("Leave request not found.")
            if req["status"] != "Pending":
                raise ValueError("Leave request has already been processed.")

            if new_status == "Approved" and req["leave_type"] == "Annual":
                emp = conn.execute("SELECT annual_leave_balance FROM employees WHERE id = ?", (req["employee_id"],)).fetchone()
                if emp["annual_leave_balance"] < req["days"]:
                    raise ValueError("Insufficient annual leave balance.")
                conn.execute(
                    "UPDATE employees SET annual_leave_balance = annual_leave_balance - ? WHERE id = ?",
                    (req["days"], req["employee_id"]),
                )

            conn.execute("UPDATE leave_requests SET status = ? WHERE id = ?", (new_status, leave_id))
            row = conn.execute("SELECT * FROM leave_requests WHERE id = ?", (leave_id,)).fetchone()
        return dict(row)

    def list_leaves(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT l.*, e.full_name, e.department
                FROM leave_requests l
                JOIN employees e ON e.id = l.employee_id
                ORDER BY l.id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_summary(self) -> Dict[str, Any]:
        emps = self.list_employees()
        logs = self.list_attendance()
        leaves = self.list_leaves()
        completed = [x for x in logs if x["clock_out"] is not None]
        active = [x for x in logs if x["clock_out"] is None]
        late_count = sum(1 for x in logs if "Late" in x["attendance_flag"])
        total_hours = round(sum(x["hours_worked"] for x in completed), 2)
        pending_leaves = sum(1 for l in leaves if l["status"] == "Pending")

        return {
            "total_employees": len(emps),
            "active_shifts": len(active),
            "total_logged_hours": total_hours,
            "late_incidents": late_count,
            "pending_leaves": pending_leaves,
        }

    def export_attendance_csv(self) -> str:
        logs = self.list_attendance()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["ID", "Employee", "Department", "Date", "Clock In", "Clock Out", "Hours", "Overtime", "Flag"])
        for row in logs:
            writer.writerow([
                row["id"], row["full_name"], row["department"], row["work_date"],
                row["clock_in"], row["clock_out"] or "", row["hours_worked"],
                row["overtime_hours"], row["attendance_flag"],
            ])
        return buf.getvalue()
