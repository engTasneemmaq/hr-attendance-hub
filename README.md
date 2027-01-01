# HR & Employee Attendance Hub

[![CI](https://github.com/engTasneemmaq/hr-attendance-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/engTasneemmaq/hr-attendance-hub/actions/workflows/ci.yml)
**Live Interactive Demo:** https://engtasneemmaq.github.io/hr-attendance-hub/

A clean, full-stack **HR Management & Employee Attendance Tracking System** built with Python, SQLite, REST APIs, and a responsive web dashboard.

> **Background:** This is an original, standalone open-source implementation inspired by real-world HR and employee attendance systems I built in production environments. All employee profiles and attendance logs included here are original demo data created solely for demonstration.

## Key Features
- **Shift Clock-In / Clock-Out Engine:** Prevents duplicate active shifts, calculates total worked hours, and flags `On Time`, `Late` (past 09:15 grace period), and `Overtime` (>8h).
- **Leave Request & Admin Approval Workflow:** Supports `Annual`, `Sick`, and `Remote` leave requests with automatic annual balance deduction upon approval.
- **Live HR KPI Dashboard:** Tracks active shifts, total logged hours, late incidents, and pending approvals.
- **Payroll-Ready CSV Export:** One-click download of attendance audit logs (`/api/export/csv`).

## Quick Start
```bash
python app.py
# Open http://127.0.0.1:8081
```

## Running Tests
```bash
python -m unittest discover -s tests -v
```
