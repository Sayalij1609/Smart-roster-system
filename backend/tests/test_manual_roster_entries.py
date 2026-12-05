import asyncio
import json
import os
import sys
import unittest
from datetime import date, time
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
    create_roster_entry,
    validate_daily_roster,
)


def _asgi_post_json(path: str, body_dict: dict) -> tuple[int, dict]:
    """Invoke a FastAPI POST JSON endpoint in-process without requiring httpx."""
    raw_body = json.dumps(body_dict).encode("utf-8")

    async def _call() -> tuple[int, dict]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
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


if __name__ == "__main__":
    unittest.main()
