import asyncio
import json
import os
import sys
import threading
import time as time_mod
import unittest
from datetime import date, time
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import SessionLocal, engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.roster_service import (  # noqa: E402
    DraftRosterRequiredError,
    RosterEntryNotFoundError,
    delete_roster_entry,
    update_roster_entry,
    validate_daily_roster,
)


def _asgi_patch_json(path: str, body_dict: dict) -> tuple[int, dict]:
    """Invoke a FastAPI PATCH JSON endpoint in-process without requiring httpx."""
    raw_body = json.dumps(body_dict).encode("utf-8")

    async def _call() -> tuple[int, dict]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "PATCH",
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
        status_code = next(
            m["status"] for m in messages if m["type"] == "http.response.start"
        )
        body = b"".join(
            m.get("body", b"") for m in messages if m["type"] == "http.response.body"
        )
        return status_code, json.loads(body.decode("utf-8"))

    return asyncio.run(_call())


class RosterEntryUpdateTests(unittest.TestCase):
    """Comprehensive PostgreSQL-backed tests for Module 6 Phase 2 (Update Existing Roster Entry)."""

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

        # Isolate seeded processes from interfering in eligibility/validation queries
        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_UPD6', 'Update Entry Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()
        self.other_brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_UPD6_OTHER', 'Other Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

        self.draft_roster_id = self._create_roster(month=3, year=2028, status="Draft")

        # Primary queue open Mon-Fri (dow 1..5), Closed Sun (0) & Sat (6)
        self.proc_id = self._create_process(
            "PUPD1",
            "Update Primary Queue",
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
        # Secondary queue open Mon-Fri (dow 1..5)
        self.proc2_id = self._create_process(
            "PUPD2",
            "Update Secondary Queue",
            weekday_staff={
                1: (True, 1),
                2: (True, 1),
                3: (True, 1),
                4: (True, 1),
                5: (True, 1),
            },
        )

        # Employees available Mon-Fri (1..5), Weekly Off Sat (6) & Sun (0)
        self.emp1_id = self._create_employee(
            "EUPD1", "Alice Update", available_days=[1, 2, 3, 4, 5]
        )
        self.emp2_id = self._create_employee(
            "EUPD2", "Bob Update", available_days=[1, 2, 3, 4, 5]
        )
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
        brand_id: int | None = None,
        weekday_staff: dict[int, tuple[bool, int]] | None = None,
        status: str = "Active",
    ) -> int:
        proc_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, :code, :name, :status) RETURNING process_id"
            ),
            {
                "bid": self.brand_id if brand_id is None else brand_id,
                "code": code,
                "name": name,
                "status": status,
            },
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
        brand_id: int | None = None,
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
                "bid": self.brand_id if brand_id is None else brand_id,
                "pid": process_id,
                "start": start_date,
                "end": end_date,
                "status": status,
            },
        ).scalar_one()

    def _insert_entry(
        self,
        *,
        roster_id: int | None = None,
        employee_id: int | None = None,
        assignment_id: int | None = None,
        roster_date: date = date(2028, 3, 6),
        schedule_status: str = "Working",
        shift_start: time | None = time(9, 0),
        shift_end: time | None = time(17, 0),
        is_manual_change: bool = False,
    ) -> int:
        return self.db.execute(
            text(
                "INSERT INTO roster_entries "
                "(roster_id, employee_id, assignment_id, roster_date, schedule_status, shift_start, shift_end, is_manual_change) "
                "VALUES (:rid, :eid, :aid, :d, :st, :ss, :se, :manual) RETURNING entry_id"
            ),
            {
                "rid": self.draft_roster_id if roster_id is None else roster_id,
                "eid": self.emp1_id if employee_id is None else employee_id,
                "aid": self.assign1_id if assignment_id is None else assignment_id,
                "d": roster_date,
                "st": schedule_status,
                "ss": shift_start,
                "se": shift_end,
                "manual": is_manual_change,
            },
        ).scalar_one()

    # =========================================================================
    # Scenarios 1-6, 15: Successful Updates, Self-Exclusion, Partial & Nulls
    # =========================================================================

    def test_01_shift_update_partial_preservation_and_audit_snapshots(self) -> None:
        # Scenario 1 (shift update), Scenario 5 (partial update), Scenario 15 (excluded from self-conflict)
        # Start with an auto-generated entry (is_manual_change=False) on Monday 2028-03-06
        entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(17, 0),
            is_manual_change=False,
        )
        entries_count_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()

        res = update_roster_entry(
            self.db,
            entry_id,
            shift_start="10:30",
            changed_by="lead_scheduler",
        )

        # Must update in-place (not insert a new row) and retain roster_id and omitted fields
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_count_before)
        self.assertEqual(res["entry_id"], entry_id)
        self.assertEqual(res["roster_id"], self.draft_roster_id)
        self.assertEqual(res["employee_id"], self.emp1_id)
        self.assertEqual(res["assignment_id"], self.assign1_id)
        self.assertEqual(res["roster_date"], "2028-03-06")
        self.assertEqual(res["schedule_status"], "Working")
        self.assertEqual(res["shift_start"], "10:30:00")
        self.assertEqual(res["shift_end"], "17:00:00")  # preserved omitted shift_end
        self.assertTrue(res["is_manual_change"])
        self.assertEqual(res["change_action"], "UPDATE")
        self.assertEqual(res["changed_by"], "lead_scheduler")
        self.assertGreater(res["audit_id"], 0)
        self.assertIsNotNone(res["changed_at"])

        audit_row = (
            self.db.execute(
                text(
                    "SELECT roster_id, entry_id, change_action, old_values, new_values, changed_by "
                    "FROM roster_entry_audit WHERE audit_id = :aid"
                ),
                {"aid": res["audit_id"]},
            )
            .mappings()
            .one()
        )
        self.assertEqual(audit_row["roster_id"], self.draft_roster_id)
        self.assertEqual(audit_row["entry_id"], entry_id)
        self.assertEqual(audit_row["change_action"], "UPDATE")
        self.assertEqual(audit_row["changed_by"], "lead_scheduler")

        old_snap = audit_row["old_values"]
        new_snap = audit_row["new_values"]
        self.assertEqual(old_snap["shift_start"], "09:00:00")
        self.assertEqual(old_snap["shift_end"], "17:00:00")
        self.assertFalse(old_snap["is_manual_change"])
        self.assertEqual(new_snap["shift_start"], "10:30:00")
        self.assertEqual(new_snap["shift_end"], "17:00:00")
        self.assertTrue(new_snap["is_manual_change"])

    def test_02_assignment_employee_and_status_updates_with_self_exclusion(self) -> None:
        # Scenario 2 (assignment update), Scenario 3 (employee + matching assignment update),
        # Scenario 4 (schedule_status updates), Scenario 6 (explicit null clears shift timings)
        entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(17, 30),
        )

        # Scenario 2: Same employee updates assignment_id from assign1_id to assign1_proc2_id on same date
        res_assign = update_roster_entry(
            self.db,
            entry_id,
            assignment_id=self.assign1_proc2_id,
            changed_by="mgr1",
        )
        self.assertEqual(res_assign["employee_id"], self.emp1_id)
        self.assertEqual(res_assign["assignment_id"], self.assign1_proc2_id)
        self.assertEqual(res_assign["roster_date"], "2028-03-06")

        # Scenario 3: Swap employee_id + matching assignment_id together
        res_emp = update_roster_entry(
            self.db,
            entry_id,
            employee_id=self.emp2_id,
            assignment_id=self.assign2_id,
            changed_by="mgr2",
        )
        self.assertEqual(res_emp["employee_id"], self.emp2_id)
        self.assertEqual(res_emp["assignment_id"], self.assign2_id)

        # Scenario 6: Explicit null clears shift_start and shift_end independently
        res_clear = update_roster_entry(
            self.db,
            entry_id,
            shift_start=None,
            shift_end=None,
        )
        self.assertIsNone(res_clear["shift_start"])
        self.assertIsNone(res_clear["shift_end"])

        # Scenario 4: Working -> Leave (when approved leave exists), then change date back to Working
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Casual', 'Approved')"
            ),
            {"eid": self.emp2_id},
        )
        res_leave = update_roster_entry(
            self.db,
            entry_id,
            schedule_status="leave",
        )
        self.assertEqual(res_leave["schedule_status"], "Leave")

        # Leave -> Working on next day 2028-03-07 (Tuesday, no leave)
        res_back_to_working = update_roster_entry(
            self.db,
            entry_id,
            roster_date="2028-03-07",
            schedule_status="Working",
            shift_start="08:00",
            shift_end="16:00",
        )
        self.assertEqual(res_back_to_working["roster_date"], "2028-03-07")
        self.assertEqual(res_back_to_working["schedule_status"], "Working")
        self.assertEqual(res_back_to_working["shift_start"], "08:00:00")

    # =========================================================================
    # Scenarios 7-13, 19-20: Payload, Entity, Date, Shift & Roster Rejections
    # =========================================================================

    def test_03_nulls_empty_unknown_fields_and_invalid_shift_timings_rejected(self) -> None:
        # Scenarios 7, 8, 19 (+ explicit null clears one shift field cleanly)
        entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(17, 0),
        )

        # Empty update or changed_by-only update rejected (Scenario 8)
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id)
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, changed_by="mgr_only")

        # Attempting to update roster_id or unknown field rejected
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_id=self.draft_roster_id)

        # Invalid entry_id rejected
        for bad_id in (0, -1, True, False, "1"):
            with self.assertRaises(ValueError):
                update_roster_entry(self.db, bad_id, shift_start="10:00")  # type: ignore[arg-type]
        with self.assertRaises(RosterEntryNotFoundError):
            update_roster_entry(self.db, 9999999, shift_start="10:00")

        # Explicit null for non-nullable fields rejected (Scenario 7)
        for non_null_field in ("employee_id", "assignment_id", "roster_date", "schedule_status"):
            with self.assertRaises(ValueError):
                update_roster_entry(self.db, entry_id, **{non_null_field: None})

        # Invalid shift timings (Scenario 19), including against retained existing shift_end/shift_start
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, shift_start="17:00")  # equals existing shift_end=17:00
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, shift_end="08:00")  # earlier than existing shift_start=09:00
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, shift_start="14:00", shift_end="14:00")
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, shift_start="bad-time")

        # Invalid changed_by
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, shift_start="10:00", changed_by="x" * 101)

    def test_04_employee_assignment_date_month_and_non_draft_roster_rejections(self) -> None:
        # Scenarios 9, 10, 11, 12, 13, 20
        entry_id = self._insert_entry(roster_date=date(2028, 3, 6), schedule_status="Working")

        # Scenario 9: Employee not found / inactive
        with self.assertRaises(LookupError):
            update_roster_entry(self.db, entry_id, employee_id=9999999)
        inactive_emp = self._create_employee(
            "EUPD_INACT", "Inactive Emp", status="Inactive", available_days=[1, 2, 3, 4, 5]
        )
        inactive_emp_assign = self._assign(inactive_emp, self.proc_id)
        with self.assertRaises(ValueError):
            update_roster_entry(
                self.db, entry_id, employee_id=inactive_emp, assignment_id=inactive_emp_assign
            )

        # Scenario 10: Assignment not found / inactive
        with self.assertRaises(LookupError):
            update_roster_entry(self.db, entry_id, assignment_id=9999999)
        inactive_assign = self._assign(self.emp1_id, self.proc2_id, status="Inactive")
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, assignment_id=inactive_assign)

        # Scenario 11: Employee-assignment mismatch (omitting employee or omitting assignment)
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, assignment_id=self.assign2_id)
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, employee_id=self.emp2_id)

        # Scenario 12: Assignment outside effective date range on final roster_date
        dated_assign = self._assign(
            self.emp1_id,
            self.proc2_id,
            start_date=date(2028, 3, 10),
            end_date=date(2028, 3, 20),
        )
        with self.assertRaises(ValueError):
            # entry is currently 2028-03-06 (< 2028-03-10)
            update_roster_entry(self.db, entry_id, assignment_id=dated_assign)
        with self.assertRaises(ValueError):
            # 2028-03-21 (> 2028-03-20)
            update_roster_entry(
                self.db, entry_id, assignment_id=dated_assign, roster_date="2028-03-21"
            )

        # Scenario 13: Date outside target Draft roster month/year
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_date="2028-04-03")
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_date="2029-03-06")

        # Scenario 20: Published, Finalised, Archived rosters rejected
        pub_roster = self._create_roster(month=3, year=2028, status="Published")
        fin_roster = self._create_roster(month=3, year=2028, status="Finalised")
        arch_roster = self._create_roster(month=3, year=2028, status="Archived")
        pub_entry = self._insert_entry(roster_id=pub_roster, roster_date=date(2028, 3, 6))
        fin_entry = self._insert_entry(roster_id=fin_roster, roster_date=date(2028, 3, 7))
        arch_entry = self._insert_entry(roster_id=arch_roster, roster_date=date(2028, 3, 8))

        with self.assertRaises(DraftRosterRequiredError):
            update_roster_entry(self.db, pub_entry, shift_start="10:00")
        with self.assertRaises(DraftRosterRequiredError):
            update_roster_entry(self.db, fin_entry, shift_start="10:00")
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, arch_entry, shift_start="10:00")

    # =========================================================================
    # Scenarios 14, 16, 17, 18: Eligibility, Duplicate & Non-Working Checks
    # =========================================================================

    def test_05_working_eligibility_duplicates_and_other_working_conflicts_rejected(self) -> None:
        # Scenarios 14, 16, 17
        entry_id = self._insert_entry(roster_date=date(2028, 3, 6), schedule_status="Working")

        # Scenario 14: Closed process weekday (Sat 2028-03-04) rejected for Working
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_date="2028-03-04")

        # Scenario 14: Inactive process rejected for Working
        inact_proc = self._create_process(
            "PUPD_INACT", "Inactive Queue", weekday_staff={1: (True, 1)}, status="Inactive"
        )
        assign_inact_proc = self._assign(self.emp1_id, inact_proc)
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, assignment_id=assign_inact_proc)

        # Scenario 14: Approved Leave blocks moving Working entry onto 2028-03-08 (Wednesday)
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-08', DATE '2028-03-08', 'Annual', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_date="2028-03-08")

        # Scenario 14: Approved Comp-Off blocks moving Working entry onto 2028-03-09 (Thursday)
        self.db.execute(
            text(
                "INSERT INTO comp_offs (employee_id, earned_date, off_date, status) "
                "VALUES (:eid, DATE '2028-03-04', DATE '2028-03-09', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_date="2028-03-09")

        # Scenario 16: Duplicate (roster_id, assignment_id, roster_date) on another existing entry rejected
        self._insert_entry(
            employee_id=self.emp1_id,
            assignment_id=self.assign1_id,
            roster_date=date(2028, 3, 10),
            schedule_status="Working",
        )
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_date="2028-03-10")

        # Scenario 17: Another Working assignment for same employee/date rejects moving into that date
        self._insert_entry(
            employee_id=self.emp1_id,
            assignment_id=self.assign1_proc2_id,
            roster_date=date(2028, 3, 13),
            schedule_status="Working",
        )
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_date="2028-03-13")

    def test_06_non_working_status_updates_valid_and_invalid(self) -> None:
        # Scenario 18: Weekly Off, Leave, Comp-Off, Public Holiday Off + invalid statuses
        entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=None,
            shift_end=None,
        )

        # Invalid Weekly Off on Monday (Available weekday)
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, schedule_status="Weekly Off")
        # Valid Weekly Off on Saturday 2028-03-04
        res_wo = update_roster_entry(
            self.db, entry_id, roster_date="2028-03-04", schedule_status="Weekly Off"
        )
        self.assertEqual(res_wo["schedule_status"], "Weekly Off")

        # Invalid Leave without Approved leave
        with self.assertRaises(ValueError):
            update_roster_entry(
                self.db, entry_id, roster_date="2028-03-14", schedule_status="Leave"
            )

        # Invalid Comp-Off without Approved comp-off; Valid Comp-Off when Approved
        with self.assertRaises(ValueError):
            update_roster_entry(
                self.db, entry_id, roster_date="2028-03-15", schedule_status="Comp-Off"
            )
        self.db.execute(
            text(
                "INSERT INTO comp_offs (employee_id, earned_date, off_date, status) "
                "VALUES (:eid, DATE '2028-03-04', DATE '2028-03-15', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        res_co = update_roster_entry(
            self.db, entry_id, roster_date="2028-03-15", schedule_status="comp-off"
        )
        self.assertEqual(res_co["schedule_status"], "Comp-Off")

        # Invalid Public Holiday Off on other brand holiday or non-holiday; Valid on matching brand holiday
        other_cal_id = self.db.execute(
            text(
                "INSERT INTO holiday_calendars (calendar_name, status) "
                "VALUES ('Mod6 Upd Other Cal', 'Active') RETURNING calendar_id"
            )
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from) "
                "VALUES (:cid, :bid, DATE '2027-01-01')"
            ),
            {"cid": other_cal_id, "bid": self.other_brand_id},
        )
        self.db.execute(
            text(
                "INSERT INTO public_holidays (calendar_id, holiday_date, holiday_name) "
                "VALUES (:cid, DATE '2028-03-16', 'Other Brand Day')"
            ),
            {"cid": other_cal_id},
        )
        with self.assertRaises(ValueError):
            update_roster_entry(
                self.db,
                entry_id,
                roster_date="2028-03-16",
                schedule_status="Public Holiday Off",
            )
        brand_cal_id = self.db.execute(
            text(
                "INSERT INTO holiday_calendars (calendar_name, status) "
                "VALUES ('Mod6 Upd Brand Cal', 'Active') RETURNING calendar_id"
            )
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from) "
                "VALUES (:cid, :bid, DATE '2027-01-01')"
            ),
            {"cid": brand_cal_id, "bid": self.brand_id},
        )
        self.db.execute(
            text(
                "INSERT INTO public_holidays (calendar_id, holiday_date, holiday_name) "
                "VALUES (:cid, DATE '2028-03-17', 'Update Brand Holiday')"
            ),
            {"cid": brand_cal_id},
        )
        res_ph = update_roster_entry(
            self.db,
            entry_id,
            roster_date="2028-03-17",
            schedule_status="Public Holiday Off",
        )
        self.assertEqual(res_ph["schedule_status"], "Public Holiday Off")

        # Unsupported schedule_status name
        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, schedule_status="Remote")

    # =========================================================================
    # Scenarios 21-24: Atomic Rollback, Side-Effect Isolation, Transactions & API
    # =========================================================================

    def test_07_audit_failure_rolls_back_update_and_preserves_validation_history(self) -> None:
        # Scenario 21 (audit failure rollback) + Scenario 22 (previous runs/conflicts unchanged & no auto-validation)
        entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(17, 0),
            is_manual_change=False,
        )
        existing_run = validate_daily_roster(
            self.db, self.draft_roster_id, "2028-03-06", validated_by="pre_update"
        )
        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        conflicts_before = self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one()
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()

        real_execute = self.db.execute

        def fail_audit_insert(statement, params=None, *args, **kwargs):
            if "INSERT INTO roster_entry_audit" in str(statement):
                raise RuntimeError("Simulated UPDATE audit insert failure")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_audit_insert):
            with self.assertRaises(RuntimeError):
                update_roster_entry(
                    self.db, entry_id, shift_start="11:00", changed_by="mgr"
                )

        # Row must remain unchanged and no audit row written
        persisted = (
            self.db.execute(
                text(
                    "SELECT shift_start, shift_end, is_manual_change FROM roster_entries WHERE entry_id = :eid"
                ),
                {"eid": entry_id},
            )
            .mappings()
            .one()
        )
        self.assertEqual(persisted["shift_start"], time(9, 0))
        self.assertEqual(persisted["shift_end"], time(17, 0))
        self.assertFalse(persisted["is_manual_change"])
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

        # Successful update must NOT invoke validate_daily_roster / validate_monthly_roster / generate_monthly_roster
        with (
            patch(
                "app.services.roster_service.validate_daily_roster",
                side_effect=AssertionError("Auto daily validation must not run"),
            ),
            patch(
                "app.services.roster_service.validate_monthly_roster",
                side_effect=AssertionError("Auto monthly validation must not run"),
            ),
            patch(
                "app.services.roster_service.generate_monthly_roster",
                side_effect=AssertionError("Auto roster regeneration must not run"),
            ),
        ):
            updated = update_roster_entry(self.db, entry_id, shift_start="11:00")

        self.assertEqual(updated["shift_start"], "11:00:00")
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one(), runs_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one(), conflicts_before)
        self.assertEqual(
            self.db.execute(
                text("SELECT validation_status FROM roster_validation_runs WHERE validation_id = :vid"),
                {"vid": existing_run["validation_id"]},
            ).scalar_one(),
            existing_run["validation_status"],
        )

    def test_08_caller_owned_transaction_and_begin_nested_failure_preservation(self) -> None:
        # Scenario 23: Caller-owned transaction preservation + begin_nested() flush failure handling
        entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(17, 0),
        )
        self.db.commit()  # Flush fixture into outer savepoint; self.db.in_transaction() is now False

        # 1. Active caller transaction stays open after successful update and rolls back together
        caller_emp = self._create_employee("EUPD_TX", "Caller Tx Emp", available_days=[1])
        self.assertTrue(self.db.in_transaction())
        outer_tx = self.db.get_transaction()

        res_ok = update_roster_entry(self.db, entry_id, shift_start="10:00", changed_by="tx_user")
        self.assertEqual(res_ok["shift_start"], "10:00:00")
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)

        # Rolling back caller transaction reverts both caller_emp and entry update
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
                text("SELECT shift_start FROM roster_entries WHERE entry_id = :eid"),
                {"eid": entry_id},
            ).scalar_one(),
            time(9, 0),
        )
        self.db.commit()

        # 2. Validation/audit failure inside savepoint preserves caller's prior uncommitted work
        caller_keep = self._create_employee("EUPD_KEEP", "Keep Uncommitted Emp", available_days=[1])
        outer_tx_fail = self.db.get_transaction()

        with self.assertRaises(ValueError):
            update_roster_entry(self.db, entry_id, roster_date="2028-04-03")  # outside month

        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx_fail)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_keep},
            ).scalar_one(),
            "Keep Uncommitted Emp",
        )
        self.db.commit()

        # 3. Pre-savepoint begin_nested() failure cleanly rolls back broken session (no PendingRollbackError)
        _ = self._create_employee("EUPD_NEST", "BeginNested Fail", available_days=[1])
        with patch.object(
            self.db,
            "begin_nested",
            side_effect=OperationalError("SAVEPOINT", {}, Exception("simulated begin_nested flush error")),
        ):
            with self.assertRaises(RuntimeError):
                update_roster_entry(self.db, entry_id, shift_start="10:30")
        # Session remains usable for subsequent queries after rollback
        self.assertEqual(
            self.db.execute(
                text("SELECT shift_start FROM roster_entries WHERE entry_id = :eid"),
                {"eid": entry_id},
            ).scalar_one(),
            time(9, 0),
        )
        self.db.commit()

        # 4. Function-owned transaction (in_transaction() == False) commits cleanly
        self.assertFalse(self.db.in_transaction())
        res_owned = update_roster_entry(self.db, entry_id, shift_start="11:30", changed_by="owned_commit")
        self.assertEqual(res_owned["shift_start"], "11:30:00")
        self.assertFalse(self.db.in_transaction())
        self.assertEqual(
            self.db.execute(
                text("SELECT shift_start FROM roster_entries WHERE entry_id = :eid"),
                {"eid": entry_id},
            ).scalar_one(),
            time(11, 30),
        )

    def test_09_api_patch_roster_entries_http_200_and_error_codes(self) -> None:
        # Scenario 24 (+ HTTP verification of Scenarios 5, 6, 7, 8)
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db

        openapi_paths = app.openapi()["paths"]
        self.assertIn("/api/roster/entries/{entry_id}", openapi_paths)
        self.assertIn("patch", openapi_paths["/api/roster/entries/{entry_id}"])

        entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(17, 0),
        )

        # 200 OK - partial PATCH updating only shift_start preserves shift_end
        status_200, payload_200 = _asgi_patch_json(
            f"/api/roster/entries/{entry_id}",
            {"shift_start": "10:00:00", "changed_by": "patch_mgr"},
        )
        self.assertEqual(status_200, 200)
        self.assertEqual(payload_200["entry_id"], entry_id)
        self.assertEqual(payload_200["roster_id"], self.draft_roster_id)
        self.assertEqual(payload_200["shift_start"], "10:00:00")
        self.assertEqual(payload_200["shift_end"], "17:00:00")
        self.assertEqual(payload_200["change_action"], "UPDATE")
        self.assertEqual(payload_200["changed_by"], "patch_mgr")
        self.assertTrue(payload_200["is_manual_change"])

        # 200 OK - explicit null clears shift_start while omitting shift_end preserves it
        status_clear, payload_clear = _asgi_patch_json(
            f"/api/roster/entries/{entry_id}",
            {"shift_start": None},
        )
        self.assertEqual(status_clear, 200)
        self.assertIsNone(payload_clear["shift_start"])
        self.assertEqual(payload_clear["shift_end"], "17:00:00")

        # 422 Unprocessable Entity - explicit null for non-nullable fields
        for bad_null_field in ("employee_id", "assignment_id", "roster_date", "schedule_status"):
            status_null, _ = _asgi_patch_json(
                f"/api/roster/entries/{entry_id}",
                {bad_null_field: None},
            )
            self.assertEqual(status_null, 422)

        # 422 Unprocessable Entity - empty PATCH, changed_by-only PATCH, and unknown extra fields (roster_id)
        status_empty, _ = _asgi_patch_json(f"/api/roster/entries/{entry_id}", {})
        self.assertEqual(status_empty, 422)
        status_actor_only, _ = _asgi_patch_json(
            f"/api/roster/entries/{entry_id}", {"changed_by": "only_actor"}
        )
        self.assertEqual(status_actor_only, 422)
        status_roster_id_only, _ = _asgi_patch_json(
            f"/api/roster/entries/{entry_id}", {"roster_id": self.draft_roster_id}
        )
        self.assertEqual(status_roster_id_only, 422)
        status_roster_id_extra, _ = _asgi_patch_json(
            f"/api/roster/entries/{entry_id}",
            {"roster_id": self.draft_roster_id, "shift_start": "09:30"},
        )
        self.assertEqual(status_roster_id_extra, 422)
        status_unknown_extra, _ = _asgi_patch_json(
            f"/api/roster/entries/{entry_id}",
            {"unexpected_field": "abc", "shift_start": "09:30"},
        )
        self.assertEqual(status_unknown_extra, 422)

        # 404 Not Found - missing entry_id or missing employee_id
        status_404_entry, _ = _asgi_patch_json(
            "/api/roster/entries/9999999",
            {"shift_start": "09:00"},
        )
        self.assertEqual(status_404_entry, 404)
        status_404_emp, _ = _asgi_patch_json(
            f"/api/roster/entries/{entry_id}",
            {"employee_id": 9999999},
        )
        self.assertEqual(status_404_emp, 404)

        # 400 Bad Request - date outside roster month
        status_400, detail_400 = _asgi_patch_json(
            f"/api/roster/entries/{entry_id}",
            {"roster_date": "2028-04-03"},
        )
        self.assertEqual(status_400, 400)
        self.assertIn("does not match requested roster_date", detail_400["detail"])

        # 500 Internal Server Error hides raw SQL error details
        with (
            patch(
                "app.routes.roster_routes.update_roster_entry",
                side_effect=RuntimeError("UPDATE sensitive SQL failure"),
            ),
            self.assertLogs("app.routes.roster_routes", level="ERROR"),
        ):
            status_500, detail_500 = _asgi_patch_json(
                f"/api/roster/entries/{entry_id}",
                {"shift_start": "09:00"},
            )
            self.assertEqual(status_500, 500)
            self.assertNotIn("sensitive SQL", detail_500["detail"])

    def test_10_for_update_locking_and_missing_row_on_update_returning(self) -> None:
        # Verify FOR UPDATE OF re is used and disappearing row before UPDATE raises RosterEntryNotFoundError (404)
        entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(17, 0),
        )
        self.db.commit()

        # 1. Confirm FOR UPDATE OF re is emitted on lookup inside update_roster_entry
        captured_sql: list[str] = []
        real_execute = self.db.execute

        def spy_execute(statement, params=None, *args, **kwargs):
            captured_sql.append(str(statement))
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=spy_execute):
            res = update_roster_entry(self.db, entry_id, shift_start="09:30")
        self.assertEqual(res["shift_start"], "09:30:00")
        self.assertTrue(
            any("FOR UPDATE OF re" in sql for sql in captured_sql),
            f"Expected FOR UPDATE OF re in update SQLs: {captured_sql}",
        )
        self.db.commit()

        # 2. Simulate UPDATE ... RETURNING finding 0 rows inside a caller-owned transaction:
        #    Must raise RosterEntryNotFoundError (not NoResultFound), insert no audit record,
        #    and preserve the caller's uncommitted transaction.
        caller_emp = self._create_employee("EUPD_VANISH", "Keep Caller Row", available_days=[1])
        outer_tx = self.db.get_transaction()
        audits_before = self.db.execute(
            text("SELECT COUNT(*) FROM roster_entry_audit WHERE entry_id = :eid AND change_action = 'UPDATE'"),
            {"eid": entry_id},
        ).scalar_one()

        class _EmptyMappingsResult:
            def mappings(self):
                return self

            def first(self):
                return None

        def simulate_disappeared_update(statement, params=None, *args, **kwargs):
            if "UPDATE roster_entries" in str(statement):
                return _EmptyMappingsResult()
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=simulate_disappeared_update):
            with self.assertRaises(RosterEntryNotFoundError):
                update_roster_entry(self.db, entry_id, shift_start="10:00")

        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_emp},
            ).scalar_one(),
            "Keep Caller Row",
        )
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entry_audit WHERE entry_id = :eid AND change_action = 'UPDATE'"),
                {"eid": entry_id},
            ).scalar_one(),
            audits_before,
        )

        # Verify HTTP route maps missing-row RosterEntryNotFoundError to 404 (not 500)
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db
        with patch.object(self.db, "execute", side_effect=simulate_disappeared_update):
            status_404, _ = _asgi_patch_json(
                f"/api/roster/entries/{entry_id}",
                {"shift_start": "10:00"},
            )
        self.assertEqual(status_404, 404)


