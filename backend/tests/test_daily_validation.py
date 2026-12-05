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


class DailyValidationModuleTests(unittest.TestCase):
    """Comprehensive PostgreSQL-backed tests for Module 5 (Daily Validation Engine & Service)."""

    def setUp(self) -> None:
        self.conn = engine.connect()
        self.trans = self.conn.begin()
        # Use savepoint join mode so validate_daily_roster()'s commit()/rollback() exercises
        # real transactional boundaries while tearDown() rolls back the entire test cleanly.
        Session = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.conn,
            join_transaction_mode="create_savepoint",
        )
        self.db = Session()

        # Isolate processes so seeded processes do not inject unexpected staffing warnings
        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_VAL5', 'Validation Test Brand', 'Active') RETURNING brand_id"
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
                    "VALUES (:pid, 'Weekly', DATE '2028-01-01') RETURNING rule_id"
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
                        "VALUES (:eid, :dow, :avail, DATE '2028-01-01')"
                    ),
                    {"eid": emp_id, "dow": dow, "avail": avail},
                )
        return emp_id

    def _assign(
        self,
        employee_id: int,
        process_id: int,
        *,
        start_date: date = date(2028, 1, 1),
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
    # Tests 1-4: Core Daily Validation Outcomes, History Preservation & Conflicts
    # =========================================================================

    def test_01_valid_roster_day_passes_and_preserves_previous_runs_and_entries(self) -> None:
        # 2028-03-06 is Monday (dow=1)
        roster_id = self._create_roster(month=3, year=2028)
        proc = self._create_process("PV1", "Support Queue", weekday_staff={1: (True, 2)})

        e1 = self._create_employee("EV1", "Alice", available_days=[1])
        e2 = self._create_employee("EV2", "Bob", available_days=[1])
        e3 = self._create_employee("EV3", "Charlie OnLeave", available_days=[1])

        a1 = self._assign(e1, proc)
        a2 = self._assign(e2, proc)
        a3 = self._assign(e3, proc)

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Casual', 'Approved')"
            ),
            {"eid": e3},
        )

        entry1 = self._add_entry(roster_id=roster_id, employee_id=e1, assignment_id=a1, roster_date=date(2028, 3, 6))
        entry2 = self._add_entry(roster_id=roster_id, employee_id=e2, assignment_id=a2, roster_date=date(2028, 3, 6))
        entry3 = self._add_entry(
            roster_id=roster_id,
            employee_id=e3,
            assignment_id=a3,
            roster_date=date(2028, 3, 6),
            schedule_status="Leave",
        )

        entries_before = [
            dict(r)
            for r in self.db.execute(
                text("SELECT * FROM roster_entries WHERE roster_id = :rid ORDER BY entry_id"),
                {"rid": roster_id},
            ).mappings().all()
        ]

        run1 = validate_daily_roster(self.db, roster_id, "2028-03-06", validated_by="scheduler")
        self.assertEqual(run1["roster_id"], roster_id)
        self.assertEqual(run1["validation_scope"], "DAILY")
        self.assertEqual(run1["validation_date"], "2028-03-06")
        self.assertEqual(run1["validation_status"], "Passed")
        self.assertEqual(run1["validated_by"], "scheduler")
        self.assertEqual(run1["total_entries"], 3)
        self.assertEqual(run1["valid_entries"], 3)
        self.assertEqual(run1["invalid_entries"], 0)
        self.assertEqual(run1["error_count"], 0)
        self.assertEqual(run1["warning_count"], 0)
        self.assertEqual(run1["total_conflicts"], 0)
        self.assertEqual(run1["conflicts"], [])
        # Leave entry must be valid yet NOT counted toward operational Working staffing
        self.assertEqual(
            run1["process_staffing"],
            [
                {
                    "process_id": proc,
                    "process_name": "Support Queue",
                    "brand_id": self.brand_id,
                    "required_staff": 2,
                    "assigned_valid_staff": 2,
                    "shortage": 0,
                    "is_sufficient": True,
                }
            ],
        )

        # Running validation a second time creates a new run while preserving run1
        run2 = validate_daily_roster(self.db, roster_id, date(2028, 3, 6), validated_by="qa")
        self.assertNotEqual(run2["validation_id"], run1["validation_id"])
        self.assertGreater(run2["validation_id"], run1["validation_id"])

        persisted_runs = self.db.execute(
            text(
                "SELECT validation_id, validation_scope, validation_date, validation_status, "
                "total_entries, valid_entries, error_count, warning_count, validated_by "
                "FROM roster_validation_runs WHERE roster_id = :rid ORDER BY validation_id"
            ),
            {"rid": roster_id},
        ).mappings().all()
        self.assertEqual(len(persisted_runs), 2)
        self.assertEqual([int(r["validation_id"]) for r in persisted_runs], [run1["validation_id"], run2["validation_id"]])

        # Entries and Draft roster status must never change
        entries_after = [
            dict(r)
            for r in self.db.execute(
                text("SELECT * FROM roster_entries WHERE roster_id = :rid ORDER BY entry_id"),
                {"rid": roster_id},
            ).mappings().all()
        ]
        self.assertEqual(entries_before, entries_after)
        self.assertEqual({e["entry_id"] for e in entries_after}, {entry1, entry2, entry3})
        roster_status = self.db.execute(
            text("SELECT status FROM rosters WHERE roster_id = :rid"),
            {"rid": roster_id},
        ).scalar_one()
        self.assertEqual(roster_status, "Draft")

    def test_02_insufficient_staffing_produces_warning_conflict_with_null_entry_id(self) -> None:
        roster_id = self._create_roster(month=3, year=2028)
        proc = self._create_process("PW1", "Understaffed Queue", weekday_staff={1: (True, 3)})

        e1 = self._create_employee("EW1", "Valid Worker", available_days=[1])
        e2 = self._create_employee("EW2", "On Leave Worker", available_days=[1])
        a1 = self._assign(e1, proc)
        a2 = self._assign(e2, proc)

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Casual', 'Approved')"
            ),
            {"eid": e2},
        )

        self._add_entry(roster_id=roster_id, employee_id=e1, assignment_id=a1, roster_date=date(2028, 3, 6))
        self._add_entry(
            roster_id=roster_id,
            employee_id=e2,
            assignment_id=a2,
            roster_date=date(2028, 3, 6),
            schedule_status="Leave",
        )

        res = validate_daily_roster(self.db, roster_id, "2028-03-06")
        self.assertEqual(res["validation_status"], "Passed with Warnings")
        self.assertEqual(res["total_entries"], 2)
        self.assertEqual(res["valid_entries"], 2)
        self.assertEqual(res["error_count"], 0)
        self.assertEqual(res["warning_count"], 1)
        self.assertEqual(res["total_conflicts"], 1)

        warning = res["conflicts"][0]
        self.assertEqual(warning["severity"], "Warning")
        self.assertEqual(warning["conflict_type"], "INSUFFICIENT_STAFFING")
        self.assertIsNone(warning["roster_entry_id"])
        self.assertIsNone(warning["employee_id"])
        self.assertEqual(warning["process_id"], proc)
        self.assertEqual(warning["brand_id"], self.brand_id)
        self.assertEqual(warning["resolution_status"], "Open")

        # Verify persisted row in PostgreSQL matches
        db_conflict = self.db.execute(
            text("SELECT * FROM roster_conflicts WHERE validation_id = :vid"),
            {"vid": res["validation_id"]},
        ).mappings().one()
        self.assertIsNone(db_conflict["roster_entry_id"])
        self.assertEqual(db_conflict["severity"], "Warning")

    def test_03_invalid_entries_create_error_conflicts_and_do_not_count_toward_staffing(self) -> None:
        roster_id = self._create_roster(month=3, year=2028)
        proc_open = self._create_process("PERR", "Strict Queue", weekday_staff={1: (True, 2)})
        proc_inactive = self._create_process("PINACT", "Inactive Queue", weekday_staff={1: (True, 1)}, status="Inactive")

        # 1. Valid Working employee (only 1 valid for proc_open requiring 2 -> shortage warning too)
        e_valid = self._create_employee("EEV", "Valid Worker", available_days=[1])
        a_valid = self._assign(e_valid, proc_open)
        self._add_entry(roster_id=roster_id, employee_id=e_valid, assignment_id=a_valid, roster_date=date(2028, 3, 6))

        # 2. Inactive employee
        e_inact = self._create_employee("EEI", "Inactive Worker", status="Inactive", available_days=[1])
        a_inact_emp = self._assign(e_inact, proc_open)
        ent_inact_emp = self._add_entry(roster_id=roster_id, employee_id=e_inact, assignment_id=a_inact_emp, roster_date=date(2028, 3, 6))

        # 3. Inactive assignment
        e_inact_asg = self._create_employee("EEA", "Inactive Assign Emp", available_days=[1])
        a_inact = self._assign(e_inact_asg, proc_open, status="Inactive")
        ent_inact_asg = self._add_entry(roster_id=roster_id, employee_id=e_inact_asg, assignment_id=a_inact, roster_date=date(2028, 3, 6))

        # 4. Expired assignment outside date range
        e_exp = self._create_employee("EEX", "Expired Assign Emp", available_days=[1])
        a_exp = self._assign(e_exp, proc_open, start_date=date(2028, 1, 1), end_date=date(2028, 2, 28))
        ent_exp = self._add_entry(roster_id=roster_id, employee_id=e_exp, assignment_id=a_exp, roster_date=date(2028, 3, 6))

        # 5. Approved leave scheduled as Working
        e_leave = self._create_employee("EEL", "Leave Conflict Emp", available_days=[1])
        a_leave = self._assign(e_leave, proc_open)
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Casual', 'Approved')"
            ),
            {"eid": e_leave},
        )
        ent_leave = self._add_entry(roster_id=roster_id, employee_id=e_leave, assignment_id=a_leave, roster_date=date(2028, 3, 6))

        # 6. Approved comp-off scheduled as Working
        e_comp = self._create_employee("EEC", "CompOff Conflict Emp", available_days=[1])
        a_comp = self._assign(e_comp, proc_open)
        self.db.execute(
            text(
                "INSERT INTO comp_offs (employee_id, earned_date, off_date, status) "
                "VALUES (:eid, DATE '2028-03-02', DATE '2028-03-06', 'Approved')"
            ),
            {"eid": e_comp},
        )
        ent_comp = self._add_entry(roster_id=roster_id, employee_id=e_comp, assignment_id=a_comp, roster_date=date(2028, 3, 6))

        # 7. Weekly off employee scheduled as Working (only Sunday available, Monday is Weekly Off)
        e_wo = self._create_employee("EEW", "WeeklyOff Conflict Emp", available_days=[0])
        a_wo = self._assign(e_wo, proc_open)
        ent_wo = self._add_entry(roster_id=roster_id, employee_id=e_wo, assignment_id=a_wo, roster_date=date(2028, 3, 6))

        # 8. Working entry on Inactive process
        e_iproc = self._create_employee("EEP", "Inactive Proc Emp", available_days=[1])
        a_iproc = self._assign(e_iproc, proc_inactive)
        ent_iproc = self._add_entry(roster_id=roster_id, employee_id=e_iproc, assignment_id=a_iproc, roster_date=date(2028, 3, 6))

        # 9. Invalid non-working Leave entry (Pending leave, not Approved)
        e_bad_nw = self._create_employee("EBNW", "Pending Leave Emp", available_days=[1])
        a_bad_nw = self._assign(e_bad_nw, proc_open)
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Sick', 'Pending')"
            ),
            {"eid": e_bad_nw},
        )
        ent_bad_nw = self._add_entry(
            roster_id=roster_id,
            employee_id=e_bad_nw,
            assignment_id=a_bad_nw,
            roster_date=date(2028, 3, 6),
            schedule_status="Leave",
        )

        # 10. Mismatched employee_id vs assignment_id
        e_owner = self._create_employee("EMOWN", "Assign Owner", available_days=[1])
        a_owner = self._assign(e_owner, proc_open)
        ent_mismatch = self._add_entry(
            roster_id=roster_id,
            employee_id=e_bad_nw,
            assignment_id=a_owner,
            roster_date=date(2028, 3, 6),
        )

        res = validate_daily_roster(self.db, roster_id, "2028-03-06")
        self.assertEqual(res["validation_status"], "Failed")
        self.assertEqual(res["total_entries"], 10)
        self.assertEqual(res["valid_entries"], 1)
        self.assertEqual(res["invalid_entries"], 9)
        self.assertEqual(res["error_count"], 9)
        self.assertEqual(res["warning_count"], 1)
        self.assertEqual(res["total_conflicts"], 10)

        # Invalid Working entries must NOT count toward proc_open's required_staff=2 (assigned_valid_staff stays 1)
        self.assertEqual(res["process_staffing"][0]["assigned_valid_staff"], 1)
        self.assertEqual(res["process_staffing"][0]["shortage"], 1)

        by_entry = {c["roster_entry_id"]: c for c in res["conflicts"]}
        self.assertEqual(by_entry[ent_inact_emp]["conflict_type"], "INACTIVE_EMPLOYEE")
        self.assertEqual(by_entry[ent_inact_asg]["conflict_type"], "INACTIVE_ASSIGNMENT")
        self.assertEqual(by_entry[ent_exp]["conflict_type"], "ASSIGNMENT_OUTSIDE_DATE_RANGE")
        self.assertEqual(by_entry[ent_leave]["conflict_type"], "APPROVED_LEAVE_VIOLATION")
        self.assertEqual(by_entry[ent_comp]["conflict_type"], "APPROVED_COMPOFF_VIOLATION")
        self.assertEqual(by_entry[ent_wo]["conflict_type"], "WEEKLY_OFF_VIOLATION")
        self.assertEqual(by_entry[ent_iproc]["conflict_type"], "INACTIVE_PROCESS")
        self.assertEqual(by_entry[ent_bad_nw]["conflict_type"], "INVALID_LEAVE_ENTRY")
        self.assertEqual(by_entry[ent_mismatch]["conflict_type"], "ASSIGNMENT_EMPLOYEE_MISMATCH")
        self.assertEqual(by_entry[None]["conflict_type"], "INSUFFICIENT_STAFFING")
        self.assertEqual(by_entry[None]["severity"], "Warning")

    def test_04_duplicate_working_assignments_on_same_date_rejected_and_not_counted(self) -> None:
        roster_id = self._create_roster(month=3, year=2028)
        proc_a = self._create_process("PDA", "Dup Proc A", weekday_staff={1: (True, 1)})
        proc_b = self._create_process("PDB", "Dup Proc B", weekday_staff={1: (True, 1)})

        e1 = self._create_employee("EDUP", "Double Booked", available_days=[1])
        a1 = self._assign(e1, proc_a)
        a2 = self._assign(e1, proc_b)

        ent1 = self._add_entry(roster_id=roster_id, employee_id=e1, assignment_id=a1, roster_date=date(2028, 3, 6))
        ent2 = self._add_entry(roster_id=roster_id, employee_id=e1, assignment_id=a2, roster_date=date(2028, 3, 6))

        res = validate_daily_roster(self.db, roster_id, "2028-03-06")
        self.assertEqual(res["validation_status"], "Failed")
        self.assertEqual(res["total_entries"], 2)
        self.assertEqual(res["valid_entries"], 0)
        self.assertEqual(res["error_count"], 2)
        self.assertEqual(res["warning_count"], 2)
        self.assertEqual(res["total_conflicts"], 4)

        errors = [c for c in res["conflicts"] if c["severity"] == "Error"]
        self.assertEqual({e["roster_entry_id"] for e in errors}, {ent1, ent2})
        self.assertTrue(all(e["conflict_type"] == "DUPLICATE_WORKING_ASSIGNMENT" for e in errors))

        # Both processes remain unstaffed because duplicate entries are excluded from coverage
        self.assertEqual(
            {p["process_id"]: p["assigned_valid_staff"] for p in res["process_staffing"]},
            {proc_a: 0, proc_b: 0},
        )

    # =========================================================================
    # Tests 5-7: Draft-Only Enforcement, Atomic Rollback & API Endpoint
    # =========================================================================

    def test_05_non_draft_rosters_mismatch_and_invalid_inputs_rejected(self) -> None:
        pub_id = self._create_roster(month=3, year=2028, status="Published")
        fin_id = self._create_roster(month=3, year=2028, status="Finalised")
        arch_id = self._create_roster(month=3, year=2028, status="Archived")
        draft_id = self._create_roster(month=3, year=2028, status="Draft")

        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()

        for blocked_id in (pub_id, fin_id):
            with self.assertRaises(DraftRosterRequiredError):
                validate_daily_roster(self.db, blocked_id, "2028-03-06")

        with self.assertRaises(ValueError):
            validate_daily_roster(self.db, arch_id, "2028-03-06")

        # Date outside roster month/year
        with self.assertRaises(ValueError):
            validate_daily_roster(self.db, draft_id, "2028-04-06")

        with self.assertRaises(RosterNotFoundError):
            validate_daily_roster(self.db, 9999999, "2028-03-06")

        with self.assertRaises(ValueError):
            validate_daily_roster(None, draft_id, "2028-03-06")  # type: ignore[arg-type]
        for bad_rid in (0, -1, True, False, "1"):
            with self.assertRaises(ValueError):
                validate_daily_roster(self.db, bad_rid, "2028-03-06")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            validate_daily_roster(self.db, draft_id, "bad-date")
        with self.assertRaises(ValueError):
            validate_daily_roster(self.db, draft_id, "2028-03-06", validated_by="x" * 101)

        runs_after = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        self.assertEqual(runs_before, runs_after)

        # Session must remain in a safe, reusable state after validation errors
        follow_up = validate_daily_roster(self.db, draft_id, "2028-03-06")
        self.assertEqual(follow_up["validation_status"], "Passed")

        # When starting from an idle clean Session (no prior caller transaction),
        # a validation error must also close out its read transaction cleanly.
        CleanSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        clean_db = CleanSession()
        try:
            self.assertFalse(clean_db.in_transaction())
            with self.assertRaises(RosterNotFoundError):
                validate_daily_roster(clean_db, 9999999, "2028-03-06")
            self.assertFalse(clean_db.in_transaction())
        finally:
            clean_db.close()

    def test_06_transaction_rolls_back_atomically_if_conflict_insert_fails(self) -> None:
        roster_id = self._create_roster(month=3, year=2028)
        self._create_process("PRBK", "Rollback Proc", weekday_staff={1: (True, 1)})

        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        conflicts_before = self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one()

        real_execute = self.db.execute

        def failing_conflict_execute(statement, params=None, *args, **kwargs):
            if "INSERT INTO roster_conflicts" in str(statement):
                raise RuntimeError("Simulated conflict persistence failure")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=failing_conflict_execute):
            with self.assertRaises(RuntimeError):
                validate_daily_roster(self.db, roster_id, "2028-03-06")

        # Verify validation_runs insert from earlier in the same failed transaction was rolled back
        self.assertEqual(
            self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one(),
            runs_before,
        )
        self.assertEqual(
            self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one(),
            conflicts_before,
        )

        # Session must remain usable after persistence rollback
        recovered = validate_daily_roster(self.db, roster_id, "2028-03-06")
        self.assertEqual(recovered["validation_status"], "Passed with Warnings")

    def test_07_validate_daily_api_endpoint_responses_and_history(self) -> None:
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db

        # Verify OpenAPI includes the new POST route alongside existing GET routes
        openapi_paths = app.openapi()["paths"]
        self.assertIn("/api/roster/validate-daily", openapi_paths)
        self.assertIn("post", openapi_paths["/api/roster/validate-daily"])

        roster_id = self._create_roster(month=3, year=2028)
        proc = self._create_process("PAPI5", "Daily API Queue", weekday_staff={1: (True, 1)})
        e1 = self._create_employee("EAPI5", "Daily API Emp", available_days=[1])
        a1 = self._assign(e1, proc)
        self._add_entry(roster_id=roster_id, employee_id=e1, assignment_id=a1, roster_date=date(2028, 3, 6))

        # 200 OK - Passed
        status_ok, payload_ok = _asgi_post(
            "/api/roster/validate-daily",
            f"roster_id={roster_id}&roster_date=2028-03-06&validated_by=api_tester",
        )
        self.assertEqual(status_ok, 200)
        self.assertEqual(payload_ok["roster_id"], roster_id)
        self.assertEqual(payload_ok["validation_scope"], "DAILY")
        self.assertEqual(payload_ok["validation_status"], "Passed")
        self.assertEqual(payload_ok["total_entries"], 1)
        self.assertEqual(payload_ok["valid_entries"], 1)
        self.assertGreater(payload_ok["validation_id"], 0)

        # 200 OK - Passed with Warnings on another operational Monday (2028-03-13, no entries)
        status_warn, payload_warn = _asgi_post(
            "/api/roster/validate-daily",
            f"roster_id={roster_id}&roster_date=2028-03-13",
        )
        self.assertEqual(status_warn, 200)
        self.assertEqual(payload_warn["validation_status"], "Passed with Warnings")
        self.assertEqual(payload_warn["warning_count"], 1)
        self.assertEqual(payload_warn["conflicts"][0]["conflict_type"], "INSUFFICIENT_STAFFING")

        # 404 Not Found - unknown roster_id
        status_404, detail_404 = _asgi_post(
            "/api/roster/validate-daily",
            "roster_id=9999999&roster_date=2028-03-06",
        )
        self.assertEqual(status_404, 404)
        self.assertIn("not found", detail_404["detail"].lower())

        # 400 Bad Request - non-Draft roster
        pub_id = self._create_roster(month=3, year=2028, status="Published")
        status_400, _ = _asgi_post(
            "/api/roster/validate-daily",
            f"roster_id={pub_id}&roster_date=2028-03-06",
        )
        self.assertEqual(status_400, 400)

        # 422 Unprocessable Entity - invalid query params
        status_422, _ = _asgi_post(
            "/api/roster/validate-daily",
            "roster_id=0&roster_date=2028-03-06",
        )
        self.assertEqual(status_422, 422)

        # 500 Internal Server Error logs server-side and hides raw SQL details
        with (
            patch(
                "app.routes.roster_routes.validate_daily_roster",
                side_effect=RuntimeError("SELECT sensitive_col FROM internal_table failed"),
            ),
            self.assertLogs("app.routes.roster_routes", level="ERROR"),
        ):
            status_500, detail_500 = _asgi_post(
                "/api/roster/validate-daily",
                f"roster_id={roster_id}&roster_date=2028-03-06",
            )
            self.assertEqual(status_500, 500)
            self.assertNotIn("internal_table", detail_500["detail"])

    def test_08_valid_public_holiday_off_entry_excluded_from_working_staffing(self) -> None:
        # 2028-03-08 is Wednesday (dow=3)
        roster_id = self._create_roster(month=3, year=2028)
        proc = self._create_process("PPH", "Holiday Operational Queue", weekday_staff={3: (True, 1)})

        cal_id = self.db.execute(
            text(
                "INSERT INTO holiday_calendars (calendar_name, status) "
                "VALUES ('Mod5 Brand Holiday Cal', 'Active') RETURNING calendar_id"
            )
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from) "
                "VALUES (:cid, :bid, DATE '2028-01-01')"
            ),
            {"cid": cal_id, "bid": self.brand_id},
        )
        self.db.execute(
            text(
                "INSERT INTO public_holidays (calendar_id, holiday_date, holiday_name) "
                "VALUES (:cid, DATE '2028-03-08', 'Brand Founding Day')"
            ),
            {"cid": cal_id},
        )

        emp = self._create_employee("EPH", "Holiday Off Emp", available_days=[3])
        assign_id = self._assign(emp, proc)
        self._add_entry(
            roster_id=roster_id,
            employee_id=emp,
            assignment_id=assign_id,
            roster_date=date(2028, 3, 8),
            schedule_status="Public Holiday Off",
        )

        res = validate_daily_roster(self.db, roster_id, "2028-03-08")
        self.assertEqual(res["total_entries"], 1)
        self.assertEqual(res["valid_entries"], 1)
        self.assertEqual(res["error_count"], 0)
        self.assertEqual(res["warning_count"], 1)
        self.assertEqual(res["validation_status"], "Passed with Warnings")
        self.assertEqual(
            res["process_staffing"],
            [
                {
                    "process_id": proc,
                    "process_name": "Holiday Operational Queue",
                    "brand_id": self.brand_id,
                    "required_staff": 1,
                    "assigned_valid_staff": 0,
                    "shortage": 1,
                    "is_sufficient": False,
                }
            ],
        )
        self.assertEqual(res["conflicts"][0]["conflict_type"], "INSUFFICIENT_STAFFING")
        self.assertIsNone(res["conflicts"][0]["roster_entry_id"])

    def test_09_closed_process_on_selected_date_generates_no_shortage_warning(self) -> None:
        # Process open Monday (dow=1, req=2), explicitly closed Sunday (dow=0, is_operational=False)
        roster_id = self._create_roster(month=3, year=2028)
        proc = self._create_process(
            "PCLS",
            "Weekday Only Queue",
            weekday_staff={0: (False, 0), 1: (True, 2)},
        )
        emp = self._create_employee("EWOFF", "Sunday Off Emp", available_days=[1])
        assign_id = self._assign(emp, proc)
        # Valid Weekly Off entry on Sunday 2028-03-05
        self._add_entry(
            roster_id=roster_id,
            employee_id=emp,
            assignment_id=assign_id,
            roster_date=date(2028, 3, 5),
            schedule_status="Weekly Off",
        )

        res_sunday = validate_daily_roster(self.db, roster_id, "2028-03-05")
        self.assertEqual(res_sunday["total_entries"], 1)
        self.assertEqual(res_sunday["valid_entries"], 1)
        self.assertEqual(res_sunday["error_count"], 0)
        self.assertEqual(res_sunday["warning_count"], 0)
        self.assertEqual(res_sunday["total_conflicts"], 0)
        self.assertEqual(res_sunday["process_staffing"], [])
        self.assertEqual(res_sunday["conflicts"], [])
        self.assertEqual(res_sunday["validation_status"], "Passed")

        # Empty Draft roster on operational Monday 2028-03-06 produces Passed with Warnings
        res_empty_mon = validate_daily_roster(self.db, roster_id, "2028-03-06")
        self.assertEqual(res_empty_mon["total_entries"], 0)
        self.assertEqual(res_empty_mon["valid_entries"], 0)
        self.assertEqual(res_empty_mon["error_count"], 0)
        self.assertEqual(res_empty_mon["warning_count"], 1)
        self.assertEqual(res_empty_mon["validation_status"], "Passed with Warnings")
        self.assertEqual(res_empty_mon["conflicts"][0]["conflict_type"], "INSUFFICIENT_STAFFING")

    def test_10_daily_caller_owned_transaction_and_function_owned_commit(self) -> None:
        roster_id = self._create_roster(month=3, year=2028)
        self._create_process("PDT", "Daily Tx Proc", weekday_staff={1: (True, 1)})
        self.db.commit()  # Start from clean transaction boundary (in_transaction() == False)

        # 1. Successful daily validation inside an existing caller-owned transaction
        caller_emp = self._create_employee("ED_CALLER", "Daily Caller Uncommitted", available_days=[1])
        self.assertTrue(self.db.in_transaction())
        outer_tx = self.db.get_transaction()

        res_in_tx = validate_daily_roster(self.db, roster_id, "2028-03-06", validated_by="daily_caller")
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_validation_runs WHERE validation_id = :vid"),
                {"vid": res_in_tx["validation_id"]},
            ).scalar_one(),
            1,
        )

        # Caller rolls back outer transaction -> both caller work and daily validation undo together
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
                {"vid": res_in_tx["validation_id"]},
            ).scalar_one(),
            0,
        )
        self.db.commit()

        # 2. Failed daily persistence inside caller-owned transaction preserves caller work atomically
        caller_keep = self._create_employee("ED_KEEP", "Daily Keep Caller", available_days=[1])
        outer_tx_fail = self.db.get_transaction()
        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        conflicts_before = self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one()
        real_execute = self.db.execute

        def fail_on_conflict(statement, params=None, *args, **kwargs):
            if "INSERT INTO roster_conflicts" in str(statement):
                raise RuntimeError("Simulated daily conflict insert crash inside caller tx")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_on_conflict):
            with self.assertRaises(RuntimeError):
                validate_daily_roster(self.db, roster_id, "2028-03-06")

        self.assertEqual(
            self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one(),
            runs_before,
        )
        self.assertEqual(
            self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one(),
            conflicts_before,
        )
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx_fail)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_keep},
            ).scalar_one(),
            "Daily Keep Caller",
        )
        self.db.commit()

        # 3. Function-owned transaction (no caller tx open) commits cleanly
        self.assertFalse(self.db.in_transaction())
        res_owned = validate_daily_roster(self.db, roster_id, "2028-03-06", validated_by="daily_owned")
        self.assertFalse(self.db.in_transaction())
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_validation_runs WHERE validation_id = :vid"),
                {"vid": res_owned["validation_id"]},
            ).scalar_one(),
            1,
        )


if __name__ == "__main__":
    unittest.main()
