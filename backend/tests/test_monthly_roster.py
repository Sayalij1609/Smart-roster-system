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
    RosterAlreadyPopulatedError,
    RosterNotFoundError,
    allocate_employees_for_date,
    commit_generated_monthly_roster,
    generate_monthly_roster,
)


def _asgi_request(
    method: str,
    path: str,
    query_string: str = "",
    payload: dict | None = None,
) -> tuple[int, dict]:
    """Invoke the FastAPI ASGI app in-process without requiring httpx."""
    raw_body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    headers = (
        [(b"content-type", b"application/json")]
        if payload is not None
        else []
    )

    async def _call() -> tuple[int, dict]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_string.encode("ascii"),
            "headers": headers,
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


def _asgi_get(path: str, query_string: str = "") -> tuple[int, dict]:
    return _asgi_request("GET", path, query_string=query_string)


def _asgi_post(
    path: str,
    payload: dict | None = None,
    query_string: str = "",
) -> tuple[int, dict]:
    return _asgi_request("POST", path, query_string=query_string, payload=payload)


class MonthlyRosterModuleTests(unittest.TestCase):
    """Comprehensive PostgreSQL-backed tests for Module 4 (Monthly Roster Generation)."""

    def setUp(self) -> None:
        self.conn = engine.connect()
        self.trans = self.conn.begin()
        Session = sessionmaker(autocommit=False, autoflush=False, bind=self.conn)
        self.db = Session()

        # Isolate test cases from existing seeded processes, employees, and rosters
        # inside this rolled-back transaction so real database state is untouched.
        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))
        self.db.execute(text("UPDATE employees SET status = 'Inactive'"))
        self.db.execute(text("UPDATE rosters SET status = 'Archived'"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_MOD4', 'Module 4 Test Brand', 'Active') RETURNING brand_id"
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
        month: int,
        year: int,
        version: int | None = None,
        status: str = "Draft",
    ) -> int:
        if version is None:
            next_version = self.db.execute(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 "
                    "FROM rosters WHERE month = :m AND year = :y"
                ),
                {"m": month, "y": year},
            ).scalar_one()
            version = int(next_version)
        return self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (:m, :y, :v, :s, 'unittest') RETURNING roster_id"
            ),
            {"m": month, "y": year, "v": version, "s": status},
        ).scalar_one()

    def _create_process(
        self,
        code: str,
        name: str,
        *,
        weekday_staff: dict[int, tuple[bool, int]] | None = None,
        effective_from: date = date(2027, 1, 1),
        effective_to: date | None = None,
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
                    "INSERT INTO process_rules (process_id, operating_type, effective_from, effective_to) "
                    "VALUES (:pid, 'Weekly', :efrom, :eto) RETURNING rule_id"
                ),
                {"pid": proc_id, "efrom": effective_from, "eto": effective_to},
            ).scalar_one()
            for dow, (is_op, min_staff) in weekday_staff.items():
                self.db.execute(
                    text(
                        "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                        "VALUES (:rid, :dow, :is_op, :staff)"
                    ),
                    {"rid": rule_id, "dow": dow, "is_op": is_op, "staff": min_staff},
                )
        return proc_id

    def _create_employee(
        self,
        code: str,
        full_name: str,
        *,
        available_days: list[int] | None = None,
        effective_from: date = date(2027, 1, 1),
    ) -> int:
        emp_id = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES (:code, :name, :email, 'Active') RETURNING employee_id"
            ),
            {"code": code, "name": full_name, "email": f"{code.lower()}@example.com"},
        ).scalar_one()

        if available_days is not None:
            for dow in range(7):
                avail = "Available" if dow in available_days else "Weekly Off"
                self.db.execute(
                    text(
                        "INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from) "
                        "VALUES (:eid, :dow, :avail, :efrom)"
                    ),
                    {"eid": emp_id, "dow": dow, "avail": avail, "efrom": effective_from},
                )
        return emp_id

    def _assign(
        self,
        employee_id: int,
        process_id: int,
        *,
        start_date: date = date(2027, 1, 1),
        end_date: date | None = None,
    ) -> int:
        return self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, :start, :end, 'Active') RETURNING assignment_id"
            ),
            {
                "eid": employee_id,
                "bid": self.brand_id,
                "pid": process_id,
                "start": start_date,
                "end": end_date,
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
    # Tests 1-9: Month Lengths, Full Generation, Totals, Shortages, Closed Days
    # =========================================================================

    def test_01_successful_generation_for_complete_month_and_january_31_days(self) -> None:
        # January 2027: 31 days; Sundays are Jan 3, 10, 17, 24, 31 (5 closed Sundays -> 26 Mon-Sat)
        # Saturdays are Jan 2, 9, 16, 23, 30 (5 Saturdays); Mon-Fri = 21 days.
        draft_id = self._create_roster(month=1, year=2027)

        # Proc A: open Mon-Fri (dow 1..5), req=2; Sun (0) & Sat (6) closed -> 21 operational days * 2 = 42
        proc_a = self._create_process(
            "PA",
            "Inbound Support",
            weekday_staff={0: (False, 0), 1: (True, 2), 2: (True, 2), 3: (True, 2), 4: (True, 2), 5: (True, 2), 6: (False, 0)},
        )
        # Proc B: open Mon-Sat (dow 1..6), req=1; Sun (0) closed -> 26 operational days * 1 = 26
        proc_b = self._create_process(
            "PB",
            "Email Escalations",
            weekday_staff={0: (False, 0), 1: (True, 1), 2: (True, 1), 3: (True, 1), 4: (True, 1), 5: (True, 1), 6: (True, 1)},
        )

        # 3 employees available Mon-Sat -> enough for all daily requirements (max 3/day)
        e1 = self._create_employee("M1", "Asha", available_days=[1, 2, 3, 4, 5, 6])
        e2 = self._create_employee("M2", "Bharat", available_days=[1, 2, 3, 4, 5, 6])
        e3 = self._create_employee("M3", "Chitra", available_days=[1, 2, 3, 4, 5, 6])

        self._assign(e1, proc_a)
        self._assign(e2, proc_a)
        self._assign(e3, proc_b)

        res = generate_monthly_roster(self.db, month=1, year=2027)

        self.assertEqual(res["roster_id"], draft_id)
        self.assertEqual(res["month"], 1)
        self.assertEqual(res["year"], 2027)
        self.assertEqual(res["total_days"], 31)
        self.assertEqual(len(res["daily_rosters"]), 31)
        self.assertEqual(res["daily_rosters"][0]["date"], "2027-01-01")
        self.assertEqual(res["daily_rosters"][-1]["date"], "2027-01-31")

        self.assertEqual(res["total_operational_days"], 26)
        self.assertEqual(res["total_processes"], 2)
        self.assertEqual(res["total_process_days"], 21 + 26)  # 47
        self.assertEqual(res["total_required_staff"], 42 + 26)  # 68
        self.assertEqual(res["total_assigned_staff"], 68)
        self.assertEqual(res["total_shortage"], 0)
        self.assertTrue(res["is_fully_staffed"])
        self.assertEqual(res["message"], "Monthly roster preview generated successfully.")

        # Verify closed Sunday (2027-01-03, index 2) and operational Monday (2027-01-04, index 3)
        sun = res["daily_rosters"][2]
        self.assertEqual(sun["date"], "2027-01-03")
        self.assertFalse(sun["is_operational_day"])
        self.assertEqual(sun["total_required_staff"], 0)
        self.assertEqual(sun["total_assigned_staff"], 0)
        self.assertEqual(sun["total_shortage"], 0)
        self.assertEqual(sun["processes"], [])

        mon = res["daily_rosters"][3]
        self.assertEqual(mon["date"], "2027-01-04")
        self.assertTrue(mon["is_operational_day"])
        self.assertEqual(mon["total_required_staff"], 3)
        self.assertEqual(mon["total_assigned_staff"], 3)
        self.assertEqual(mon["total_shortage"], 0)
        self.assertEqual(len(mon["processes"]), 2)
        self.assertEqual(mon["processes"][0]["process_id"], proc_a)
        self.assertEqual(mon["processes"][0]["process_name"], "Inbound Support")
        self.assertEqual(len(mon["processes"][0]["assigned_employees"]), 2)

    def test_02_non_leap_february_28_days(self) -> None:
        draft_id = self._create_roster(month=2, year=2027)
        proc = self._create_process("PF27", "Feb 2027 Proc", weekday_staff={1: (True, 1)})
        emp = self._create_employee("EF27", "Feb Worker", available_days=[1])
        self._assign(emp, proc)

        res = generate_monthly_roster(self.db, month=2, year=2027, roster_id=draft_id)
        self.assertEqual(res["total_days"], 28)
        self.assertEqual(len(res["daily_rosters"]), 28)
        self.assertEqual(res["daily_rosters"][0]["date"], "2027-02-01")
        self.assertEqual(res["daily_rosters"][-1]["date"], "2027-02-28")
        # Feb 2027 has 4 Mondays (Feb 1, 8, 15, 22)
        self.assertEqual(res["total_operational_days"], 4)
        self.assertEqual(res["total_required_staff"], 4)
        self.assertEqual(res["total_assigned_staff"], 4)

    def test_03_leap_year_february_29_days(self) -> None:
        # 2028 is a leap year -> Feb has 29 days (includes 2028-02-29)
        draft_id = self._create_roster(month=2, year=2028)
        proc = self._create_process(
            "PF28",
            "Leap Feb Proc",
            weekday_staff={2: (True, 1)},  # Tuesdays (2028-02-29 is Tuesday!)
            effective_from=date(2028, 1, 1),
        )
        emp = self._create_employee(
            "EF28",
            "Leap Worker",
            available_days=[2],
            effective_from=date(2028, 1, 1),
        )
        self._assign(emp, proc, start_date=date(2028, 1, 1))

        res = generate_monthly_roster(self.db, month=2, year=2028, roster_id=draft_id)
        self.assertEqual(res["total_days"], 29)
        self.assertEqual(len(res["daily_rosters"]), 29)
        self.assertEqual(res["daily_rosters"][-1]["date"], "2028-02-29")
        self.assertTrue(res["daily_rosters"][-1]["is_operational_day"])
        # Feb 2028 has 5 Tuesdays (1, 8, 15, 22, 29)
        self.assertEqual(res["total_operational_days"], 5)
        self.assertEqual(res["total_assigned_staff"], 5)

    def test_04_daily_allocations_collected_with_shortages_and_midmonth_distinct_processes(self) -> None:
        # Also covers:
        # - daily allocation results collected faithfully from Module 3
        # - shortages calculated dynamically without double counting
        # - total_processes counts distinct processes operational at least once in month
        draft_id = self._create_roster(month=1, year=2027)

        # Proc 1 open only Mondays (4, 11, 18, 25) req=2 -> 4 process-days, 8 required
        proc_1 = self._create_process("P1", "Monday Ops", weekday_staff={1: (True, 2)})
        # Proc 2 open only starting Jan 18 on Mondays (18, 25) req=1 -> 2 process-days, 2 required
        proc_2 = self._create_process(
            "P2",
            "Late Jan Ops",
            weekday_staff={1: (True, 1)},
            effective_from=date(2027, 1, 18),
        )

        # Only 2 employees total -> on Jan 18 & 25, total required=3, only 2 available -> shortage 1 each day!
        # Furthermore, put e1 on Approved leave on Jan 11 -> shortage 1 on Jan 11 too!
        e1 = self._create_employee("E1", "Emp One", available_days=[1])
        e2 = self._create_employee("E2", "Emp Two", available_days=[1])
        self._assign(e1, proc_1)
        self._assign(e2, proc_1)
        self._assign(e2, proc_2)

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2027-01-11', DATE '2027-01-11', 'Casual', 'Approved')"
            ),
            {"eid": e1},
        )

        # Published roster in Dec 2026 should NOT block Jan 2027 Draft roster
        dec_pub = self._create_roster(month=12, year=2026, status="Published")
        a1 = self.db.execute(
            text("SELECT assignment_id FROM employee_assignments WHERE employee_id = :eid AND process_id = :pid"),
            {"eid": e1, "pid": proc_1},
        ).scalar_one()
        self._add_entry(roster_id=dec_pub, employee_id=e1, assignment_id=a1, roster_date=date(2026, 12, 28))

        res = generate_monthly_roster(self.db, month=1, year=2027, roster_id=draft_id)

        # Spot-check Jan 11 and Jan 18 against direct Module 3 output
        expected_jan_11 = allocate_employees_for_date(self.db, "2027-01-11", roster_id=draft_id)
        jan_11 = res["daily_rosters"][10]
        self.assertEqual(jan_11["date"], "2027-01-11")
        self.assertEqual(jan_11["processes"], expected_jan_11["allocations"])
        self.assertEqual(jan_11["total_required_staff"], 2)
        self.assertEqual(jan_11["total_assigned_staff"], 1)
        self.assertEqual(jan_11["total_shortage"], 1)

        jan_18 = res["daily_rosters"][17]
        self.assertEqual(jan_18["total_required_staff"], 3)
        self.assertEqual(jan_18["total_assigned_staff"], 2)
        self.assertEqual(jan_18["total_shortage"], 1)

        # Distinct processes operational across month = 2
        # Operational days: 4 Mondays (Jan 4, 11, 18, 25)
        # Process-days: Jan 4 (1), Jan 11 (1), Jan 18 (2), Jan 25 (2) = 6
        # Total required = 2 + 2 + 3 + 3 = 10
        # Total assigned = 2 + 1 + 2 + 2 = 7
        # Total shortage = 0 + 1 + 1 + 1 = 3
        self.assertEqual(res["total_operational_days"], 4)
        self.assertEqual(res["total_processes"], 2)
        self.assertEqual(res["total_process_days"], 6)
        self.assertEqual(res["total_required_staff"], 10)
        self.assertEqual(res["total_assigned_staff"], 7)
        self.assertEqual(res["total_shortage"], 3)
        self.assertFalse(res["is_fully_staffed"])

    def test_05_month_with_no_operational_processes(self) -> None:
        draft_id = self._create_roster(month=4, year=2027)
        # Inactive process and closed-all-week process
        self._create_process("PIN", "Inactive", weekday_staff={1: (True, 2)}, status="Inactive")
        self._create_process("PCL", "All Closed", weekday_staff={d: (False, 0) for d in range(7)})

        res = generate_monthly_roster(self.db, month=4, year=2027)
        self.assertEqual(res["roster_id"], draft_id)
        self.assertEqual(res["total_days"], 30)
        self.assertEqual(res["total_operational_days"], 0)
        self.assertEqual(res["total_processes"], 0)
        self.assertEqual(res["total_process_days"], 0)
        self.assertEqual(res["total_required_staff"], 0)
        self.assertEqual(res["total_assigned_staff"], 0)
        self.assertEqual(res["total_shortage"], 0)
        self.assertTrue(res["is_fully_staffed"])
        self.assertEqual(len(res["daily_rosters"]), 30)
        self.assertTrue(all(not day["is_operational_day"] and day["processes"] == [] for day in res["daily_rosters"]))

    # =========================================================================
    # Tests 10-14: Roster Resolution & Status Rejection
    # =========================================================================

    def test_06_missing_draft_and_status_or_month_year_rejections(self) -> None:
        # No roster exists for May 2027 -> DraftRosterRequiredError (never auto-created)
        before_rosters = self.db.execute(text("SELECT COUNT(*) FROM rosters")).scalar_one()
        with self.assertRaises(DraftRosterRequiredError):
            generate_monthly_roster(self.db, month=5, year=2027)
        after_rosters = self.db.execute(text("SELECT COUNT(*) FROM rosters")).scalar_one()
        self.assertEqual(before_rosters, after_rosters)

        # Published, Finalised, Archived rosters for Jan 2027
        pub_id = self._create_roster(month=1, year=2027, status="Published")
        fin_id = self._create_roster(month=1, year=2027, status="Finalised")
        arch_id = self._create_roster(month=1, year=2027, status="Archived")

        # Implicit resolution when no Draft exists for Jan 2027 -> DraftRosterRequiredError
        with self.assertRaises(DraftRosterRequiredError):
            generate_monthly_roster(self.db, month=1, year=2027)

        # Explicit Published / Finalised -> DraftRosterRequiredError
        with self.assertRaises(DraftRosterRequiredError):
            generate_monthly_roster(self.db, month=1, year=2027, roster_id=pub_id)
        with self.assertRaises(DraftRosterRequiredError):
            generate_monthly_roster(self.db, month=1, year=2027, roster_id=fin_id)

        # Explicit Archived -> ValueError
        with self.assertRaises(ValueError):
            generate_monthly_roster(self.db, month=1, year=2027, roster_id=arch_id)

        # Month/year mismatch on a valid Draft roster -> ValueError
        feb_draft = self._create_roster(month=2, year=2027, status="Draft")
        with self.assertRaises(ValueError):
            generate_monthly_roster(self.db, month=1, year=2027, roster_id=feb_draft)
        with self.assertRaises(ValueError):
            generate_monthly_roster(self.db, month=2, year=2028, roster_id=feb_draft)

    # =========================================================================
    # Tests 15-16: Existing-Entry Protection (Working + Non-Working Statuses)
    # =========================================================================

    def test_07_existing_working_and_non_working_entries_block_generation(self) -> None:
        proc = self._create_process("PBLK", "Block Test Proc", weekday_staff={1: (True, 1)})
        emp = self._create_employee("EBLK", "Block Worker", available_days=[1])
        assign_id = self._assign(emp, proc)

        # An older Draft v1 with entries must NOT block a clean Draft v2 when implicit/explicit v2 is targeted
        draft_v1 = self._create_roster(month=1, year=2027, status="Draft")
        self._add_entry(roster_id=draft_v1, employee_id=emp, assignment_id=assign_id, roster_date=date(2027, 1, 4))
        draft_v2 = self._create_roster(month=1, year=2027, status="Draft")
        clean_res = generate_monthly_roster(self.db, month=1, year=2027, roster_id=draft_v2)
        self.assertEqual(clean_res["roster_id"], draft_v2)

        # Verify every status (Working + all non-Working statuses) blocks generation immediately
        for offset, status in enumerate(
            ("Working", "Weekly Off", "Leave", "Comp-Off", "Public Holiday Off"),
            start=1,
        ):
            target_draft = self._create_roster(month=3, year=2027, version=offset, status="Draft")
            self._add_entry(
                roster_id=target_draft,
                employee_id=emp,
                assignment_id=assign_id,
                roster_date=date(2027, 3, offset),
                schedule_status=status,
            )
            with patch(
                "app.services.roster_service.allocate_employees_for_date",
                side_effect=AssertionError("Daily allocation must not run when entries already exist."),
            ):
                with self.assertRaises(RosterAlreadyPopulatedError):
                    generate_monthly_roster(self.db, month=3, year=2027, roster_id=target_draft)

            # Confirm the blocking entry was neither deleted nor altered
            count_for_target = self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE roster_id = :rid"),
                {"rid": target_draft},
            ).scalar_one()
            self.assertEqual(count_for_target, 1)

    # =========================================================================
    # Tests 17-21: Input Validation, Failure Abort, Read-Only DB Guarantee
    # =========================================================================

    def test_08_invalid_month_year_roster_id_and_db_inputs(self) -> None:
        with self.assertRaises(ValueError):
            generate_monthly_roster(None, month=1, year=2027)  # type: ignore[arg-type]

        for bad_month in (0, -1, 13, True, False, "1", None, 1.5):
            with self.assertRaises(ValueError):
                generate_monthly_roster(self.db, month=bad_month, year=2027)  # type: ignore[arg-type]

        for bad_year in (1999, 2101, 0, -2027, True, False, "2027", None):
            with self.assertRaises(ValueError):
                generate_monthly_roster(self.db, month=1, year=bad_year)  # type: ignore[arg-type]

        for bad_roster_id in (0, -5, True, False, "1"):
            with self.assertRaises(ValueError):
                generate_monthly_roster(self.db, month=1, year=2027, roster_id=bad_roster_id)  # type: ignore[arg-type]

        with self.assertRaises(RosterNotFoundError):
            generate_monthly_roster(self.db, month=1, year=2027, roster_id=9999999)

    def test_09_failure_on_single_date_aborts_entire_monthly_generation(self) -> None:
        draft_id = self._create_roster(month=1, year=2027)
        proc = self._create_process("PFLK", "Flaky Proc", weekday_staff={d: (True, 1) for d in range(7)})
        emp = self._create_employee("EFLK", "Flaky Emp", available_days=list(range(7)))
        self._assign(emp, proc)

        real_allocate = allocate_employees_for_date
        call_count = 0
        captured_history = None

        def flaky_allocate(db, roster_date, roster_id=None, allocation_history=None):
            nonlocal call_count, captured_history
            call_count += 1
            captured_history = allocation_history
            if call_count == 5:
                raise RuntimeError("Simulated allocation failure on day 5")
            return real_allocate(
                db,
                roster_date,
                roster_id=roster_id,
                allocation_history=allocation_history,
            )

        with patch(
            "app.services.roster_service.allocate_employees_for_date",
            side_effect=flaky_allocate,
        ):
            with self.assertRaises(RuntimeError):
                generate_monthly_roster(self.db, month=1, year=2027, roster_id=draft_id)

        # Stopped immediately on failure without continuing through all 31 days
        self.assertEqual(call_count, 5)
        # History must contain only completed days 1..4 (never failed day 5)
        self.assertIsNotNone(captured_history)
        self.assertEqual(
            captured_history[emp]["working_dates"],
            {date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3), date(2027, 1, 4)},
        )

    def test_10_no_database_records_inserted_updated_or_deleted(self) -> None:
        draft_id = self._create_roster(month=1, year=2027)
        proc = self._create_process("PRO4", "ReadOnly M4 Proc", weekday_staff={1: (True, 1)})
        emp = self._create_employee("ERO4", "ReadOnly M4 Emp", available_days=[1])
        assign_id = self._assign(emp, proc)

        def snapshot_tables() -> dict[str, list[dict]]:
            return {
                "rosters": [
                    dict(r)
                    for r in self.db.execute(
                        text("SELECT * FROM rosters ORDER BY roster_id")
                    ).mappings().all()
                ],
                "roster_entries": [
                    dict(r)
                    for r in self.db.execute(
                        text("SELECT * FROM roster_entries ORDER BY entry_id")
                    ).mappings().all()
                ],
                "roster_validation_runs": [
                    dict(r)
                    for r in self.db.execute(
                        text("SELECT * FROM roster_validation_runs ORDER BY validation_id")
                    ).mappings().all()
                ],
                "roster_conflicts": [
                    dict(r)
                    for r in self.db.execute(
                        text("SELECT * FROM roster_conflicts ORDER BY conflict_id")
                    ).mappings().all()
                ],
            }

        # 1. Full row-level check before & after successful generation
        before_success = snapshot_tables()
        res = generate_monthly_roster(self.db, month=1, year=2027, roster_id=draft_id)
        self.assertEqual(res["total_days"], 31)
        self.assertEqual(before_success, snapshot_tables())

        # 2. Full row-level check before & after mid-month failure
        real_allocate = allocate_employees_for_date
        calls = 0

        def fail_on_day_3(db, roster_date, roster_id=None, allocation_history=None):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise RuntimeError("Simulated mid-month DB safety abort")
            return real_allocate(
                db,
                roster_date,
                roster_id=roster_id,
                allocation_history=allocation_history,
            )

        with patch(
            "app.services.roster_service.allocate_employees_for_date",
            side_effect=fail_on_day_3,
        ):
            with self.assertRaises(RuntimeError):
                generate_monthly_roster(self.db, month=1, year=2027, roster_id=draft_id)
        self.assertEqual(before_success, snapshot_tables())

        # 3. Full row-level check before & after existing-entry rejection
        self._add_entry(
            roster_id=draft_id,
            employee_id=emp,
            assignment_id=assign_id,
            roster_date=date(2027, 1, 4),
        )
        before_fail = snapshot_tables()
        with self.assertRaises(RosterAlreadyPopulatedError):
            generate_monthly_roster(self.db, month=1, year=2027, roster_id=draft_id)
        self.assertEqual(before_fail, snapshot_tables())

    # =========================================================================
    # API Endpoint Tests: GET /api/roster/monthly-preview
    # =========================================================================

    def test_11_monthly_preview_api_endpoint_success_and_error_codes(self) -> None:
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db

        # Verify OpenAPI schema exposes existing and new endpoints
        openapi_paths = app.openapi()["paths"]
        self.assertIn("/api/roster/eligible-employees", openapi_paths)
        self.assertIn("/api/roster/required-staff", openapi_paths)
        self.assertIn("/api/roster/monthly-preview", openapi_paths)

        draft_id = self._create_roster(month=2, year=2027)
        proc = self._create_process(
            "PAPI",
            "API Monthly Proc",
            weekday_staff={1: (True, 1)},
        )
        emp = self._create_employee("EAPI", "API Worker", available_days=[1])
        assign_id = self._assign(emp, proc)

        # 200 OK
        status, payload = _asgi_get("/api/roster/monthly-preview", f"month=2&year=2027&roster_id={draft_id}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["roster_id"], draft_id)
        self.assertEqual(payload["total_days"], 28)
        self.assertEqual(payload["total_operational_days"], 4)
        self.assertTrue(payload["is_fully_staffed"])

        # 404 Not Found for unknown roster_id
        status_404, detail_404 = _asgi_get("/api/roster/monthly-preview", "month=2&year=2027&roster_id=9999999")
        self.assertEqual(status_404, 404)
        self.assertIn("not found", detail_404["detail"].lower())

        # 400 Bad Request for Published roster
        pub_id = self._create_roster(month=2, year=2027, version=2, status="Published")
        status_400, _ = _asgi_get("/api/roster/monthly-preview", f"month=2&year=2027&roster_id={pub_id}")
        self.assertEqual(status_400, 400)

        # 409 Conflict when Draft roster already contains an entry
        self._add_entry(roster_id=draft_id, employee_id=emp, assignment_id=assign_id, roster_date=date(2027, 2, 1))
        status_409, detail_409 = _asgi_get("/api/roster/monthly-preview", f"month=2&year=2027&roster_id={draft_id}")
        self.assertEqual(status_409, 409)
        self.assertIn("existing roster entries", detail_409["detail"].lower())

        # 422 Query validation for invalid month/year
        status_bad_month, _ = _asgi_get("/api/roster/monthly-preview", "month=13&year=2027")
        self.assertEqual(status_bad_month, 422)
        status_bad_year, _ = _asgi_get("/api/roster/monthly-preview", "month=1&year=1999")
        self.assertEqual(status_bad_year, 422)

        # 500 Internal Server Error logs server-side and hides internal SQL error details
        with (
            patch(
                "app.routes.roster_routes.generate_monthly_roster",
                side_effect=RuntimeError("SELECT internal_col FROM secret_sql_table failed"),
            ),
            self.assertLogs("app.routes.roster_routes", level="ERROR"),
        ):
            status_500, detail_500 = _asgi_get("/api/roster/monthly-preview", "month=2&year=2027")
            self.assertEqual(status_500, 500)
            self.assertNotIn("secret_sql_table", detail_500["detail"])

        # Existing Module 1 and Module 2 endpoints still work normally
        status_m2, payload_m2 = _asgi_get("/api/roster/required-staff", f"process_id={proc}&roster_date=2027-02-01")
        self.assertEqual(status_m2, 200)
        self.assertEqual(payload_m2["required_staff"], 1)

        draft_empty = self._create_roster(month=3, year=2027, status="Draft")
        status_m1, payload_m1 = _asgi_get(
            "/api/roster/eligible-employees",
            f"process_id={proc}&roster_date=2027-03-01&roster_id={draft_empty}",
        )
        self.assertEqual(status_m1, 200)
        self.assertEqual(payload_m1["eligible_count"], 1)

    # =========================================================================
    # Cumulative Fairness History Within Preview & Combined With DB History
    # =========================================================================

    def test_12_cumulative_monthly_fairness_within_preview_and_combined_with_db(self) -> None:
        # 1. Empty Draft roster with 2 identically eligible employees across 21 Mon-Fri days in Jan 2027.
        # Cumulative preview history must rotate daily assignments cleanly (11 vs 10) instead of 21 vs 0.
        draft_id = self._create_roster(month=1, year=2027)
        proc = self._create_process(
            "PFROT",
            "Fairness Rotation Proc",
            weekday_staff={1: (True, 1), 2: (True, 1), 3: (True, 1), 4: (True, 1), 5: (True, 1)},
        )
        e1 = self._create_employee("EROT1", "Rotation One", available_days=[1, 2, 3, 4, 5, 6])
        e2 = self._create_employee("EROT2", "Rotation Two", available_days=[1, 2, 3, 4, 5, 6])
        a1 = self._assign(e1, proc)
        a2 = self._assign(e2, proc)

        res = generate_monthly_roster(self.db, month=1, year=2027, roster_id=draft_id)
        operational_days = [d for d in res["daily_rosters"] if d["is_operational_day"]]
        self.assertEqual(len(operational_days), 21)

        chosen_seq = [
            d["processes"][0]["assigned_employees"][0]["employee_id"]
            for d in operational_days
        ]
        # Verify exact fairness progression on opening days:
        # - 2027-01-01 (Fri): tied (0 vs 0) -> e1 (lower employee_id)
        # - 2027-01-04 (Mon): e2 (0 monthly) beats e1 (1 monthly)
        # - 2027-01-05 (Tue): both 1 monthly, e1 (consec=0, last=Jan 1) beats e2 (consec=1, last=Jan 4)
        # - 2027-01-06 (Wed): e2 (1 monthly) beats e1 (2 monthly)
        self.assertEqual(chosen_seq[:4], [e1, e2, e1, e2])
        self.assertEqual(chosen_seq.count(e1), 11)
        self.assertEqual(chosen_seq.count(e2), 10)

        # 2. Combined DB prior-month history + in-memory preview history + duplicate-date protection:
        # On 2027-01-02 (Saturday, operational):
        # - e1 worked Dec 31 (DB Published) + Jan 1 (in-memory, listed twice to test dedup) -> streak=2, monthly=1
        # - e2 worked Dec 29 (DB Published) + Jan 1 (in-memory) -> streak=1, monthly=1
        # Expected: e2 wins Saturday Jan 2 due to lower combined consecutive Working streak!
        feb_draft = self._create_roster(month=1, year=2027, status="Draft")
        proc_sat = self._create_process("PSAT", "Saturday Streak Proc", weekday_staff={6: (True, 1)})
        self._assign(e1, proc_sat)
        self._assign(e2, proc_sat)

        dec_pub = self._create_roster(month=12, year=2026, status="Published")
        self._add_entry(
            roster_id=dec_pub,
            employee_id=e1,
            assignment_id=a1,
            roster_date=date(2026, 12, 31),
        )
        self._add_entry(
            roster_id=dec_pub,
            employee_id=e2,
            assignment_id=a2,
            roster_date=date(2026, 12, 29),
        )

        dup_history = {
            e1: [date(2027, 1, 1), date(2027, 1, 1)],
            e2: {"working_dates": {date(2027, 1, 1)}},
        }
        sat_res = allocate_employees_for_date(
            self.db,
            "2027-01-02",
            roster_id=feb_draft,
            allocation_history=dup_history,
        )
        sat_assigned = sat_res["allocations"][0]["assigned_employees"][0]["employee_id"]
        self.assertEqual(sat_assigned, e2)

        # Calling without allocation_history preserves Module 3 DB-only behavior:
        # e3 also worked Dec 31 -> without preview history, e2 (Dec 29) beats e1 & e3 (Dec 31);
        # when Jan 1 preview history is provided for e1 and e2, e3 (0 monthly days) wins instead.
        e3 = self._create_employee("EROT3", "Rotation Three", available_days=[6])
        a3_sat = self._assign(e3, proc_sat)
        self._add_entry(
            roster_id=dec_pub,
            employee_id=e3,
            assignment_id=a3_sat,
            roster_date=date(2026, 12, 31),
        )
        sat_without_hist = allocate_employees_for_date(
            self.db,
            "2027-01-02",
            roster_id=feb_draft,
        )
        sat_with_hist = allocate_employees_for_date(
            self.db,
            "2027-01-02",
            roster_id=feb_draft,
            allocation_history={e1: {date(2027, 1, 1)}, e2: {date(2027, 1, 1)}},
        )
        self.assertEqual(sat_without_hist["allocations"][0]["assigned_employees"][0]["employee_id"], e2)
        self.assertEqual(sat_with_hist["allocations"][0]["assigned_employees"][0]["employee_id"], e3)

    def test_commit_generated_monthly_roster_persists_entries_and_audit(self) -> None:
        draft_id = self._create_roster(month=1, year=2027, status="Draft")
        proc = self._create_process(
            "PGENCOMMIT",
            "Commit Generation Process",
            weekday_staff={1: (True, 1), 2: (True, 1), 3: (True, 1), 4: (True, 1), 5: (True, 1)},
        )
        e1 = self._create_employee("EGENC1", "Gen One", available_days=[1, 2, 3, 4, 5])
        e2 = self._create_employee("EGENC2", "Gen Two", available_days=[1, 2, 3, 4, 5])
        self._assign(e1, proc)
        self._assign(e2, proc)

        # Backdate generated_at to verify generate updates rosters.generated_at
        self.db.execute(
            text("UPDATE rosters SET generated_at = TIMESTAMP '2020-01-01 00:00:00' WHERE roster_id = :rid"),
            {"rid": draft_id},
        )
        self.db.flush()

        app.dependency_overrides[get_db] = lambda: self.db
        status_code, body = _asgi_post(
            f"/api/rosters/{draft_id}/generate",
            payload={
                "shift_start": "09:00",
                "shift_end": "18:00",
                "changed_by": "ops_generator",
            },
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(body["roster_id"], draft_id)
        self.assertEqual(body["created_entries_count"], 21)
        self.assertEqual(body["entry_count"], 21)
        self.assertEqual(body["total_assigned_staff"], 21)
        self.assertEqual(body["total_shortage"], 0)
        self.assertTrue(body["is_fully_staffed"])
        self.assertEqual(body["shift_start"], "09:00:00")
        self.assertEqual(body["shift_end"], "18:00:00")
        self.assertEqual(body["changed_by"], "ops_generator")
        self.assertGreater(body["generated_at"], "2020-01-01T00:00:00")

        # Verify persisted roster_entries rows have is_manual_change = FALSE and Working status
        saved_entries = (
            self.db.execute(
                text(
                    "SELECT entry_id, employee_id, assignment_id, roster_date, "
                    "schedule_status, shift_start, shift_end, is_manual_change "
                    "FROM roster_entries WHERE roster_id = :rid ORDER BY roster_date ASC"
                ),
                {"rid": draft_id},
            )
            .mappings()
            .all()
        )
        self.assertEqual(len(saved_entries), 21)
        for row in saved_entries:
            self.assertEqual(row["schedule_status"], "Working")
            self.assertFalse(row["is_manual_change"])
            self.assertEqual(row["shift_start"].isoformat(), "09:00:00")
            self.assertEqual(row["shift_end"].isoformat(), "18:00:00")

        # Verify atomic CREATE audit snapshots in roster_entry_audit
        audit_rows = (
            self.db.execute(
                text(
                    "SELECT entry_id, change_action, old_values, new_values, changed_by "
                    "FROM roster_entry_audit WHERE roster_id = :rid"
                ),
                {"rid": draft_id},
            )
            .mappings()
            .all()
        )
        self.assertEqual(len(audit_rows), 21)
        for arow in audit_rows:
            self.assertEqual(arow["change_action"], "CREATE")
            self.assertIsNone(arow["old_values"])
            self.assertFalse(arow["new_values"]["is_manual_change"])
            self.assertEqual(arow["changed_by"], "ops_generator")

        # Re-generating on the now-populated Draft roster must return 409 Conflict
        dup_status, _ = _asgi_post(f"/api/rosters/{draft_id}/generate")
        self.assertEqual(dup_status, 409)

    def test_commit_generated_monthly_roster_error_guards_and_empty_case(self) -> None:
        app.dependency_overrides[get_db] = lambda: self.db

        # 404 on unknown roster
        s404, _ = _asgi_post("/api/rosters/9999999/generate")
        self.assertEqual(s404, 404)

        # 400 on Published roster
        pub_id = self._create_roster(month=2, year=2027, status="Published")
        s400, _ = _asgi_post(f"/api/rosters/{pub_id}/generate")
        self.assertEqual(s400, 400)

        # 422 on invalid shift window
        empty_draft = self._create_roster(month=3, year=2027, status="Draft")
        s422, _ = _asgi_post(
            f"/api/rosters/{empty_draft}/generate",
            payload={"shift_start": "18:00", "shift_end": "09:00"},
        )
        self.assertEqual(s422, 422)

        # Service-level check + empty draft with 0 operational processes -> 0 created entries cleanly
        res = commit_generated_monthly_roster(self.db, roster_id=empty_draft)
        self.assertEqual(res["created_entries_count"], 0)
        self.assertEqual(res["entry_count"], 0)


if __name__ == "__main__":
    unittest.main()