class RosterEntryUpdateConcurrencyTests(unittest.TestCase):
    """Genuine two-connection PostgreSQL concurrency tests for PATCH row locking."""

    def _setup_committed_fixture(self) -> dict[str, int]:
        setup_db = SessionLocal()
        try:
            brand_id = setup_db.execute(
                text(
                    "INSERT INTO brands (brand_code, brand_name, status) "
                    "VALUES ('BR_CONC_UPD', 'Concurrent Update Brand', 'Active') RETURNING brand_id"
                )
            ).scalar_one()
            proc_id = setup_db.execute(
                text(
                    "INSERT INTO processes (brand_id, process_code, process_name, status) "
                    "VALUES (:bid, 'PCONC_UPD', 'Concurrent Update Proc', 'Active') RETURNING process_id"
                ),
                {"bid": brand_id},
            ).scalar_one()
            rule_id = setup_db.execute(
                text(
                    "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                    "VALUES (:pid, 'Weekly', DATE '2027-01-01') RETURNING rule_id"
                ),
                {"pid": proc_id},
            ).scalar_one()
            for dow in range(7):
                setup_db.execute(
                    text(
                        "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                        "VALUES (:rid, :dow, TRUE, 1)"
                    ),
                    {"rid": rule_id, "dow": dow},
                )
            emp_id = setup_db.execute(
                text(
                    "INSERT INTO employees (employee_code, full_name, email, status) "
                    "VALUES ('ECONC_UPD', 'Concurrent Update Emp', 'econc_upd@example.com', 'Active') RETURNING employee_id"
                )
            ).scalar_one()
            for dow in range(7):
                setup_db.execute(
                    text(
                        "INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from) "
                        "VALUES (:eid, :dow, 'Available', DATE '2027-01-01')"
                    ),
                    {"eid": emp_id, "dow": dow},
                )
            assign_id = setup_db.execute(
                text(
                    "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                    "VALUES (:eid, :bid, :pid, DATE '2027-01-01', NULL, 'Active') RETURNING assignment_id"
                ),
                {"eid": emp_id, "bid": brand_id, "pid": proc_id},
            ).scalar_one()
            next_version = setup_db.execute(
                text("SELECT COALESCE(MAX(version), 0) + 1 FROM rosters WHERE month = 10 AND year = 2029")
            ).scalar_one()
            roster_id = setup_db.execute(
                text(
                    "INSERT INTO rosters (month, year, version, status, created_by) "
                    "VALUES (10, 2029, :v, 'Draft', 'concurrency_test') RETURNING roster_id"
                ),
                {"v": int(next_version)},
            ).scalar_one()
            entry_id = setup_db.execute(
                text(
                    "INSERT INTO roster_entries "
                    "(roster_id, employee_id, assignment_id, roster_date, schedule_status, shift_start, shift_end, is_manual_change) "
                    "VALUES (:rid, :eid, :aid, DATE '2029-10-08', 'Working', TIME '09:00', TIME '17:00', FALSE) "
                    "RETURNING entry_id"
                ),
                {"rid": roster_id, "eid": emp_id, "aid": assign_id},
            ).scalar_one()
            setup_db.commit()
            return {
                "brand_id": int(brand_id),
                "proc_id": int(proc_id),
                "rule_id": int(rule_id),
                "emp_id": int(emp_id),
                "assign_id": int(assign_id),
                "roster_id": int(roster_id),
                "entry_id": int(entry_id),
            }
        finally:
            setup_db.close()

    def _cleanup_committed_fixture(self, ids: dict[str, int] | None) -> None:
        if not ids:
            return
        cleanup_db = SessionLocal()
        try:
            cleanup_db.execute(
                text("DELETE FROM roster_entry_audit WHERE roster_id = :rid"),
                {"rid": ids["roster_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM roster_entries WHERE roster_id = :rid"),
                {"rid": ids["roster_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM rosters WHERE roster_id = :rid"),
                {"rid": ids["roster_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM employee_assignments WHERE assignment_id = :aid"),
                {"aid": ids["assign_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM employee_availability WHERE employee_id = :eid"),
                {"eid": ids["emp_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM employees WHERE employee_id = :eid"),
                {"eid": ids["emp_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM process_day_rules WHERE rule_id = :rid"),
                {"rid": ids["rule_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM process_rules WHERE rule_id = :rid"),
                {"rid": ids["rule_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM processes WHERE process_id = :pid"),
                {"pid": ids["proc_id"]},
            )
            cleanup_db.execute(
                text("DELETE FROM brands WHERE brand_id = :bid"),
                {"bid": ids["brand_id"]},
            )
            cleanup_db.commit()
        finally:
            cleanup_db.close()

    def test_11_concurrent_patch_waits_for_row_lock_and_preserves_audit_sequence(self) -> None:
        # Test A: Simultaneous PATCH across two independent PostgreSQL connections
        ids = self._setup_committed_fixture()
        try:
            entry_id = ids["entry_id"]
            roster_id = ids["roster_id"]

            db_a = SessionLocal()
            db_a.begin()
            thread_b_started = threading.Event()
            b_result: dict[str, object] = {}

            try:
                # Connection A updates shift_start and holds the uncommitted PostgreSQL row lock
                res_a = update_roster_entry(
                    db_a,
                    entry_id,
                    shift_start="10:00",
                    changed_by="conn_a",
                )
                self.assertEqual(res_a["shift_start"], "10:00:00")

                def run_b() -> None:
                    db_b = SessionLocal()
                    try:
                        thread_b_started.set()
                        t0 = time_mod.monotonic()
                        b_result["res"] = update_roster_entry(
                            db_b,
                            entry_id,
                            shift_end="16:00",
                            changed_by="conn_b",
                        )
                        b_result["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        b_result["exc"] = exc
                    finally:
                        db_b.close()

                t_b = threading.Thread(target=run_b, daemon=True)
                t_b.start()
                self.assertTrue(thread_b_started.wait(timeout=5))

                # Give PostgreSQL time to enqueue Connection B on A's row lock, confirming B genuinely waits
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

            verify_db = SessionLocal()
            try:
                final_row = (
                    verify_db.execute(
                        text(
                            "SELECT shift_start, shift_end, is_manual_change "
                            "FROM roster_entries WHERE entry_id = :eid"
                        ),
                        {"eid": entry_id},
                    )
                    .mappings()
                    .one()
                )
                # Both A's shift_start and B's shift_end are preserved (no lost update!)
                self.assertEqual(final_row["shift_start"], time(10, 0))
                self.assertEqual(final_row["shift_end"], time(16, 0))
                self.assertTrue(final_row["is_manual_change"])

                audits = (
                    verify_db.execute(
                        text(
                            "SELECT change_action, changed_by, old_values, new_values "
                            "FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id ASC"
                        ),
                        {"rid": roster_id},
                    )
                    .mappings()
                    .all()
                )
                self.assertEqual(len(audits), 2)
                self.assertEqual(audits[0]["changed_by"], "conn_a")
                self.assertEqual(audits[0]["old_values"]["shift_start"], "09:00:00")
                self.assertEqual(audits[0]["old_values"]["shift_end"], "17:00:00")
                self.assertEqual(audits[0]["new_values"]["shift_start"], "10:00:00")
                self.assertEqual(audits[0]["new_values"]["shift_end"], "17:00:00")

                # Connection B must have read A's committed snapshot as its old_values
                self.assertEqual(audits[1]["changed_by"], "conn_b")
                self.assertEqual(audits[1]["old_values"]["shift_start"], "10:00:00")
                self.assertEqual(audits[1]["old_values"]["shift_end"], "17:00:00")
                self.assertEqual(audits[1]["new_values"]["shift_start"], "10:00:00")
                self.assertEqual(audits[1]["new_values"]["shift_end"], "16:00:00")
            finally:
                verify_db.close()
        finally:
            self._cleanup_committed_fixture(ids)

    def test_12_concurrent_patch_versus_delete_on_two_connections(self) -> None:
        # Test B: Concurrent PATCH <-> DELETE in both lock orderings on independent connections
        # Direction 1: Connection A holds PATCH lock, Connection B waits to DELETE -> deletes latest state cleanly
        ids1 = self._setup_committed_fixture()
        try:
            entry_id = ids1["entry_id"]
            roster_id = ids1["roster_id"]

            db_a = SessionLocal()
            db_a.begin()
            b_started = threading.Event()
            b_result: dict[str, object] = {}

            try:
                _ = update_roster_entry(db_a, entry_id, shift_start="10:30", changed_by="patch_first")

                def run_delete() -> None:
                    db_b = SessionLocal()
                    try:
                        b_started.set()
                        t0 = time_mod.monotonic()
                        b_result["res"] = delete_roster_entry(db_b, entry_id, changed_by="delete_second")
                        b_result["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        b_result["exc"] = exc
                    finally:
                        db_b.close()

                t_del = threading.Thread(target=run_delete, daemon=True)
                t_del.start()
                self.assertTrue(b_started.wait(timeout=5))

                threading.Event().wait(0.35)
                self.assertTrue(t_del.is_alive())

                db_a.commit()
            finally:
                if db_a.in_transaction():
                    db_a.rollback()
                db_a.close()

            t_del.join(timeout=5)
            self.assertFalse(t_del.is_alive())
            self.assertNotIn("exc", b_result)
            self.assertGreaterEqual(float(b_result["elapsed"]), 0.25)

            verify_db = SessionLocal()
            try:
                self.assertEqual(
                    verify_db.execute(
                        text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                        {"eid": entry_id},
                    ).scalar_one(),
                    0,
                )
                audits = (
                    verify_db.execute(
                        text(
                            "SELECT entry_id, change_action, changed_by, old_values, new_values "
                            "FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id ASC"
                        ),
                        {"rid": roster_id},
                    )
                    .mappings()
                    .all()
                )
                self.assertEqual([a["change_action"] for a in audits], ["UPDATE", "DELETE"])
                self.assertIsNone(audits[0]["entry_id"])
                self.assertIsNone(audits[1]["entry_id"])
                self.assertEqual(audits[1]["old_values"]["shift_start"], "10:30:00")
                self.assertIsNone(audits[1]["new_values"])
            finally:
                verify_db.close()
        finally:
            self._cleanup_committed_fixture(ids1)

        # Direction 2: Connection A holds DELETE lock, Connection B waits to PATCH -> raises RosterEntryNotFoundError (404), no 500
        ids2 = self._setup_committed_fixture()
        try:
            entry_id = ids2["entry_id"]
            roster_id = ids2["roster_id"]

            db_a = SessionLocal()
            db_a.begin()
            b_started = threading.Event()
            b_result2: dict[str, object] = {}

            try:
                _ = delete_roster_entry(db_a, entry_id, changed_by="delete_first")

                def run_patch() -> None:
                    db_b = SessionLocal()
                    try:
                        b_started.set()
                        t0 = time_mod.monotonic()
                        b_result2["res"] = update_roster_entry(
                            db_b, entry_id, shift_start="11:00", changed_by="patch_second"
                        )
                        b_result2["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        b_result2["exc"] = exc
                        b_result2["elapsed"] = time_mod.monotonic() - t0
                    finally:
                        db_b.close()

                t_patch = threading.Thread(target=run_patch, daemon=True)
                t_patch.start()
                self.assertTrue(b_started.wait(timeout=5))

                threading.Event().wait(0.35)
                self.assertTrue(t_patch.is_alive())

                db_a.commit()
            finally:
                if db_a.in_transaction():
                    db_a.rollback()
                db_a.close()

            t_patch.join(timeout=5)
            self.assertFalse(t_patch.is_alive())
            self.assertIn("exc", b_result2)
            self.assertIsInstance(b_result2["exc"], RosterEntryNotFoundError)
            self.assertGreaterEqual(float(b_result2["elapsed"]), 0.25)

            verify_db = SessionLocal()
            try:
                audits = (
                    verify_db.execute(
                        text(
                            "SELECT change_action, changed_by "
                            "FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id ASC"
                        ),
                        {"rid": roster_id},
                    )
                    .mappings()
                    .all()
                )
                self.assertEqual(len(audits), 1)
                self.assertEqual(audits[0]["change_action"], "DELETE")
                self.assertEqual(audits[0]["changed_by"], "delete_first")
            finally:
                verify_db.close()
        finally:
            self._cleanup_committed_fixture(ids2)


if __name__ == "__main__":
    unittest.main()
