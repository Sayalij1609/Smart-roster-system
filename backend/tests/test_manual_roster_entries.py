import asyncio
from datetime import date, time
import json
import os
from pathlib import Path
import sys
import threading
import time as time_mod
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import SessionLocal, engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.roster_service import (  # noqa: E402
    DraftRosterRequiredError,
    DuplicateRosterEntryError,
    RosterNotFoundError,
    _build_working_entry_lock_key,
    create_roster_entry,
    update_roster_entry,
    validate_daily_roster,
)


def _asgi_json_request(method: str, path: str, body_dict: dict) -> tuple[int, dict]:
    """Invoke a FastAPI JSON endpoint in-process without requiring httpx."""
    raw_body = json.dumps(body_dict).encode("utf-8")

    async def _call() -> tuple[int, dict]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(raw_body)).encode("ascii")),
            ],
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }
        messages: list[dict] = []
        sent = False

        async def receive() -> dict:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            messages.append(message)

        await app(scope, receive, send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
        return status, json.loads(body.decode("utf-8"))

    return asyncio.run(_call())


def _asgi_post_json(path: str, body_dict: dict) -> tuple[int, dict]:
    return _asgi_json_request("POST", path, body_dict)


def _asgi_patch_json(path: str, body_dict: dict) -> tuple[int, dict]:
    return _asgi_json_request("PATCH", path, body_dict)


class ManualRosterEntryCreateTests(unittest.TestCase):
    """Focused PostgreSQL-backed tests for Module 6 Phase 1 (Add Manual Roster Entry)."""

    def setUp(self) -> None:
        self.conn = engine.connect()
        self.trans = self.conn.begin()
        Session = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.conn,
            join_transaction_mode="create_savepoint",
        )
        self.db = Session()

        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_MAN6', 'Manual Entry Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

        self.draft_roster_id = self._create_roster(month=3, year=2028, status="Draft")
        # Open Mon-Fri (dow 1..5), Closed Sun (0) & Sat (6)
        self.proc_id = self._create_process(
            "PMAN1",
            "Manual Support Queue",
            weekday_staff={
                0: (False, 0),
                1: (True, 2),
                2: (True, 2),
                3: (True, 2),
                4: (True, 2),
                5: (True, 2),
                6: (False, 0),
            },
        )
        self.proc2_id = self._create_process(
            "PMAN2",
            "Manual Secondary Queue",
            weekday_staff={1: (True, 1), 2: (True, 1)},
        )

        # Employee available Mon-Fri (1..5), Weekly Off Sat (6) & Sun (0)
        self.emp1_id = self._create_employee("EMAN1", "Alice Manual", available_days=[1, 2, 3, 4, 5])
        self.emp2_id = self._create_employee("EMAN2", "Bob Manual", available_days=[1, 2, 3, 4, 5])
        self.assign1_id = self._assign(self.emp1_id, self.proc_id)
        self.assign1_proc2_id = self._assign(self.emp1_id, self.proc2_id)
        self.assign2_id = self._assign(self.emp2_id, self.proc_id)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def _create_roster(self, *, month: int = 3, year: int = 2028, status: str = "Draft") -> int:
        next_version = self.db.execute(
            text(
                "SELECT COALESCE(MAX(version), 0) + 1 "
                "FROM rosters WHERE month = :m AND year = :y"
            ),
            {"m": month, "y": year},
        ).scalar_one()
        return self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (:m, :y, :v, :s, 'unittest') RETURNING roster_id"
            ),
            {"m": month, "y": year, "v": int(next_version), "s": status},
        ).scalar_one()

    def _create_process(
        self,
        code: str,
        name: str,
        *,
        weekday_staff: dict[int, tuple[bool, int]] | None = None,
        status: str = "Active",
    ) -> int:
        proc_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, :code, :name, :status) RETURNING process_id"
            ),
            {"bid": self.brand_id, "code": code, "name": name, "status": status},
        ).scalar_one()
        if weekday_staff is not None:
            rule_id = self.db.execute(
                text(
                    "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                    "VALUES (:pid, 'Weekly', DATE '2027-01-01') RETURNING rule_id"
                ),
                {"pid": proc_id},
            ).scalar_one()
            for dow, (is_op, staff) in weekday_staff.items():
                self.db.execute(
                    text(
                        "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                        "VALUES (:rid, :dow, :is_op, :staff)"
                    ),
                    {"rid": rule_id, "dow": dow, "is_op": is_op, "staff": staff},
                )
        return proc_id

    def _create_employee(
        self,
        code: str,
        full_name: str,
        *,
        status: str = "Active",
        available_days: list[int] | None = None,
    ) -> int:
        emp_id = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES (:code, :name, :email, :status) RETURNING employee_id"
            ),
            {
                "code": code,
                "name": full_name,
                "email": f"{code.lower()}@example.com",
                "status": status,
            },
        ).scalar_one()
        if available_days is not None:
            for dow in range(7):
                avail = "Available" if dow in available_days else "Weekly Off"
                self.db.execute(
                    text(
                        "INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from) "
                        "VALUES (:eid, :dow, :avail, DATE '2027-01-01')"
                    ),
                    {"eid": emp_id, "dow": dow, "avail": avail},
                )
        return emp_id

    def _assign(
        self,
        employee_id: int,
        process_id: int,
        *,
        start_date: date = date(2027, 1, 1),
        end_date: date | None = None,
        status: str = "Active",
    ) -> int:
        return self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, :start, :end, :status) RETURNING assignment_id"
            ),
            {
                "eid": employee_id,
                "bid": self.brand_id,
                "pid": process_id,
                "start": start_date,
                "end": end_date,
                "status": status,
            },
        ).scalar_one()

    # =========================================================================
    # Tests 1-2: Successful Working Entry + Audit Snapshot & Preserved History
    # =========================================================================

    def test_01_successful_working_entry_creation_and_audit_record(self) -> None:
        # 2028-03-06 is Monday
        res = create_roster_entry(
            self.db,
            roster_id=self.draft_roster_id,
            employee_id=self.emp1_id,
            assignment_id=self.assign1_id,
            roster_date="2028-03-06",
            schedule_status="Working",
            shift_start="09:00",
            shift_end="18:00:00",
            changed_by="ops_manager",
        )

        self.assertGreater(res["entry_id"], 0)
        self.assertGreater(res["audit_id"], 0)
        self.assertEqual(res["roster_id"], self.draft_roster_id)
        self.assertEqual(res["employee_id"], self.emp1_id)
        self.assertEqual(res["assignment_id"], self.assign1_id)
        self.assertEqual(res["roster_date"], "2028-03-06")
        self.assertEqual(res["schedule_status"], "Working")
        self.assertEqual(res["shift_start"], "09:00:00")
        self.assertEqual(res["shift_end"], "18:00:00")
        self.assertTrue(res["is_manual_change"])
        self.assertEqual(res["change_action"], "CREATE")
        self.assertEqual(res["changed_by"], "ops_manager")
        self.assertIsNotNone(res["changed_at"])

        # Verify persisted roster_entries row
        entry_row = self.db.execute(
            text("SELECT * FROM roster_entries WHERE entry_id = :eid"),
            {"eid": res["entry_id"]},
        ).mappings().one()
        self.assertTrue(entry_row["is_manual_change"])
        self.assertEqual(entry_row["schedule_status"], "Working")
        self.assertEqual(entry_row["shift_start"], time(9, 0))
        self.assertEqual(entry_row["shift_end"], time(18, 0))

        # Verify persisted roster_entry_audit row
        audit_row = self.db.execute(
            text("SELECT * FROM roster_entry_audit WHERE audit_id = :aid"),
            {"aid": res["audit_id"]},
        ).mappings().one()
        self.assertEqual(int(audit_row["roster_id"]), self.draft_roster_id)
        self.assertEqual(int(audit_row["entry_id"]), res["entry_id"])
        self.assertEqual(audit_row["change_action"], "CREATE")
        self.assertIsNone(audit_row["old_values"])
        self.assertEqual(audit_row["changed_by"], "ops_manager")
        self.assertIsNotNone(audit_row["changed_at"])
        self.assertEqual(audit_row["new_values"]["entry_id"], res["entry_id"])
        self.assertEqual(audit_row["new_values"]["is_manual_change"], True)
        self.assertEqual(audit_row["new_values"]["schedule_status"], "Working")
        self.assertEqual(audit_row["new_values"]["shift_start"], "09:00:00")

    def test_02_previous_validation_runs_unchanged_and_not_auto_triggered(self) -> None:
        prior_run = validate_daily_roster(self.db, self.draft_roster_id, "2028-03-06")
        runs_before = [
            dict(r)
            for r in self.db.execute(text("SELECT * FROM roster_validation_runs ORDER BY validation_id")).mappings().all()
        ]
        conflicts_before = [
            dict(r)
            for r in self.db.execute(text("SELECT * FROM roster_conflicts ORDER BY conflict_id")).mappings().all()
        ]

        created = create_roster_entry(
            self.db,
            roster_id=self.draft_roster_id,
            employee_id=self.emp1_id,
            assignment_id=self.assign1_id,
            roster_date="2028-03-06",
            schedule_status="Working",
        )
        self.assertGreater(created["entry_id"], 0)
        self.assertGreater(prior_run["validation_id"], 0)

        runs_after = [
            dict(r)
            for r in self.db.execute(text("SELECT * FROM roster_validation_runs ORDER BY validation_id")).mappings().all()
        ]
        conflicts_after = [
            dict(r)
            for r in self.db.execute(text("SELECT * FROM roster_conflicts ORDER BY conflict_id")).mappings().all()
        ]
        self.assertEqual(runs_before, runs_after)
        self.assertEqual(conflicts_before, conflicts_after)

    # =========================================================================
    # Tests 3-10: Entity, Roster, Date & Process Rule Rejections
    # =========================================================================

    def test_03_employee_assignment_mismatch_and_status_rejections(self) -> None:
        # Employee not found -> LookupError
        with self.assertRaises(LookupError):
            create_roster_entry(self.db, self.draft_roster_id, 9999999, self.assign1_id, "2028-03-06", "Working")

        # Inactive employee -> ValueError
        inactive_emp = self._create_employee("EINACT", "Inactive Emp", status="Inactive", available_days=[1])
        inactive_emp_assign = self._assign(inactive_emp, self.proc_id)
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, inactive_emp, inactive_emp_assign, "2028-03-06", "Working")

        # Assignment not found -> LookupError
        with self.assertRaises(LookupError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, 9999999, "2028-03-06", "Working")

        # Inactive assignment -> ValueError
        inactive_assign = self._assign(self.emp1_id, self.proc2_id, status="Inactive")
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, inactive_assign, "2028-03-06", "Working")

        # Employee-assignment mismatch -> ValueError
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign2_id, "2028-03-06", "Working")

        # Assignment outside effective dates (future start / expired end) -> ValueError
        expired_assign = self._assign(
            self.emp2_id, self.proc2_id, start_date=date(2028, 1, 1), end_date=date(2028, 2, 28)
        )
        future_assign = self._assign(
            self.emp2_id, self.proc2_id, start_date=date(2028, 4, 1)
        )
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp2_id, expired_assign, "2028-03-06", "Working")
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp2_id, future_assign, "2028-03-06", "Working")

    def test_04_roster_status_date_month_and_closed_or_inactive_process_rejected(self) -> None:
        # Non-Draft rosters rejected
        pub_id = self._create_roster(month=3, year=2028, status="Published")
        fin_id = self._create_roster(month=3, year=2028, status="Finalised")
        arch_id = self._create_roster(month=3, year=2028, status="Archived")

        for rid in (pub_id, fin_id):
            with self.assertRaises(DraftRosterRequiredError):
                create_roster_entry(self.db, rid, self.emp1_id, self.assign1_id, "2028-03-06", "Working")
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, arch_id, self.emp1_id, self.assign1_id, "2028-03-06", "Working")
        with self.assertRaises(RosterNotFoundError):
            create_roster_entry(self.db, 9999999, self.emp1_id, self.assign1_id, "2028-03-06", "Working")

        # Date outside roster month -> ValueError
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-04-03", "Working")

        # Closed process on Sunday (2028-03-05) -> ValueError for Working
        emp_sun = self._create_employee("ESUN", "Sunday Worker", available_days=[0])
        assign_sun = self._assign(emp_sun, self.proc_id)
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, emp_sun, assign_sun, "2028-03-05", "Working")

        # Inactive process -> ValueError for Working
        proc_inact = self._create_process("PIN6", "Inactive Queue", weekday_staff={1: (True, 1)}, status="Inactive")
        assign_inact_proc = self._assign(self.emp1_id, proc_inact)
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, assign_inact_proc, "2028-03-06", "Working")

    # =========================================================================
    # Tests 5-7: Non-Working Rules, Duplicates, Conflicts & Shift Timing Checks
    # =========================================================================

    def test_05_non_working_statuses_weekly_off_leave_compoff_holiday_and_invalid_status(self) -> None:
        # Invalid schedule_status must be rejected immediately
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-06", "OnBench")

        # 1. Weekly Off: valid on Saturday (2028-03-04), invalid on Monday (2028-03-06)
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-06", "Weekly Off")
        wo = create_roster_entry(
            self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-04", "Weekly Off", changed_by="mgr"
        )
        self.assertEqual(wo["schedule_status"], "Weekly Off")

        # 2. Leave: requires Approved leave (Pending fails; Approved succeeds)
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-07', DATE '2028-03-07', 'Sick', 'Pending')"
            ),
            {"eid": self.emp1_id},
        )
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-07", "Leave")

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-08', DATE '2028-03-08', 'Casual', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        lv = create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-08", "Leave")
        self.assertEqual(lv["schedule_status"], "Leave")

        # Cannot create Working on Approved leave date either
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_proc2_id, "2028-03-08", "Working")

        # 3. Comp-Off: requires Approved comp-off with off_date == roster_date
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-09", "Comp-Off")
        self.db.execute(
            text(
                "INSERT INTO comp_offs (employee_id, earned_date, off_date, status) "
                "VALUES (:eid, DATE '2028-03-04', DATE '2028-03-09', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        co = create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-09", "Comp-Off")
        self.assertEqual(co["schedule_status"], "Comp-Off")

        # 4. Public Holiday Off: requires brand public holiday on date
        cal_id = self.db.execute(
            text("INSERT INTO holiday_calendars (calendar_name, status) VALUES ('Mod6 Cal', 'Active') RETURNING calendar_id")
        ).scalar_one()
        self.db.execute(
            text("INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from) VALUES (:cid, :bid, DATE '2027-01-01')"),
            {"cid": cal_id, "bid": self.brand_id},
        )
        self.db.execute(
            text("INSERT INTO public_holidays (calendar_id, holiday_date, holiday_name) VALUES (:cid, DATE '2028-03-10', 'Holiday')"),
            {"cid": cal_id},
        )
        with self.assertRaises(ValueError):
            create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-13", "Public Holiday Off")
        ph = create_roster_entry(self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-10", "Public Holiday Off")
        self.assertEqual(ph["schedule_status"], "Public Holiday Off")

    def test_06_duplicate_assignment_existing_working_and_invalid_shift_timings(self) -> None:
        # Invalid shift timings rejected before DB write
        with self.assertRaises(ValueError):
            create_roster_entry(
                self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-06", "Working",
                shift_start="18:00", shift_end="09:00",
            )
        with self.assertRaises(ValueError):
            create_roster_entry(
                self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-06", "Working",
                shift_start="09:00", shift_end="09:00",
            )
        with self.assertRaises(ValueError):
            create_roster_entry(
                self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-06", "Working",
                shift_start="not-a-time",
            )

        # Valid initial Working entry
        create_roster_entry(
            self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-06", "Working",
            shift_start="09:00", shift_end=None,
        )

        # Duplicate (roster_id, assignment_id, roster_date) rejected
        with self.assertRaises(ValueError):
            create_roster_entry(
                self.db, self.draft_roster_id, self.emp1_id, self.assign1_id, "2028-03-06", "Working"
            )

        # Existing Working assignment on the same date (different assignment/process) rejected
        with self.assertRaises(ValueError):
            create_roster_entry(
                self.db, self.draft_roster_id, self.emp1_id, self.assign1_proc2_id, "2028-03-06", "Working"
            )

    # =========================================================================
    # Tests 7-8: Atomic Rollback Guarantees & FastAPI POST /api/roster/entries
    # =========================================================================

    def test_07_audit_failure_rolls_back_entry_and_entry_failure_creates_no_audit(self) -> None:
        entries_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()

        real_execute = self.db.execute

        def fail_audit_insert(statement, params=None, *args, **kwargs):
            if "INSERT INTO roster_entry_audit" in str(statement):
                raise RuntimeError("Simulated audit insert crash")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_audit_insert):
            with self.assertRaises(RuntimeError):
                create_roster_entry(
                    self.db,
                    self.draft_roster_id,
                    self.emp1_id,
                    self.assign1_id,
                    "2028-03-06",
                    "Working",
                    changed_by="mgr",
                )

        # Entry insert MUST have rolled back alongside audit failure
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

        def fail_entry_insert(statement, params=None, *args, **kwargs):
            if "INSERT INTO roster_entries" in str(statement):
                raise RuntimeError("Simulated roster_entries insert crash")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_entry_insert):
            with self.assertRaises(RuntimeError):
                create_roster_entry(
                    self.db,
                    self.draft_roster_id,
                    self.emp1_id,
                    self.assign1_id,
                    "2028-03-06",
                    "Working",
                )

        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

    def test_08_api_post_roster_entries_http_201_and_error_codes(self) -> None:
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db

        openapi_paths = app.openapi()["paths"]
        self.assertIn("/api/roster/entries", openapi_paths)
        self.assertIn("post", openapi_paths["/api/roster/entries"])

        # 201 Created
        status_201, payload_201 = _asgi_post_json(
            "/api/roster/entries",
            {
                "roster_id": self.draft_roster_id,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_id,
                "roster_date": "2028-03-06",
                "schedule_status": "Working",
                "shift_start": "09:00:00",
                "shift_end": "17:30:00",
                "changed_by": "api_manager",
            },
        )
        self.assertEqual(status_201, 201)
        self.assertEqual(payload_201["roster_id"], self.draft_roster_id)
        self.assertEqual(payload_201["change_action"], "CREATE")
        self.assertTrue(payload_201["is_manual_change"])
        self.assertGreater(payload_201["entry_id"], 0)
        self.assertGreater(payload_201["audit_id"], 0)

        # 404 Not Found - unknown employee / assignment / roster
        status_404, _ = _asgi_post_json(
            "/api/roster/entries",
            {
                "roster_id": self.draft_roster_id,
                "employee_id": 9999999,
                "assignment_id": self.assign1_id,
                "roster_date": "2028-03-07",
                "schedule_status": "Working",
            },
        )
        self.assertEqual(status_404, 404)

        # 400 Bad Request - duplicate entry on 2028-03-06
        status_400, detail_400 = _asgi_post_json(
            "/api/roster/entries",
            {
                "roster_id": self.draft_roster_id,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_id,
                "roster_date": "2028-03-06",
                "schedule_status": "Working",
            },
        )
        self.assertEqual(status_400, 400)
        self.assertIn("already has an entry", detail_400["detail"])

        # 422 Unprocessable Entity - invalid schema payload
        status_422, _ = _asgi_post_json(
            "/api/roster/entries",
            {
                "roster_id": 0,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_id,
                "roster_date": "2028-03-06",
                "schedule_status": "Working",
            },
        )
        self.assertEqual(status_422, 422)

        # 500 Internal Server Error hides raw SQL error details
        with (
            patch(
                "app.routes.roster_routes.create_roster_entry",
                side_effect=RuntimeError("INSERT sensitive SQL leakage failed"),
            ),
            self.assertLogs("app.routes.roster_routes", level="ERROR"),
        ):
            status_500, detail_500 = _asgi_post_json(
                "/api/roster/entries",
                {
                    "roster_id": self.draft_roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_id,
                    "roster_date": "2028-03-13",
                    "schedule_status": "Working",
                },
            )
            self.assertEqual(status_500, 500)
            self.assertNotIn("sensitive SQL leakage", detail_500["detail"])

    def test_09_create_transaction_safety_caller_and_function_owned(self) -> None:
        self.db.commit()  # Flush fixture; self.db.in_transaction() is now False

        # 1. Function-owned transaction commits entry and audit row atomically
        self.assertFalse(self.db.in_transaction())
        res_owned = create_roster_entry(
            self.db,
            self.draft_roster_id,
            self.emp1_id,
            self.assign1_id,
            "2028-03-06",
            "Working",
            changed_by="owned_creator",
        )
        self.assertFalse(self.db.in_transaction())
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": res_owned["entry_id"]},
            ).scalar_one(),
            1,
        )
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entry_audit WHERE audit_id = :aid"),
                {"aid": res_owned["audit_id"]},
            ).scalar_one(),
            1,
        )
        self.db.commit()

        # 2. Caller-owned transaction stays open and rolls back together with prior caller work
        caller_emp = self._create_employee("ECRE_TX", "Caller Tx Emp", available_days=[1])
        self.assertTrue(self.db.in_transaction())
        outer_tx = self.db.get_transaction()

        res_in_tx = create_roster_entry(
            self.db,
            self.draft_roster_id,
            self.emp2_id,
            self.assign2_id,
            "2028-03-07",
            "Working",
            changed_by="tx_creator",
        )
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)

        self.db.rollback()
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM employees WHERE employee_id = :eid"),
                {"eid": caller_emp},
            ).scalar_one(),
            0,
        )
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": res_in_tx["entry_id"]},
            ).scalar_one(),
            0,
        )
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entry_audit WHERE audit_id = :aid"),
                {"aid": res_in_tx["audit_id"]},
            ).scalar_one(),
            0,
        )
        self.db.commit()

        # 3. Failure between entry INSERT and audit INSERT rolls back savepoint & preserves caller tx
        caller_keep = self._create_employee("ECRE_KEEP", "Keep Uncommitted Emp", available_days=[1])
        outer_tx_keep = self.db.get_transaction()
        entries_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()

        with patch(
            "app.services.roster_service._insert_roster_entry_audit",
            side_effect=RuntimeError("Simulated failure after entry insert"),
        ):
            with self.assertRaises(RuntimeError):
                create_roster_entry(
                    self.db,
                    self.draft_roster_id,
                    self.emp2_id,
                    self.assign2_id,
                    "2028-03-07",
                    "Working",
                )

        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx_keep)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_keep},
            ).scalar_one(),
            "Keep Uncommitted Emp",
        )
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)
        self.db.commit()

        # 4. Pre-savepoint begin_nested() failure rolls back cleanly without PendingRollbackError
        _ = self._create_employee("ECRE_NEST", "BeginNested Fail", available_days=[1])
        with (
            patch.object(
                self.db,
                "begin_nested",
                side_effect=OperationalError("SAVEPOINT", {}, Exception("simulated begin_nested error")),
            ),
            self.assertLogs("app.services.roster_service", level="ERROR"),
        ):
            with self.assertRaises(RuntimeError):
                create_roster_entry(
                    self.db,
                    self.draft_roster_id,
                    self.emp2_id,
                    self.assign2_id,
                    "2028-03-07",
                    "Working",
                )
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_before)
        self.db.commit()

        # 5. Failure during db.commit() in function-owned mode rolls back entry + audit atomically
        self.assertFalse(self.db.in_transaction())
        with (
            patch.object(
                self.db,
                "commit",
                side_effect=OperationalError("COMMIT", {}, Exception("simulated commit failure")),
            ),
            self.assertLogs("app.services.roster_service", level="ERROR"),
        ):
            with self.assertRaises(RuntimeError):
                create_roster_entry(
                    self.db,
                    self.draft_roster_id,
                    self.emp2_id,
                    self.assign2_id,
                    "2028-03-07",
                    "Working",
                )
        self.assertFalse(self.db.in_transaction())
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

    def test_10_duplicate_constraint_translation_and_unrelated_integrity_errors(self) -> None:
        self.db.commit()

        caller_emp = self._create_employee("ECRE_DUPTX", "Dup Caller Keep", available_days=[1])
        outer_tx = self.db.get_transaction()
        entries_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()
        real_execute = self.db.execute

        def make_pg_integrity_error(*, pgcode: str, constraint_name: str, msg: str) -> IntegrityError:
            orig = SimpleNamespace(
                pgcode=pgcode,
                diag=SimpleNamespace(constraint_name=constraint_name),
            )
            return IntegrityError("INSERT INTO roster_entries ...", {}, orig)  # type: ignore[arg-type]

        # 1. Known unique_roster_assignment_date (23505) translates to DuplicateRosterEntryError & preserves caller tx
        def fail_known_duplicate(statement, params=None, *args, **kwargs):
            if "INSERT INTO roster_entries" in str(statement):
                raise make_pg_integrity_error(
                    pgcode="23505",
                    constraint_name="unique_roster_assignment_date",
                    msg="duplicate key",
                )
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_known_duplicate):
            with self.assertRaises(DuplicateRosterEntryError):
                create_roster_entry(
                    self.db,
                    self.draft_roster_id,
                    self.emp1_id,
                    self.assign1_id,
                    "2028-03-06",
                    "Working",
                )

        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_emp},
            ).scalar_one(),
            "Dup Caller Keep",
        )
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

        # HTTP POST maps DuplicateRosterEntryError to 409 Conflict
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db
        with patch.object(self.db, "execute", side_effect=fail_known_duplicate):
            status_409, detail_409 = _asgi_post_json(
                "/api/roster/entries",
                {
                    "roster_id": self.draft_roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_id,
                    "roster_date": "2028-03-06",
                    "schedule_status": "Working",
                },
            )
        self.assertEqual(status_409, 409)
        self.assertIn("already has an entry", detail_409["detail"])

        # HTTP PATCH also maps DuplicateRosterEntryError to 409 Conflict cleanly
        existing_patch_entry = create_roster_entry(
            self.db,
            self.draft_roster_id,
            self.emp2_id,
            self.assign2_id,
            "2028-03-07",
            "Working",
        )

        def fail_update_duplicate(statement, params=None, *args, **kwargs):
            if "UPDATE roster_entries" in str(statement):
                raise make_pg_integrity_error(
                    pgcode="23505",
                    constraint_name="unique_roster_assignment_date",
                    msg="duplicate key on update",
                )
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_update_duplicate):
            status_patch_409, _ = _asgi_patch_json(
                f"/api/roster/entries/{existing_patch_entry['entry_id']}",
                {"shift_start": "10:00:00"},
            )
        self.assertEqual(status_patch_409, 409)

        # 2. Unrelated IntegrityErrors (other unique constraint, FK violation, check violation) stay RuntimeError -> HTTP 500
        for pgcode, cname in (
            ("23505", "some_other_unique_constraint"),
            ("23503", "fk_entry_assignment"),
            ("23514", "check_shift_time"),
        ):
            def fail_unrelated(statement, params=None, _pg=pgcode, _cn=cname, *args, **kwargs):
                if "INSERT INTO roster_entries" in str(statement):
                    raise make_pg_integrity_error(pgcode=_pg, constraint_name=_cn, msg="unrelated integrity")
                return real_execute(statement, params, *args, **kwargs)

            with (
                patch.object(self.db, "execute", side_effect=fail_unrelated),
                self.assertLogs("app.services.roster_service", level="ERROR"),
                self.assertLogs("app.routes.roster_routes", level="ERROR"),
            ):
                status_unrel, detail_unrel = _asgi_post_json(
                    "/api/roster/entries",
                    {
                        "roster_id": self.draft_roster_id,
                        "employee_id": self.emp1_id,
                        "assignment_id": self.assign1_id,
                        "roster_date": "2028-03-10",
                        "schedule_status": "Working",
                    },
                )
                self.assertEqual(status_unrel, 500)
                self.assertNotIn(cname, detail_unrel["detail"])


