import asyncio
import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.roster_service import (  # noqa: E402
    DraftRosterRequiredError,
    RosterNotFoundError,
    validate_daily_roster,
    validate_monthly_roster,
)


def _asgi_post(path: str, query_string: str = "") -> tuple[int, dict]:
    """Invoke a FastAPI POST endpoint in-process without requiring httpx."""
    async def _call() -> tuple[int, dict]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_string.encode("ascii"),
            "headers": [],
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }
        messages: list[dict] = []
        sent = False

        async def receive() -> dict:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": b"", "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            messages.append(message)

        await app(scope, receive, send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
        return status, json.loads(body.decode("utf-8"))

    return asyncio.run(_call())


class MonthlyValidationModuleTests(unittest.TestCase):
    """Comprehensive PostgreSQL-backed tests for Module 5 (Monthly Validation)."""

    def setUp(self) -> None:
        self.conn = engine.connect()
        self.trans = self.conn.begin()
        # Use savepoint join mode so commits/rollbacks inside tests stay isolated
        # within self.trans, which tearDown() rolls back completely.
        Session = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.conn,
            join_transaction_mode="create_savepoint",
        )
        self.db = Session()

        # Isolate processes so seeded processes do not affect monthly staffing counts
        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_MVAL5', 'Monthly Validation Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def _create_roster(
        self,
        *,
        month: int = 3,
        year: int = 2028,
        status: str = "Draft",
    ) -> int:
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

    def _add_entry(
        self,
        *,
        roster_id: int,
        employee_id: int,
        assignment_id: int,
        roster_date: date,
        schedule_status: str = "Working",
    ) -> int:
        return self.db.execute(
            text(
                "INSERT INTO roster_entries (roster_id, employee_id, assignment_id, roster_date, schedule_status) "
                "VALUES (:rid, :eid, :aid, :rdate, :status) RETURNING entry_id"
            ),
            {
                "rid": roster_id,
                "eid": employee_id,
                "aid": assignment_id,
                "rdate": roster_date,
                "status": schedule_status,
            },
        ).scalar_one()

    # =========================================================================
    # Tests 1-6: Passing Month, Errors/Warnings, Empty Draft, Feb & Closed Month
    # =========================================================================

    def test_01_successful_monthly_validation_with_all_entries_valid(self) -> None:
        # March 2028 (31 days): Mondays are Mar 6, 13, 20, 27
        roster_id = self._create_roster(month=3, year=2028)
        proc = self._create_process("PMV1", "Monthly Support", weekday_staff={1: (True, 2)})

        e1 = self._create_employee("EMV1", "Worker One", available_days=[1])
        e2 = self._create_employee("EMV2", "Worker Two", available_days=[1])
        e3 = self._create_employee("EMV3", "Leave Worker", available_days=[1])
        a1 = self._assign(e1, proc)
        a2 = self._assign(e2, proc)
        a3 = self._assign(e3, proc)

        # Schedule e3 on Approved Leave on Mar 6 (valid Non-Working entry)
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Casual', 'Approved')"
            ),
            {"eid": e3},
        )
        self._add_entry(
            roster_id=roster_id,
            employee_id=e3,
            assignment_id=a3,
            roster_date=date(2028, 3, 6),
            schedule_status="Leave",
        )

        for mon in (date(2028, 3, 6), date(2028, 3, 13), date(2028, 3, 20), date(2028, 3, 27)):
            self._add_entry(roster_id=roster_id, employee_id=e1, assignment_id=a1, roster_date=mon)
            self._add_entry(roster_id=roster_id, employee_id=e2, assignment_id=a2, roster_date=mon)

        with patch(
            "app.services.roster_service.validate_daily_roster",
            side_effect=AssertionError("validate_monthly_roster must not call validate_daily_roster"),
        ):
            res = validate_monthly_roster(self.db, roster_id, validated_by="monthly_admin")

        self.assertEqual(res["roster_id"], roster_id)
        self.assertEqual(res["validation_scope"], "MONTHLY")
        self.assertIsNone(res["validation_date"])
        self.assertEqual(res["month"], 3)
        self.assertEqual(res["year"], 2028)
        self.assertEqual(res["validation_status"], "Passed")
        self.assertEqual(res["validated_by"], "monthly_admin")
        self.assertEqual(res["total_days"], 31)
        self.assertEqual(len(res["daily_summary"]), 31)
        self.assertEqual(res["total_entries"], 9)
        self.assertEqual(res["valid_entries"], 9)
        self.assertEqual(res["invalid_entries"], 0)
        self.assertEqual(res["error_count"], 0)
        self.assertEqual(res["warning_count"], 0)
        self.assertEqual(res["total_conflicts"], 0)
        self.assertEqual(res["conflicts"], [])

        # Confirm exactly one MONTHLY validation run persisted with validation_date=NULL
        db_runs = self.db.execute(
            text("SELECT * FROM roster_validation_runs WHERE roster_id = :rid"),
            {"rid": roster_id},
        ).mappings().all()
        self.assertEqual(len(db_runs), 1)
        self.assertEqual(db_runs[0]["validation_scope"], "MONTHLY")
        self.assertIsNone(db_runs[0]["validation_date"])
        self.assertEqual(int(db_runs[0]["validation_id"]), res["validation_id"])

    def test_02_monthly_validation_with_errors_warnings_single_validation_id_and_dates(self) -> None:
        # April 2028 (30 days): Mondays are Apr 3, 10, 17, 24
        roster_id = self._create_roster(month=4, year=2028)
        proc = self._create_process("PMEW", "April Queue", weekday_staff={1: (True, 2)})

        e_ok = self._create_employee("EMOK", "Valid Apr", available_days=[1])
        e_leave = self._create_employee("EMLV", "Leave Apr", available_days=[1])
        a_ok = self._assign(e_ok, proc)
        a_leave = self._assign(e_leave, proc)

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-04-03', DATE '2028-04-03', 'Sick', 'Approved')"
            ),
            {"eid": e_leave},
        )

        # Apr 3: e_ok (valid), e_leave (Working on Approved Leave -> Error + Shortage Warning)
        self._add_entry(roster_id=roster_id, employee_id=e_ok, assignment_id=a_ok, roster_date=date(2028, 4, 3))
        bad_entry = self._add_entry(roster_id=roster_id, employee_id=e_leave, assignment_id=a_leave, roster_date=date(2028, 4, 3))

        # Apr 10: only e_ok (1 of 2 -> 1 Warning)
        self._add_entry(roster_id=roster_id, employee_id=e_ok, assignment_id=a_ok, roster_date=date(2028, 4, 10))

        # Apr 17 & Apr 24: both e_ok and e_leave valid (Passed)
        for mon in (date(2028, 4, 17), date(2028, 4, 24)):
            self._add_entry(roster_id=roster_id, employee_id=e_ok, assignment_id=a_ok, roster_date=mon)
            self._add_entry(roster_id=roster_id, employee_id=e_leave, assignment_id=a_leave, roster_date=mon)

        res = validate_monthly_roster(self.db, roster_id)
        self.assertEqual(res["total_days"], 30)
        self.assertEqual(res["total_entries"], 7)
        self.assertEqual(res["valid_entries"], 6)
        self.assertEqual(res["invalid_entries"], 1)
        self.assertEqual(res["error_count"], 1)
        self.assertEqual(res["warning_count"], 2)
        self.assertEqual(res["total_conflicts"], 3)
        self.assertEqual(res["validation_status"], "Failed")

        vid = res["validation_id"]
        self.assertEqual(len(res["conflicts"]), 3)
        self.assertTrue(all(c["validation_id"] == vid for c in res["conflicts"]))
        self.assertTrue(all(c["conflict_id"] > 0 for c in res["conflicts"]))

        error_conflict = next(c for c in res["conflicts"] if c["severity"] == "Error")
        self.assertEqual(error_conflict["conflict_date"], "2028-04-03")
        self.assertEqual(error_conflict["conflict_type"], "APPROVED_LEAVE_VIOLATION")
        self.assertEqual(error_conflict["roster_entry_id"], bad_entry)

        warning_dates = sorted(
            c["conflict_date"] for c in res["conflicts"] if c["severity"] == "Warning"
        )
        self.assertEqual(warning_dates, ["2028-04-03", "2028-04-10"])
        self.assertTrue(all(c["roster_entry_id"] is None for c in res["conflicts"] if c["severity"] == "Warning"))

        # Verify persisted DB conflicts all share the single monthly validation_id
        db_conflicts = self.db.execute(
            text("SELECT validation_id, conflict_date, severity FROM roster_conflicts WHERE validation_id = :vid"),
            {"vid": vid},
        ).mappings().all()
        self.assertEqual(len(db_conflicts), 3)
        self.assertEqual({int(r["validation_id"]) for r in db_conflicts}, {vid})

    def test_03_empty_draft_roster_produces_staffing_warnings(self) -> None:
        # March 2028 has 4 Mondays (Mar 6, 13, 20, 27), 0 entries -> 4 Warnings
        roster_id = self._create_roster(month=3, year=2028)
        self._create_process("PEMP", "Unstaffed Monthly", weekday_staff={1: (True, 2)})

        res = validate_monthly_roster(self.db, roster_id)
        self.assertEqual(res["total_days"], 31)
        self.assertEqual(res["total_entries"], 0)
        self.assertEqual(res["valid_entries"], 0)
        self.assertEqual(res["invalid_entries"], 0)
        self.assertEqual(res["error_count"], 0)
        self.assertEqual(res["warning_count"], 4)
        self.assertEqual(res["total_conflicts"], 4)
        self.assertEqual(res["validation_status"], "Passed with Warnings")
        self.assertEqual(
            [c["conflict_date"] for c in res["conflicts"]],
            ["2028-03-06", "2028-03-13", "2028-03-20", "2028-03-27"],
        )

    def test_04_february_non_leap_28_days(self) -> None:
        # Feb 2027 has 28 days (4 Mondays: Feb 1, 8, 15, 22)
        roster_id = self._create_roster(month=2, year=2027)
        proc = self._create_process("PF27", "Feb 2027 Proc", weekday_staff={1: (True, 1)})
        emp = self._create_employee("EF27", "Feb27 Worker", available_days=[1])
        assign_id = self._assign(emp, proc)
        for day in (1, 8, 15, 22):
            self._add_entry(roster_id=roster_id, employee_id=emp, assignment_id=assign_id, roster_date=date(2027, 2, day))

        res = validate_monthly_roster(self.db, roster_id)
        self.assertEqual(res["total_days"], 28)
        self.assertEqual(len(res["daily_summary"]), 28)
        self.assertEqual(res["daily_summary"][0]["validation_date"], "2027-02-01")
        self.assertEqual(res["daily_summary"][-1]["validation_date"], "2027-02-28")
        self.assertEqual(res["validation_status"], "Passed")
        self.assertEqual(res["total_entries"], 4)

    def test_05_february_leap_year_29_days(self) -> None:
        # Feb 2028 is leap year -> 29 days (5 Tuesdays: Feb 1, 8, 15, 22, 29)
        roster_id = self._create_roster(month=2, year=2028)
        proc = self._create_process("PF28", "Feb 2028 Proc", weekday_staff={2: (True, 1)})
        emp = self._create_employee("EF28", "Feb28 Worker", available_days=[2])
        assign_id = self._assign(emp, proc)
        for day in (1, 8, 15, 22, 29):
            self._add_entry(roster_id=roster_id, employee_id=emp, assignment_id=assign_id, roster_date=date(2028, 2, day))

        res = validate_monthly_roster(self.db, roster_id)
        self.assertEqual(res["total_days"], 29)
        self.assertEqual(len(res["daily_summary"]), 29)
        self.assertEqual(res["daily_summary"][-1]["validation_date"], "2028-02-29")
        self.assertEqual(res["validation_status"], "Passed")
        self.assertEqual(res["total_entries"], 5)

    def test_06_month_with_no_operational_processes(self) -> None:
        roster_id = self._create_roster(month=5, year=2028)
        self._create_process("PMIN", "Inactive Proc", weekday_staff={1: (True, 2)}, status="Inactive")
        self._create_process("PMCL", "All Closed Proc", weekday_staff={d: (False, 0) for d in range(7)})

        res = validate_monthly_roster(self.db, roster_id)
        self.assertEqual(res["total_days"], 31)
        self.assertEqual(res["total_entries"], 0)
        self.assertEqual(res["error_count"], 0)
        self.assertEqual(res["warning_count"], 0)
        self.assertEqual(res["total_conflicts"], 0)
        self.assertEqual(res["validation_status"], "Passed")

    # =========================================================================
    # Tests 7-13: History Preservation, Rejections, Read-Only & Rollback
    # =========================================================================

    def test_07_previous_runs_preserved_and_revalidation_creates_new_run(self) -> None:
        roster_id = self._create_roster(month=3, year=2028)
        proc = self._create_process("PREV", "History Proc", weekday_staff={1: (True, 1)})
        emp = self._create_employee("EREV", "History Emp", available_days=[1])
        assign_id = self._assign(emp, proc)
        for day in (6, 13, 20, 27):
            self._add_entry(roster_id=roster_id, employee_id=emp, assignment_id=assign_id, roster_date=date(2028, 3, day))

        daily_run = validate_daily_roster(self.db, roster_id, "2028-03-06", validated_by="daily_user")
        monthly_run_1 = validate_monthly_roster(self.db, roster_id, validated_by="first_monthly")
        monthly_run_2 = validate_monthly_roster(self.db, roster_id, validated_by="second_monthly")

        self.assertLess(daily_run["validation_id"], monthly_run_1["validation_id"])
        self.assertLess(monthly_run_1["validation_id"], monthly_run_2["validation_id"])

        runs = self.db.execute(
            text(
                "SELECT validation_id, validation_scope, validation_date, validated_by "
                "FROM roster_validation_runs WHERE roster_id = :rid ORDER BY validation_id"
            ),
            {"rid": roster_id},
        ).mappings().all()
        self.assertEqual(len(runs), 3)
        self.assertEqual([r["validation_scope"] for r in runs], ["DAILY", "MONTHLY", "MONTHLY"])
        self.assertIsNotNone(runs[0]["validation_date"])
        self.assertIsNone(runs[1]["validation_date"])
        self.assertIsNone(runs[2]["validation_date"])

    def test_08_non_draft_rosters_unknown_roster_and_invalid_inputs_rejected(self) -> None:
        pub_id = self._create_roster(month=3, year=2028, status="Published")
        fin_id = self._create_roster(month=3, year=2028, status="Finalised")
        arch_id = self._create_roster(month=3, year=2028, status="Archived")

        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()

        for blocked in (pub_id, fin_id):
            with self.assertRaises(DraftRosterRequiredError):
                validate_monthly_roster(self.db, blocked)

        with self.assertRaises(ValueError):
            validate_monthly_roster(self.db, arch_id)

        with self.assertRaises(RosterNotFoundError):
            validate_monthly_roster(self.db, 9999999)

        with self.assertRaises(ValueError):
            validate_monthly_roster(None, pub_id)  # type: ignore[arg-type]
        for bad_rid in (0, -5, True, False, "1"):
            with self.assertRaises(ValueError):
                validate_monthly_roster(self.db, bad_rid)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            validate_monthly_roster(self.db, pub_id, validated_by=123)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            validate_monthly_roster(self.db, pub_id, validated_by="x" * 101)

        runs_after = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        self.assertEqual(runs_before, runs_after)

    def test_09_read_only_for_roster_entries_and_roster_status(self) -> None:
        roster_id = self._create_roster(month=3, year=2028)
        proc = self._create_process("PRDO", "ReadOnly Val Proc", weekday_staff={1: (True, 1)})
        emp = self._create_employee("ERDO", "ReadOnly Val Emp", available_days=[1])
        assign_id = self._assign(emp, proc)
        self._add_entry(roster_id=roster_id, employee_id=emp, assignment_id=assign_id, roster_date=date(2028, 3, 6))

        def snap() -> tuple[list[dict], list[dict]]:
            entries = [
                dict(r)
                for r in self.db.execute(text("SELECT * FROM roster_entries ORDER BY entry_id")).mappings().all()
            ]
            rosters = [
                dict(r)
                for r in self.db.execute(text("SELECT * FROM rosters ORDER BY roster_id")).mappings().all()
            ]
            return entries, rosters

        before_entries, before_rosters = snap()
        res = validate_monthly_roster(self.db, roster_id)
        self.assertEqual(res["validation_status"], "Passed with Warnings")
        after_entries, after_rosters = snap()
        self.assertEqual(before_entries, after_entries)
        self.assertEqual(before_rosters, after_rosters)

    def test_10_atomic_rollback_on_conflict_insertion_failure(self) -> None:
        # 2 Mondays with shortages -> 2 conflicts inserted; fail on 2nd conflict insert
        roster_id = self._create_roster(month=2, year=2027)
        self._create_process("PRBK", "Rollback Monthly", weekday_staff={1: (True, 1)})

        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        conflicts_before = self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one()

        real_execute = self.db.execute
        conflict_inserts = 0

        def fail_second_conflict(statement, params=None, *args, **kwargs):
            nonlocal conflict_inserts
            if "INSERT INTO roster_conflicts" in str(statement):
                conflict_inserts += 1
                if conflict_inserts == 2:
                    raise RuntimeError("Simulated 2nd monthly conflict DB error")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_second_conflict):
            with self.assertRaises(RuntimeError):
                validate_monthly_roster(self.db, roster_id)

        self.assertEqual(
            self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one(),
            runs_before,
        )
        self.assertEqual(
            self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one(),
            conflicts_before,
        )

    # =========================================================================
    # Tests 14-16: Transaction Ownership Policy (Caller-Owned vs Function-Owned)
    # =========================================================================

    def test_11_caller_owned_transaction_preserved_on_success_and_rollback(self) -> None:
        # Setup fixtures and end the setup savepoint so we control exact transaction boundaries
        roster_id = self._create_roster(month=2, year=2027)
        self._create_process("PTX1", "Tx Ownership Proc", weekday_staff={1: (True, 1)})
        self.db.commit()  # Releases setup savepoint cleanly within self.trans -> in_transaction() is False

        # --- Case A: Existing caller transaction must NOT be committed prematurely ---
        caller_emp = self._create_employee("ETX_CALLER", "Caller Uncommitted Emp", available_days=[1])
        self.assertTrue(self.db.in_transaction())
        outer_tx = self.db.get_transaction()

        res = validate_monthly_roster(self.db, roster_id, validated_by="caller_tx")

        # Validate caller still owns the exact same outer SessionTransaction
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)

        # Validation run + conflicts are visible inside caller's transaction
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_validation_runs WHERE validation_id = :vid"),
                {"vid": res["validation_id"]},
            ).scalar_one(),
            1,
        )

        # Caller chooses to roll back their outer transaction -> BOTH caller work AND validation run undo together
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
                text("SELECT COUNT(*) FROM roster_validation_runs WHERE validation_id = :vid"),
                {"vid": res["validation_id"]},
            ).scalar_one(),
            0,
        )
        self.db.commit()  # Reset before Case B

        # --- Case B: Function owns transaction when caller starts with no active transaction ---
        self.assertFalse(self.db.in_transaction())
        res_owned = validate_monthly_roster(self.db, roster_id, validated_by="func_tx")
        self.assertFalse(self.db.in_transaction())
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_validation_runs WHERE validation_id = :vid"),
                {"vid": res_owned["validation_id"]},
            ).scalar_one(),
            1,
        )

    def test_12_failed_persistence_inside_caller_transaction_preserves_caller_work(self) -> None:
        roster_id = self._create_roster(month=2, year=2027)
        self._create_process("PTX2", "Caller Work Safe Proc", weekday_staff={1: (True, 1)})
        self.db.commit()

        # Caller performs uncommitted work before calling validate_monthly_roster
        caller_emp = self._create_employee("ETX_KEEP", "Preserve Caller Work", available_days=[1])
        outer_tx = self.db.get_transaction()
        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        conflicts_before = self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one()

        real_execute = self.db.execute

        def fail_on_conflict(statement, params=None, *args, **kwargs):
            if "INSERT INTO roster_conflicts" in str(statement):
                raise RuntimeError("Simulated persistence crash inside caller tx")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_on_conflict):
            with self.assertRaises(RuntimeError):
                validate_monthly_roster(self.db, roster_id)

        # Validation writes rolled back cleanly
        self.assertEqual(
            self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one(),
            runs_before,
        )
        self.assertEqual(
            self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one(),
            conflicts_before,
        )

        # Caller's outer transaction AND earlier uncommitted work remain completely intact
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_emp},
            ).scalar_one(),
            "Preserve Caller Work",
        )

    # =========================================================================
    # API Endpoint Tests: POST /api/roster/validate-monthly
    # =========================================================================

    def test_13_validate_monthly_api_endpoint_responses(self) -> None:
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db

        openapi_paths = app.openapi()["paths"]
        self.assertIn("/api/roster/validate-monthly", openapi_paths)
        self.assertIn("post", openapi_paths["/api/roster/validate-monthly"])
        self.assertIn("/api/roster/validate-daily", openapi_paths)

        # 200 OK - Passed with Warnings on Feb 2027 (28 days, 4 Mondays)
        roster_id = self._create_roster(month=2, year=2027)
        proc = self._create_process("PAPI_M", "Monthly API Queue", weekday_staff={1: (True, 1)})
        emp = self._create_employee("EAPI_M", "Monthly API Worker", available_days=[1])
        assign_id = self._assign(emp, proc)
        # Cover 3 of 4 Mondays -> 1 Warning
        for day in (1, 8, 15):
            self._add_entry(roster_id=roster_id, employee_id=emp, assignment_id=assign_id, roster_date=date(2027, 2, day))

        status_200, payload_200 = _asgi_post(
            "/api/roster/validate-monthly",
            f"roster_id={roster_id}&validated_by=api_monthly_tester",
        )
        self.assertEqual(status_200, 200)
        self.assertEqual(payload_200["roster_id"], roster_id)
        self.assertEqual(payload_200["validation_scope"], "MONTHLY")
        self.assertIsNone(payload_200["validation_date"])
        self.assertEqual(payload_200["month"], 2)
        self.assertEqual(payload_200["year"], 2027)
        self.assertEqual(payload_200["total_days"], 28)
        self.assertEqual(len(payload_200["daily_summary"]), 28)
        self.assertEqual(payload_200["daily_summary"][0]["validation_date"], "2027-02-01")
        self.assertEqual(payload_200["daily_summary"][0]["process_staffing"][0]["process_id"], proc)
        self.assertEqual(payload_200["validation_status"], "Passed with Warnings")
        self.assertEqual(payload_200["warning_count"], 1)
        self.assertEqual(payload_200["conflicts"][0]["conflict_date"], "2027-02-22")

        # 404 Not Found - unknown roster_id
        status_404, detail_404 = _asgi_post(
            "/api/roster/validate-monthly",
            "roster_id=9999999",
        )
        self.assertEqual(status_404, 404)
        self.assertIn("not found", detail_404["detail"].lower())

        # 400 Bad Request - non-Draft roster
        pub_id = self._create_roster(month=2, year=2027, status="Published")
        status_400, _ = _asgi_post(
            "/api/roster/validate-monthly",
            f"roster_id={pub_id}",
        )
        self.assertEqual(status_400, 400)

        # 422 Unprocessable Entity - invalid query param
        status_422, _ = _asgi_post(
            "/api/roster/validate-monthly",
            "roster_id=0",
        )
        self.assertEqual(status_422, 422)

        # 500 Internal Server Error hides DB details and logs server-side
        with (
            patch(
                "app.routes.roster_routes.validate_monthly_roster",
                side_effect=RuntimeError("SELECT internal_secret FROM restricted_table failed"),
            ),
            self.assertLogs("app.routes.roster_routes", level="ERROR"),
        ):
            status_500, detail_500 = _asgi_post(
                "/api/roster/validate-monthly",
                f"roster_id={roster_id}",
            )
            self.assertEqual(status_500, 500)
            self.assertNotIn("restricted_table", detail_500["detail"])

    def test_14_monthly_db_failure_in_read_and_validation_phase_preserves_caller_tx(self) -> None:
        roster_id = self._create_roster(month=2, year=2027)
        self._create_process("PREAD", "Read Phase Fail Proc", weekday_staff={1: (True, 1)})
        self.db.commit()

        # Caller opens transaction with uncommitted work before monthly validation fails
        caller_emp = self._create_employee("EM_READ_KEEP", "Keep Through Read Fail", available_days=[1])
        outer_tx = self.db.get_transaction()
        real_execute = self.db.execute

        # 1. Real PostgreSQL SQL error (1 / 0 -> DataError / InFailedSqlTransaction) during daily validation read phase
        def sql_error_during_day_scan(statement, params=None, *args, **kwargs):
            if "FROM roster_entries re" in str(statement):
                return real_execute(text("SELECT 1 / 0"))
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=sql_error_during_day_scan):
            with self.assertRaises(RuntimeError):
                validate_monthly_roster(self.db, roster_id)

        # SAVEPOINT rolled back the aborted PostgreSQL subtransaction cleanly without harming outer_tx
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_emp},
            ).scalar_one(),
            "Keep Through Read Fail",
        )

        # 2. Real PostgreSQL SQL error during initial roster lookup phase
        def sql_error_during_roster_lookup(statement, params=None, *args, **kwargs):
            if "SELECT roster_id, month, year, status" in str(statement):
                return real_execute(text("SELECT 1 / 0"))
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=sql_error_during_roster_lookup):
            with self.assertRaises(RuntimeError):
                validate_monthly_roster(self.db, roster_id)

        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_emp},
            ).scalar_one(),
            "Keep Through Read Fail",
        )

        # Caller's session remains completely healthy and can still run a clean monthly validation
        recovered = validate_monthly_roster(self.db, roster_id)
        self.assertEqual(recovered["validation_status"], "Passed with Warnings")


if __name__ == "__main__":
    unittest.main()