class ManualRosterEntryConcurrencyTests(unittest.TestCase):
    """Genuine multi-connection PostgreSQL concurrency tests for Phase 5B."""

    def _setup_committed_fixture(self, *, approved_leave_date: date | None = None) -> dict[str, int]:
        setup_db = SessionLocal()
        try:
            brand_id = setup_db.execute(
                text(
                    "INSERT INTO brands (brand_code, brand_name, status) "
                    "VALUES ('BR_CONC_5B', 'Concurrent 5B Brand', 'Active') RETURNING brand_id"
                )
            ).scalar_one()
            proc1_id = setup_db.execute(
                text(
                    "INSERT INTO processes (brand_id, process_code, process_name, status) "
                    "VALUES (:bid, 'PCONC5B_1', 'Concurrent Proc 1', 'Active') RETURNING process_id"
                ),
                {"bid": brand_id},
            ).scalar_one()
            proc2_id = setup_db.execute(
                text(
                    "INSERT INTO processes (brand_id, process_code, process_name, status) "
                    "VALUES (:bid, 'PCONC5B_2', 'Concurrent Proc 2', 'Active') RETURNING process_id"
                ),
                {"bid": brand_id},
            ).scalar_one()
            rule_ids: list[int] = []
            for pid in (proc1_id, proc2_id):
                rid = setup_db.execute(
                    text(
                        "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                        "VALUES (:pid, 'Weekly', DATE '2027-01-01') RETURNING rule_id"
                    ),
                    {"pid": pid},
                ).scalar_one()
                rule_ids.append(int(rid))
                for dow in range(7):
                    setup_db.execute(
                        text(
                            "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                            "VALUES (:rid, :dow, TRUE, 1)"
                        ),
                        {"rid": rid, "dow": dow},
                    )

            emp1_id = setup_db.execute(
                text(
                    "INSERT INTO employees (employee_code, full_name, email, status) "
                    "VALUES ('ECONC5B_1', 'Concurrent Emp 1', 'econc5b1@example.com', 'Active') RETURNING employee_id"
                )
            ).scalar_one()
            emp2_id = setup_db.execute(
                text(
                    "INSERT INTO employees (employee_code, full_name, email, status) "
                    "VALUES ('ECONC5B_2', 'Concurrent Emp 2', 'econc5b2@example.com', 'Active') RETURNING employee_id"
                )
            ).scalar_one()
            for eid in (emp1_id, emp2_id):
                for dow in range(7):
                    setup_db.execute(
                        text(
                            "INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from) "
                            "VALUES (:eid, :dow, 'Available', DATE '2027-01-01')"
                        ),
                        {"eid": eid, "dow": dow},
                    )

            if approved_leave_date is not None:
                setup_db.execute(
                    text(
                        "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                        "VALUES (:eid, :dt, :dt, 'Casual', 'Approved')"
                    ),
                    {"eid": emp1_id, "dt": approved_leave_date},
                )

            assign1_p1 = setup_db.execute(
                text(
                    "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                    "VALUES (:eid, :bid, :pid, DATE '2027-01-01', NULL, 'Active') RETURNING assignment_id"
                ),
                {"eid": emp1_id, "bid": brand_id, "pid": proc1_id},
            ).scalar_one()
            assign1_p2 = setup_db.execute(
                text(
                    "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                    "VALUES (:eid, :bid, :pid, DATE '2027-01-01', NULL, 'Active') RETURNING assignment_id"
                ),
                {"eid": emp1_id, "bid": brand_id, "pid": proc2_id},
            ).scalar_one()
            assign2_p1 = setup_db.execute(
                text(
                    "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                    "VALUES (:eid, :bid, :pid, DATE '2027-01-01', NULL, 'Active') RETURNING assignment_id"
                ),
                {"eid": emp2_id, "bid": brand_id, "pid": proc1_id},
            ).scalar_one()
            assign2_p2 = setup_db.execute(
                text(
                    "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                    "VALUES (:eid, :bid, :pid, DATE '2027-01-01', NULL, 'Active') RETURNING assignment_id"
                ),
                {"eid": emp2_id, "bid": brand_id, "pid": proc2_id},
            ).scalar_one()

            next_version = setup_db.execute(
                text("SELECT COALESCE(MAX(version), 0) + 1 FROM rosters WHERE month = 11 AND year = 2029")
            ).scalar_one()
            roster_id = setup_db.execute(
                text(
                    "INSERT INTO rosters (month, year, version, status, created_by) "
                    "VALUES (11, 2029, :v, 'Draft', 'conc_5b_test') RETURNING roster_id"
                ),
                {"v": int(next_version)},
            ).scalar_one()
            setup_db.commit()

            return {
                "brand_id": int(brand_id),
                "proc1_id": int(proc1_id),
                "proc2_id": int(proc2_id),
                "rule1_id": rule_ids[0],
                "rule2_id": rule_ids[1],
                "emp1_id": int(emp1_id),
                "emp2_id": int(emp2_id),
                "assign1_p1": int(assign1_p1),
                "assign1_p2": int(assign1_p2),
                "assign2_p1": int(assign2_p1),
                "assign2_p2": int(assign2_p2),
                "roster_id": int(roster_id),
            }
        finally:
            setup_db.close()

    def _cleanup_committed_fixture(self, ids: dict[str, int] | None) -> None:
        app.dependency_overrides.clear()
        if not ids:
            return
        cleanup_db = SessionLocal()
        try:
            cleanup_db.execute(text("DELETE FROM roster_entry_audit WHERE roster_id = :rid"), {"rid": ids["roster_id"]})
            cleanup_db.execute(text("DELETE FROM roster_entries WHERE roster_id = :rid"), {"rid": ids["roster_id"]})
            cleanup_db.execute(text("DELETE FROM rosters WHERE roster_id = :rid"), {"rid": ids["roster_id"]})
            cleanup_db.execute(
                text("DELETE FROM employee_assignments WHERE assignment_id IN (:a1, :a2, :a3, :a4)"),
                {
                    "a1": ids["assign1_p1"],
                    "a2": ids["assign1_p2"],
                    "a3": ids["assign2_p1"],
                    "a4": ids["assign2_p2"],
                },
            )
            cleanup_db.execute(
                text("DELETE FROM leaves WHERE employee_id IN (:e1, :e2)"),
                {"e1": ids["emp1_id"], "e2": ids["emp2_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM employee_availability WHERE employee_id IN (:e1, :e2)"),
                {"e1": ids["emp1_id"], "e2": ids["emp2_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM employees WHERE employee_id IN (:e1, :e2)"),
                {"e1": ids["emp1_id"], "e2": ids["emp2_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM process_day_rules WHERE rule_id IN (:r1, :r2)"),
                {"r1": ids["rule1_id"], "r2": ids["rule2_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM process_rules WHERE rule_id IN (:r1, :r2)"),
                {"r1": ids["rule1_id"], "r2": ids["rule2_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM processes WHERE process_id IN (:p1, :p2)"),
                {"p1": ids["proc1_id"], "p2": ids["proc2_id"]},
            )
            cleanup_db.execute(text("DELETE FROM brands WHERE brand_id = :bid"), {"bid": ids["brand_id"]})
            cleanup_db.commit()
        finally:
            cleanup_db.close()

    def test_11_concurrent_working_create_different_assignments_serializes_and_prevents_double_booking(self) -> None:
        # Task 4 #1: Two concurrent Working CREATE requests for same employee & date across different processes
        ids = self._setup_committed_fixture()
        try:
            roster_id = ids["roster_id"]
            emp1_id = ids["emp1_id"]
            target_date = "2029-11-05"

            # Verify deterministic advisory key generation
            k_first = _build_working_entry_lock_key(roster_id, emp1_id, date(2029, 11, 5))
            k_second = _build_working_entry_lock_key(roster_id, emp1_id, date(2029, 11, 5))
            self.assertEqual(k_first, k_second)
            self.assertNotEqual(
                k_first,
                _build_working_entry_lock_key(roster_id, ids["emp2_id"], date(2029, 11, 5)),
            )

            app.dependency_overrides[get_db] = get_db

            db_a = SessionLocal()
            db_a.begin()
            thread_b_started = threading.Event()
            b_result: dict[str, object] = {}

            try:
                res_a = create_roster_entry(
                    db_a,
                    roster_id=roster_id,
                    employee_id=emp1_id,
                    assignment_id=ids["assign1_p1"],
                    roster_date=target_date,
                    schedule_status="Working",
                    changed_by="create_conn_a",
                )
                self.assertEqual(res_a["schedule_status"], "Working")

                def run_b_api() -> None:
                    try:
                        thread_b_started.set()
                        t0 = time_mod.monotonic()
                        status_code, payload = _asgi_post_json(
                            "/api/roster/entries",
                            {
                                "roster_id": roster_id,
                                "employee_id": emp1_id,
                                "assignment_id": ids["assign1_p2"],
                                "roster_date": target_date,
                                "schedule_status": "Working",
                                "changed_by": "create_conn_b",
                            },
                        )
                        b_result["status"] = status_code
                        b_result["payload"] = payload
                        b_result["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        b_result["exc"] = exc

                t_b = threading.Thread(target=run_b_api, daemon=True)
                t_b.start()
                self.assertTrue(thread_b_started.wait(timeout=5))

                threading.Event().wait(0.35)
                self.assertTrue(t_b.is_alive())

                db_a.commit()
            finally:
                if db_a.in_transaction():
                    db_a.rollback()
                db_a.close()

            t_b.join(timeout=5)
            self.assertFalse(t_b.is_alive())
            self.assertNotIn("exc", b_result)
            self.assertGreaterEqual(float(b_result["elapsed"]), 0.25)
            self.assertEqual(b_result["status"], 400)
            self.assertIn("already scheduled on this date", str(b_result["payload"]["detail"]))

            verify_db = SessionLocal()
            try:
                rows = (
                    verify_db.execute(
                        text(
                            "SELECT assignment_id, schedule_status FROM roster_entries "
                            "WHERE roster_id = :rid AND employee_id = :eid AND roster_date = DATE '2029-11-05'"
                        ),
                        {"rid": roster_id, "eid": emp1_id},
                    )
                    .mappings()
                    .all()
                )
                self.assertEqual(len(rows), 1)
                self.assertEqual(int(rows[0]["assignment_id"]), ids["assign1_p1"])
                self.assertEqual(rows[0]["schedule_status"], "Working")
            finally:
                verify_db.close()
        finally:
            self._cleanup_committed_fixture(ids)

    def test_12_concurrent_create_and_update_share_working_advisory_lock(self) -> None:
        # Task 4 #2: Concurrent CREATE and UPDATE for same employee & date
        ids = self._setup_committed_fixture()
        try:
            roster_id = ids["roster_id"]
            emp1_id = ids["emp1_id"]

            seed_db = SessionLocal()
            try:
                created_entry = create_roster_entry(
                    seed_db,
                    roster_id=roster_id,
                    employee_id=emp1_id,
                    assignment_id=ids["assign1_p1"],
                    roster_date="2029-11-05",
                    schedule_status="Working",
                    changed_by="seed",
                )
                entry_id = int(created_entry["entry_id"])
            finally:
                seed_db.close()

            # Direction 1: UPDATE moves entry onto 2029-11-06 and holds lock -> CREATE on 2029-11-06 waits and rejects
            db_a = SessionLocal()
            db_a.begin()
            b_started = threading.Event()
            b_res: dict[str, object] = {}

            try:
                upd_res = update_roster_entry(
                    db_a, entry_id, roster_date="2029-11-06", changed_by="upd_first"
                )
                self.assertEqual(upd_res["roster_date"], "2029-11-06")

                def run_create() -> None:
                    db_b = SessionLocal()
                    try:
                        b_started.set()
                        t0 = time_mod.monotonic()
                        b_res["res"] = create_roster_entry(
                            db_b,
                            roster_id=roster_id,
                            employee_id=emp1_id,
                            assignment_id=ids["assign1_p2"],
                            roster_date="2029-11-06",
                            schedule_status="Working",
                            changed_by="create_second",
                        )
                        b_res["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        b_res["exc"] = exc
                        b_res["elapsed"] = time_mod.monotonic() - t0
                    finally:
                        db_b.close()

                t_c = threading.Thread(target=run_create, daemon=True)
                t_c.start()
                self.assertTrue(b_started.wait(timeout=5))

                threading.Event().wait(0.35)
                self.assertTrue(t_c.is_alive())

                db_a.commit()
            finally:
                if db_a.in_transaction():
                    db_a.rollback()
                db_a.close()

            t_c.join(timeout=5)
            self.assertFalse(t_c.is_alive())
            self.assertGreaterEqual(float(b_res["elapsed"]), 0.25)
            self.assertIsInstance(b_res.get("exc"), ValueError)
            self.assertIn("already scheduled on this date", str(b_res["exc"]))

            # Direction 2: CREATE adds Working on 2029-11-07 and holds lock -> UPDATE moving onto 2029-11-07 waits and rejects
            db_a2 = SessionLocal()
            db_a2.begin()
            b2_started = threading.Event()
            b2_res: dict[str, object] = {}

            try:
                _ = create_roster_entry(
                    db_a2,
                    roster_id=roster_id,
                    employee_id=emp1_id,
                    assignment_id=ids["assign1_p2"],
                    roster_date="2029-11-07",
                    schedule_status="Working",
                    changed_by="create_first",
                )

                def run_update() -> None:
                    db_b = SessionLocal()
                    try:
                        b2_started.set()
                        t0 = time_mod.monotonic()
                        b2_res["res"] = update_roster_entry(
                            db_b, entry_id, roster_date="2029-11-07", changed_by="upd_second"
                        )
                        b2_res["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        b2_res["exc"] = exc
                        b2_res["elapsed"] = time_mod.monotonic() - t0
                    finally:
                        db_b.close()

                t_u = threading.Thread(target=run_update, daemon=True)
                t_u.start()
                self.assertTrue(b2_started.wait(timeout=5))

                threading.Event().wait(0.35)
                self.assertTrue(t_u.is_alive())

                db_a2.commit()
            finally:
                if db_a2.in_transaction():
                    db_a2.rollback()
                db_a2.close()

            t_u.join(timeout=5)
            self.assertFalse(t_u.is_alive())
            self.assertGreaterEqual(float(b2_res["elapsed"]), 0.25)
            self.assertIsInstance(b2_res.get("exc"), ValueError)
            self.assertIn("already scheduled on this date", str(b2_res["exc"]))

            verify_db = SessionLocal()
            try:
                nov6_count = verify_db.execute(
                    text(
                        "SELECT COUNT(*) FROM roster_entries "
                        "WHERE roster_id = :rid AND employee_id = :eid AND roster_date = DATE '2029-11-06' "
                        "AND schedule_status = 'Working'"
                    ),
                    {"rid": roster_id, "eid": emp1_id},
                ).scalar_one()
                nov7_count = verify_db.execute(
                    text(
                        "SELECT COUNT(*) FROM roster_entries "
                        "WHERE roster_id = :rid AND employee_id = :eid AND roster_date = DATE '2029-11-07' "
                        "AND schedule_status = 'Working'"
                    ),
                    {"rid": roster_id, "eid": emp1_id},
                ).scalar_one()
                self.assertEqual(nov6_count, 1)
                self.assertEqual(nov7_count, 1)
            finally:
                verify_db.close()
        finally:
            self._cleanup_committed_fixture(ids)

    def test_13_concurrent_duplicate_create_same_assignment_date_returns_http_409(self) -> None:
        # Task 4 #3: Concurrent duplicate CREATE hits unique_roster_assignment_date -> HTTP 409, not 500
        leave_dt = date(2029, 11, 8)
        ids = self._setup_committed_fixture(approved_leave_date=leave_dt)
        try:
            roster_id = ids["roster_id"]
            emp1_id = ids["emp1_id"]
            assign1_id = ids["assign1_p1"]

            app.dependency_overrides[get_db] = get_db

            db_a = SessionLocal()
            db_a.begin()
            b_started = threading.Event()
            b_res: dict[str, object] = {}

            try:
                res_a = create_roster_entry(
                    db_a,
                    roster_id=roster_id,
                    employee_id=emp1_id,
                    assignment_id=assign1_id,
                    roster_date="2029-11-08",
                    schedule_status="Leave",
                    changed_by="dup_conn_a",
                )
                self.assertEqual(res_a["schedule_status"], "Leave")

                def run_dup_api() -> None:
                    try:
                        b_started.set()
                        t0 = time_mod.monotonic()
                        status_code, payload = _asgi_post_json(
                            "/api/roster/entries",
                            {
                                "roster_id": roster_id,
                                "employee_id": emp1_id,
                                "assignment_id": assign1_id,
                                "roster_date": "2029-11-08",
                                "schedule_status": "Leave",
                                "changed_by": "dup_conn_b",
                            },
                        )
                        b_res["status"] = status_code
                        b_res["payload"] = payload
                        b_res["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        b_res["exc"] = exc

                t_b = threading.Thread(target=run_dup_api, daemon=True)
                t_b.start()
                self.assertTrue(b_started.wait(timeout=5))

                # PostgreSQL unique index blocks B on A's uncommitted duplicate insert until commit
                threading.Event().wait(0.35)
                self.assertTrue(t_b.is_alive())

                db_a.commit()
            finally:
                if db_a.in_transaction():
                    db_a.rollback()
                db_a.close()

            t_b.join(timeout=5)
            self.assertFalse(t_b.is_alive())
            self.assertNotIn("exc", b_res)
            self.assertGreaterEqual(float(b_res["elapsed"]), 0.25)
            self.assertEqual(b_res["status"], 409)
            self.assertIn("already has an entry", str(b_res["payload"]["detail"]))

            verify_db = SessionLocal()
            try:
                self.assertEqual(
                    verify_db.execute(
                        text(
                            "SELECT COUNT(*) FROM roster_entries "
                            "WHERE roster_id = :rid AND assignment_id = :aid AND roster_date = DATE '2029-11-08'"
                        ),
                        {"rid": roster_id, "aid": assign1_id},
                    ).scalar_one(),
                    1,
                )
                audits = (
                    verify_db.execute(
                        text(
                            "SELECT changed_by FROM roster_entry_audit WHERE roster_id = :rid"
                        ),
                        {"rid": roster_id},
                    )
                    .scalars()
                    .all()
                )
                self.assertEqual(audits, ["dup_conn_a"])
            finally:
                verify_db.close()
        finally:
            self._cleanup_committed_fixture(ids)

    def test_14_update_lock_ordering_for_changed_employee_and_date(self) -> None:
        # Task 4 #4: Lock ordering & consistent locking of both old and new (roster, emp, date) keys
        ids = self._setup_committed_fixture()
        try:
            roster_id = ids["roster_id"]
            emp1_id = ids["emp1_id"]
            emp2_id = ids["emp2_id"]

            # 1. Verify sorted lock key acquisition order regardless of whether old_key < new_key or old_key > new_key
            d_early = date(2029, 11, 5)
            d_late = date(2029, 11, 12)
            key_1 = _build_working_entry_lock_key(roster_id, emp1_id, d_early)
            key_2 = _build_working_entry_lock_key(roster_id, emp2_id, d_late)
            expected_sorted_pair = sorted([key_1, key_2])

            seed_db = SessionLocal()
            try:
                e_fwd = create_roster_entry(
                    seed_db, roster_id, emp1_id, ids["assign1_p1"], d_early, "Working"
                )["entry_id"]

                captured_locks: list[tuple[int, int]] = []
                real_execute = seed_db.execute

                def spy_locks(statement, params=None, *args, **kwargs):
                    if "pg_advisory_xact_lock" in str(statement) and isinstance(params, dict):
                        captured_locks.append((int(params["lock_key_1"]), int(params["lock_key_2"])))
                    return real_execute(statement, params, *args, **kwargs)

                # Forward update: (emp1, d_early) -> (emp2, d_late)
                with patch.object(seed_db, "execute", side_effect=spy_locks):
                    update_roster_entry(
                        seed_db, e_fwd, employee_id=emp2_id, assignment_id=ids["assign2_p1"], roster_date=d_late
                    )
                self.assertEqual(captured_locks, expected_sorted_pair)

                # Reverse update: (emp2, d_late) -> (emp1, d_early) MUST still acquire in exact same sorted order!
                captured_locks.clear()
                with patch.object(seed_db, "execute", side_effect=spy_locks):
                    update_roster_entry(
                        seed_db, e_fwd, employee_id=emp1_id, assignment_id=ids["assign1_p1"], roster_date=d_early
                    )
                self.assertEqual(captured_locks, expected_sorted_pair)
            finally:
                seed_db.close()

            # 2. Prove BOTH old AND new keys are locked while UPDATE holds lock:
            #    Connection A moves e_fwd from 2029-11-05 -> 2029-11-06;
            #    Thread B (old date 2029-11-05) and Thread C (new date 2029-11-06) both wait cleanly on A!
            db_a = SessionLocal()
            db_a.begin()
            old_started = threading.Event()
            new_started = threading.Event()
            old_res: dict[str, object] = {}
            new_res: dict[str, object] = {}

            try:
                _ = update_roster_entry(db_a, e_fwd, roster_date="2029-11-06", changed_by="move_emp1")

                def create_on_old_key() -> None:
                    db_b = SessionLocal()
                    try:
                        old_started.set()
                        t0 = time_mod.monotonic()
                        old_res["entry"] = create_roster_entry(
                            db_b, roster_id, emp1_id, ids["assign1_p2"], "2029-11-05", "Working"
                        )
                        old_res["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        old_res["exc"] = exc
                    finally:
                        db_b.close()

                def create_on_new_key() -> None:
                    db_c = SessionLocal()
                    try:
                        new_started.set()
                        t0 = time_mod.monotonic()
                        new_res["entry"] = create_roster_entry(
                            db_c, roster_id, emp1_id, ids["assign1_p2"], "2029-11-06", "Working"
                        )
                        new_res["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        new_res["exc"] = exc
                        new_res["elapsed"] = time_mod.monotonic() - t0
                    finally:
                        db_c.close()

                t_old = threading.Thread(target=create_on_old_key, daemon=True)
                t_new = threading.Thread(target=create_on_new_key, daemon=True)
                t_old.start()
                t_new.start()
                self.assertTrue(old_started.wait(timeout=5))
                self.assertTrue(new_started.wait(timeout=5))

                threading.Event().wait(0.35)
                self.assertTrue(t_old.is_alive())
                self.assertTrue(t_new.is_alive())

                db_a.commit()
            finally:
                if db_a.in_transaction():
                    db_a.rollback()
                db_a.close()

            t_old.join(timeout=5)
            t_new.join(timeout=5)
            self.assertFalse(t_old.is_alive())
            self.assertFalse(t_new.is_alive())
            # Old date vacated by UPDATE now succeeds; new date occupied by UPDATE rejects
            self.assertNotIn("exc", old_res)
            self.assertGreaterEqual(float(old_res["elapsed"]), 0.25)
            self.assertIsInstance(new_res.get("exc"), ValueError)
            self.assertGreaterEqual(float(new_res["elapsed"]), 0.25)

            # 3. Simultaneous cross-swap attempts with Barrier(2) must complete with zero PostgreSQL DeadlockDetected
            seed_swap_db = SessionLocal()
            try:
                e_swap_1 = create_roster_entry(
                    seed_swap_db, roster_id, emp1_id, ids["assign1_p1"], "2029-11-19", "Working"
                )["entry_id"]
                e_swap_2 = create_roster_entry(
                    seed_swap_db, roster_id, emp2_id, ids["assign2_p1"], "2029-11-20", "Working"
                )["entry_id"]
            finally:
                seed_swap_db.close()

            barrier = threading.Barrier(2)
            swap_errors: list[Exception] = []

            def run_swap(entry_target: int, new_emp: int, new_assign: int, new_dt: str) -> None:
                db_s = SessionLocal()
                try:
                    barrier.wait(timeout=5)
                    update_roster_entry(
                        db_s,
                        entry_target,
                        employee_id=new_emp,
                        assignment_id=new_assign,
                        roster_date=new_dt,
                    )
                except ValueError:
                    pass  # Expected business rejection once first swap holds target date
                except Exception as exc:  # noqa: BLE001
                    swap_errors.append(exc)
                finally:
                    db_s.close()

            ts1 = threading.Thread(
                target=run_swap, args=(e_swap_1, emp2_id, ids["assign2_p2"], "2029-11-20"), daemon=True
            )
            ts2 = threading.Thread(
                target=run_swap, args=(e_swap_2, emp1_id, ids["assign1_p2"], "2029-11-19"), daemon=True
            )
            ts1.start()
            ts2.start()
            ts1.join(timeout=5)
            ts2.join(timeout=5)
            self.assertEqual(swap_errors, [])
        finally:
            self._cleanup_committed_fixture(ids)


if __name__ == "__main__":
    unittest.main()
