import asyncio
import json
import os
import sys
import threading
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
    RosterEntryReferencedByConflictError,
    delete_roster_entry,
    validate_daily_roster,
)


def _asgi_delete(path: str, query_string: str = "") -> tuple[int, dict]:
    """Invoke a FastAPI DELETE endpoint in-process without requiring httpx."""

    async def _call() -> tuple[int, dict]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "DELETE",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_string.encode("ascii"),
            "headers": [],
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }
        messages: list[dict] = []

        async def receive() -> dict:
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


class RosterEntryDeleteTests(unittest.TestCase):
    """Focused PostgreSQL-backed tests for Module 6 Phase 3 (Delete Roster Entry)."""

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

        # Isolate seeded processes from interfering in validation setup
        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_DEL6', 'Delete Entry Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

        self.draft_roster_id = self._create_roster(month=3, year=2028, status="Draft")
        self.proc_id = self._create_process(
            "PDEL1",
            "Delete Test Queue",
            weekday_staff={1: (True, 1), 2: (True, 1), 3: (True, 1)},
        )
        self.emp1_id = self._create_employee("EDEL1", "Alice Delete", available_days=[1, 2, 3])
        self.emp2_id = self._create_employee("EDEL2", "Bob Keep", available_days=[1, 2, 3])
        self.assign1_id = self._assign(self.emp1_id, self.proc_id)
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
    ) -> int:
        proc_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, :code, :name, 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id, "code": code, "name": name},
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
        available_days: list[int] | None = None,
    ) -> int:
        emp_id = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES (:code, :name, :email, 'Active') RETURNING employee_id"
            ),
            {
                "code": code,
                "name": full_name,
                "email": f"{code.lower()}@example.com",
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

    def _assign(self, employee_id: int, process_id: int) -> int:
        return self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2027-01-01', NULL, 'Active') RETURNING assignment_id"
            ),
            {"eid": employee_id, "bid": self.brand_id, "pid": process_id},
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
        shift_end: time | None = time(17, 30),
        is_manual_change: bool = True,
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
    # Tests 1-3: Successful Deletion, Complete Old Snapshot & SET NULL Audit
    # =========================================================================

    def test_01_successful_deletion_audit_snapshot_and_set_null_entry_id(self) -> None:
        # Covers scenarios 1, 2, 3
        target_entry_id = self._insert_entry(
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 15),
            shift_end=time(18, 0),
            is_manual_change=True,
        )
        other_entry_id = self._insert_entry(
            employee_id=self.emp2_id,
            assignment_id=self.assign2_id,
            roster_date=date(2028, 3, 7),
        )

        # Fetch pre-delete created_at for exact snapshot comparison
        created_at_db = self.db.execute(
            text("SELECT created_at FROM roster_entries WHERE entry_id = :eid"),
            {"eid": target_entry_id},
        ).scalar_one()

        res = delete_roster_entry(self.db, target_entry_id, changed_by="ops_admin")

        # Dedicated response structure without stale entry fields
        self.assertEqual(
            set(res.keys()),
            {
                "entry_id",
                "roster_id",
                "audit_id",
                "change_action",
                "changed_by",
                "changed_at",
                "message",
            },
        )
        self.assertEqual(res["entry_id"], target_entry_id)
        self.assertEqual(res["roster_id"], self.draft_roster_id)
        self.assertEqual(res["change_action"], "DELETE")
        self.assertEqual(res["changed_by"], "ops_admin")
        self.assertGreater(res["audit_id"], 0)
        self.assertIsNotNone(res["changed_at"])

        # Target row is deleted; sibling entry and Draft roster status are untouched
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": target_entry_id},
            ).scalar_one(),
            0,
        )
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": other_entry_id},
            ).scalar_one(),
            1,
        )
        self.assertEqual(
            self.db.execute(
                text("SELECT status FROM rosters WHERE roster_id = :rid"),
                {"rid": self.draft_roster_id},
            ).scalar_one(),
            "Draft",
        )

        # Audit row remains with entry_id = NULL (fk_audit_roster_entry ON DELETE SET NULL),
        # full old_values snapshot, and new_values IS NULL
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
        self.assertIsNone(audit_row["entry_id"])
        self.assertEqual(audit_row["change_action"], "DELETE")
        self.assertIsNone(audit_row["new_values"])
        self.assertEqual(audit_row["changed_by"], "ops_admin")
        self.assertEqual(
            audit_row["old_values"],
            {
                "entry_id": target_entry_id,
                "roster_id": self.draft_roster_id,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_id,
                "roster_date": "2028-03-06",
                "schedule_status": "Working",
                "shift_start": "09:15:00",
                "shift_end": "18:00:00",
                "is_manual_change": True,
                "created_at": created_at_db.isoformat() if created_at_db is not None else None,
            },
        )

    # =========================================================================
    # Tests 4-7: Missing Entry, Non-Draft Roster & Validation Conflict Blocks
    # =========================================================================

    def test_02_missing_entry_invalid_inputs_and_non_draft_rosters_rejected(self) -> None:
        # Covers scenarios 4, 5
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()

        with self.assertRaises(RosterEntryNotFoundError):
            delete_roster_entry(self.db, 9999999)

        with self.assertRaises(ValueError):
            delete_roster_entry(None, 1)  # type: ignore[arg-type]
        for bad_id in (0, -1, True, False, "1"):
            with self.assertRaises(ValueError):
                delete_roster_entry(self.db, bad_id)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            delete_roster_entry(self.db, 1, changed_by="x" * 101)
        with self.assertRaises(ValueError):
            delete_roster_entry(self.db, 1, changed_by=123)  # type: ignore[arg-type]

        pub_roster = self._create_roster(month=3, year=2028, status="Published")
        fin_roster = self._create_roster(month=3, year=2028, status="Finalised")
        arch_roster = self._create_roster(month=3, year=2028, status="Archived")

        pub_entry = self._insert_entry(roster_id=pub_roster, roster_date=date(2028, 3, 6))
        fin_entry = self._insert_entry(roster_id=fin_roster, roster_date=date(2028, 3, 7))
        arch_entry = self._insert_entry(roster_id=arch_roster, roster_date=date(2028, 3, 8))

        with self.assertRaises(DraftRosterRequiredError):
            delete_roster_entry(self.db, pub_entry)
        with self.assertRaises(DraftRosterRequiredError):
            delete_roster_entry(self.db, fin_entry)
        with self.assertRaises(ValueError):
            delete_roster_entry(self.db, arch_entry)

        # All non-Draft entries still exist and no audit row written
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id IN (:e1, :e2, :e3)"),
                {"e1": pub_entry, "e2": fin_entry, "e3": arch_entry},
            ).scalar_one(),
            3,
        )
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

    def test_03_blocked_by_referencing_conflict_and_preserves_validation_history(self) -> None:
        # Covers scenarios 6, 7 (+ verifies non-referencing runs/conflicts do not block deletion)
        # Put emp1 on Approved leave on 2028-03-06 while giving emp1 a Working entry so validation flags a conflict
        invalid_entry_id = self._insert_entry(roster_date=date(2028, 3, 6), schedule_status="Working")
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Casual', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        val_res = validate_daily_roster(
            self.db, self.draft_roster_id, "2028-03-06", validated_by="validator"
        )
        self.assertGreater(val_res["total_conflicts"], 0)

        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        conflicts_before = self.db.execute(
            text("SELECT conflict_id, roster_entry_id FROM roster_conflicts ORDER BY conflict_id")
        ).fetchall()
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()

        with self.assertRaises(RosterEntryReferencedByConflictError):
            delete_roster_entry(self.db, invalid_entry_id, changed_by="ops_mgr")

        # Entry, conflicts, validation runs, and audit remain completely unchanged
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": invalid_entry_id},
            ).scalar_one(),
            1,
        )
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one(), runs_before)
        self.assertEqual(
            self.db.execute(
                text("SELECT conflict_id, roster_entry_id FROM roster_conflicts ORDER BY conflict_id")
            ).fetchall(),
            conflicts_before,
        )
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

        # Meanwhile, another entry WITHOUT a direct roster_entry_id conflict reference CAN be deleted cleanly,
        # even while roster_validation_runs and shortage/other-entry conflicts exist, without auto-validation
        clean_entry_id = self._insert_entry(
            employee_id=self.emp2_id,
            assignment_id=self.assign2_id,
            roster_date=date(2028, 3, 7),
            schedule_status="Working",
        )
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
                "app.services.roster_service.allocate_employees_for_date",
                side_effect=AssertionError("Auto allocation must not run"),
            ),
            patch(
                "app.services.roster_service.generate_monthly_roster",
                side_effect=AssertionError("Auto monthly regeneration must not run"),
            ),
        ):
            del_res = delete_roster_entry(self.db, clean_entry_id, changed_by="ops_mgr")

        self.assertEqual(del_res["entry_id"], clean_entry_id)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one(), runs_before)
        self.assertEqual(
            self.db.execute(
                text("SELECT conflict_id, roster_entry_id FROM roster_conflicts ORDER BY conflict_id")
            ).fetchall(),
            conflicts_before,
        )

    # =========================================================================
    # Tests 8-10: Atomicity Rollbacks & Caller-Owned Transaction Preservation
    # =========================================================================

    def test_04_atomic_rollback_on_audit_failure_and_delete_failure(self) -> None:
        # Covers scenarios 8, 9
        entry_id = self._insert_entry(roster_date=date(2028, 3, 6))
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()
        real_execute = self.db.execute

        # 1. Audit insertion failure -> entry must NOT be deleted
        def fail_audit(statement, params=None, *args, **kwargs):
            if "INSERT INTO roster_entry_audit" in str(statement):
                raise RuntimeError("Simulated audit insert crash during delete")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_audit):
            with self.assertRaises(RuntimeError):
                delete_roster_entry(self.db, entry_id, changed_by="mgr")

        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": entry_id},
            ).scalar_one(),
            1,
        )
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

        # 2. DELETE failure -> INSERT INTO roster_entry_audit must roll back atomically
        def fail_delete(statement, params=None, *args, **kwargs):
            if "DELETE FROM roster_entries" in str(statement):
                raise RuntimeError("Simulated DELETE FROM roster_entries crash")
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=fail_delete):
            with self.assertRaises(RuntimeError):
                delete_roster_entry(self.db, entry_id, changed_by="mgr")

        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": entry_id},
            ).scalar_one(),
            1,
        )
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

    def test_05_caller_owned_transaction_preservation_and_owned_commit(self) -> None:
        # Covers scenario 10
        entry1_id = self._insert_entry(roster_date=date(2028, 3, 6))
        entry2_id = self._insert_entry(roster_date=date(2028, 3, 7))
        self.db.commit()

        # 1. Successful delete inside caller-owned transaction keeps outer tx open
        caller_emp = self._create_employee("EDEL_TX", "Caller Tx Emp")
        self.assertTrue(self.db.in_transaction())
        outer_tx = self.db.get_transaction()

        res_ok = delete_roster_entry(self.db, entry1_id, changed_by="caller_tx")
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)

        # Rolling back caller transaction reverts both caller_emp and entry deletion + audit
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
                {"eid": entry1_id},
            ).scalar_one(),
            1,
        )
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entry_audit WHERE audit_id = :aid"),
                {"aid": res_ok["audit_id"]},
            ).scalar_one(),
            0,
        )
        self.db.commit()

        # 2. Failed savepoint inside caller-owned transaction preserves caller's prior uncommitted work
        caller_keep = self._create_employee("EDEL_KEEP", "Keep Caller Emp")
        outer_tx_fail = self.db.get_transaction()

        with self.assertRaises(RosterEntryNotFoundError):
            delete_roster_entry(self.db, 9999999)

        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx_fail)
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_keep},
            ).scalar_one(),
            "Keep Caller Emp",
        )
        self.db.commit()

        # 3. Pre-savepoint begin_nested() failure rolls back cleanly without leaving PendingRollbackError
        _ = self._create_employee("EDEL_NEST", "BeginNested Fail")
        with patch.object(
            self.db,
            "begin_nested",
            side_effect=OperationalError("SAVEPOINT", {}, Exception("simulated savepoint open error")),
        ):
            with self.assertRaises(RuntimeError):
                delete_roster_entry(self.db, entry1_id)

        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": entry1_id},
            ).scalar_one(),
            1,
        )
        self.db.commit()

        # 4. Function-owned transaction (in_transaction() == False) commits cleanly
        self.assertFalse(self.db.in_transaction())
        res_owned = delete_roster_entry(self.db, entry2_id, changed_by="owned_commit")
        self.assertFalse(self.db.in_transaction())
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
                {"eid": entry2_id},
            ).scalar_one(),
            0,
        )
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM roster_entry_audit WHERE audit_id = :aid AND entry_id IS NULL"),
                {"aid": res_owned["audit_id"]},
            ).scalar_one(),
            1,
        )

    # =========================================================================
    # Tests 6 & 7 (API + Locking SQL verification)
    # =========================================================================

    def test_06_for_update_row_locking_sql_used_during_deletion(self) -> None:
        # Scenario 11 (query-level lock verification)
        entry_id = self._insert_entry(roster_date=date(2028, 3, 6))
        captured_sqls: list[str] = []
        real_execute = self.db.execute

        def spy_execute(statement, params=None, *args, **kwargs):
            captured_sqls.append(str(statement))
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=spy_execute):
            delete_roster_entry(self.db, entry_id)

        self.assertTrue(
            any("FOR UPDATE OF re" in sql for sql in captured_sqls),
            f"Expected FOR UPDATE OF re in captured SQL statements: {captured_sqls}",
        )

    def test_07_api_delete_roster_entries_http_200_and_error_codes(self) -> None:
        # Covers scenario 12
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db

        openapi_paths = app.openapi()["paths"]
        self.assertIn("/api/roster/entries/{entry_id}", openapi_paths)
        self.assertIn("delete", openapi_paths["/api/roster/entries/{entry_id}"])

        entry_ok = self._insert_entry(roster_date=date(2028, 3, 6), schedule_status="Working")

        # 200 OK
        status_200, payload_200 = _asgi_delete(
            f"/api/roster/entries/{entry_ok}",
            query_string="changed_by=api_deleter",
        )
        self.assertEqual(status_200, 200)
        self.assertEqual(
            set(payload_200.keys()),
            {
                "entry_id",
                "roster_id",
                "audit_id",
                "change_action",
                "changed_by",
                "changed_at",
                "message",
            },
        )
        self.assertEqual(payload_200["entry_id"], entry_ok)
        self.assertEqual(payload_200["roster_id"], self.draft_roster_id)
        self.assertEqual(payload_200["change_action"], "DELETE")
        self.assertEqual(payload_200["changed_by"], "api_deleter")

        # 404 Not Found - already deleted or unknown ID
        status_404_again, _ = _asgi_delete(f"/api/roster/entries/{entry_ok}")
        self.assertEqual(status_404_again, 404)
        status_404_missing, _ = _asgi_delete("/api/roster/entries/9999999")
        self.assertEqual(status_404_missing, 404)

        # 400 Bad Request - non-Draft roster
        pub_roster = self._create_roster(month=3, year=2028, status="Published")
        pub_entry = self._insert_entry(roster_id=pub_roster, roster_date=date(2028, 3, 6))
        status_400, detail_400 = _asgi_delete(f"/api/roster/entries/{pub_entry}")
        self.assertEqual(status_400, 400)
        self.assertIn("Draft", detail_400["detail"])

        # 409 Conflict - referenced by existing roster_conflicts row
        conflict_entry = self._insert_entry(roster_date=date(2028, 3, 7), schedule_status="Working")
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-07', DATE '2028-03-07', 'Sick', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        validate_daily_roster(self.db, self.draft_roster_id, "2028-03-07")
        status_409, detail_409 = _asgi_delete(f"/api/roster/entries/{conflict_entry}")
        self.assertEqual(status_409, 409)
        self.assertIn("conflict", detail_409["detail"].lower())

        # 422 Unprocessable Entity - invalid path or query param
        status_422_path, _ = _asgi_delete("/api/roster/entries/0")
        self.assertEqual(status_422_path, 422)
        status_422_query, _ = _asgi_delete(
            f"/api/roster/entries/{conflict_entry}",
            query_string="changed_by=" + ("a" * 101),
        )
        self.assertEqual(status_422_query, 422)

        # 500 Internal Server Error hides raw SQL error details
        entry_500 = self._insert_entry(
            employee_id=self.emp2_id,
            assignment_id=self.assign2_id,
            roster_date=date(2028, 3, 8),
        )
        with (
            patch(
                "app.routes.roster_routes.delete_roster_entry",
                side_effect=RuntimeError("DELETE sensitive SQL details"),
            ),
            self.assertLogs("app.routes.roster_routes", level="ERROR"),
        ):
            status_500, detail_500 = _asgi_delete(f"/api/roster/entries/{entry_500}")
            self.assertEqual(status_500, 500)
            self.assertNotIn("sensitive SQL", detail_500["detail"])


class RosterEntryDeleteConcurrencyTests(unittest.TestCase):
    """Real two-connection PostgreSQL concurrency test for FOR UPDATE OF re locking."""

    def test_08_concurrent_delete_waits_for_lock_and_returns_not_found(self) -> None:
        # Scenario 11 (two independent sessions racing on the same committed roster_entries row)
        setup_db = SessionLocal()
        brand_id = None
        proc_id = None
        emp_id = None
        assign_id = None
        roster_id = None
        entry_id = None

        try:
            brand_id = setup_db.execute(
                text(
                    "INSERT INTO brands (brand_code, brand_name, status) "
                    "VALUES ('BR_CONC_DEL', 'Concurrent Delete Brand', 'Active') RETURNING brand_id"
                )
            ).scalar_one()
            proc_id = setup_db.execute(
                text(
                    "INSERT INTO processes (brand_id, process_code, process_name, status) "
                    "VALUES (:bid, 'PCONC_DEL', 'Concurrent Delete Proc', 'Active') RETURNING process_id"
                ),
                {"bid": brand_id},
            ).scalar_one()
            emp_id = setup_db.execute(
                text(
                    "INSERT INTO employees (employee_code, full_name, email, status) "
                    "VALUES ('ECONC_DEL', 'Concurrent Delete Emp', 'econc_del@example.com', 'Active') RETURNING employee_id"
                )
            ).scalar_one()
            assign_id = setup_db.execute(
                text(
                    "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                    "VALUES (:eid, :bid, :pid, DATE '2027-01-01', NULL, 'Active') RETURNING assignment_id"
                ),
                {"eid": emp_id, "bid": brand_id, "pid": proc_id},
            ).scalar_one()
            next_version = setup_db.execute(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM rosters WHERE month = 11 AND year = 2029"
                )
            ).scalar_one()
            roster_id = setup_db.execute(
                text(
                    "INSERT INTO rosters (month, year, version, status, created_by) "
                    "VALUES (11, 2029, :v, 'Draft', 'concurrency_test') RETURNING roster_id"
                ),
                {"v": int(next_version)},
            ).scalar_one()
            entry_id = setup_db.execute(
                text(
                    "INSERT INTO roster_entries "
                    "(roster_id, employee_id, assignment_id, roster_date, schedule_status, is_manual_change) "
                    "VALUES (:rid, :eid, :aid, DATE '2029-11-05', 'Working', TRUE) RETURNING entry_id"
                ),
                {"rid": roster_id, "eid": emp_id, "aid": assign_id},
            ).scalar_one()
            setup_db.commit()
        finally:
            setup_db.close()

        lock_acquired = threading.Event()
        second_result: dict[str, object] = {}

        def second_deleter() -> None:
            lock_acquired.wait(timeout=5)
            db2 = SessionLocal()
            try:
                second_result["res"] = delete_roster_entry(db2, entry_id, changed_by="worker_2")
            except Exception as exc:  # noqa: BLE001
                second_result["exc"] = exc
            finally:
                db2.close()

        t2 = threading.Thread(target=second_deleter, daemon=True)
        t2.start()

        db1 = SessionLocal()
        try:
            real_delete_row = db1.execute(
                text(
                    "SELECT entry_id FROM roster_entries WHERE entry_id = :eid FOR UPDATE"
                ),
                {"eid": entry_id},
            ).first()
            self.assertIsNotNone(real_delete_row)
            # Signal worker_2 to attempt delete_roster_entry while db1 holds the row lock,
            # giving worker_2 a brief moment to block on FOR UPDATE OF re before db1 deletes & commits.
            lock_acquired.set()
            threading.Event().wait(0.25)

            res1 = delete_roster_entry(db1, entry_id, changed_by="worker_1")
            db1.commit()
            self.assertEqual(res1["entry_id"], entry_id)
        finally:
            db1.close()

        t2.join(timeout=5)
        self.assertFalse(t2.is_alive())
        try:
            self.assertIn("exc", second_result)
            self.assertIsInstance(second_result["exc"], RosterEntryNotFoundError)

            verify_db = SessionLocal()
            try:
                audit_count = verify_db.execute(
                    text(
                        "SELECT COUNT(*) FROM roster_entry_audit "
                        "WHERE roster_id = :rid AND change_action = 'DELETE' AND entry_id IS NULL"
                    ),
                    {"rid": roster_id},
                ).scalar_one()
                self.assertEqual(audit_count, 1)
            finally:
                verify_db.close()
        finally:
            cleanup_db = SessionLocal()
            try:
                if roster_id is not None:
                    cleanup_db.execute(
                        text("DELETE FROM roster_entry_audit WHERE roster_id = :rid"),
                        {"rid": roster_id},
                    )
                    cleanup_db.execute(
                        text("DELETE FROM roster_entries WHERE roster_id = :rid"),
                        {"rid": roster_id},
                    )
                    cleanup_db.execute(
                        text("DELETE FROM rosters WHERE roster_id = :rid"),
                        {"rid": roster_id},
                    )
                if assign_id is not None:
                    cleanup_db.execute(
                        text("DELETE FROM employee_assignments WHERE assignment_id = :aid"),
                        {"aid": assign_id},
                    )
                if emp_id is not None:
                    cleanup_db.execute(
                        text("DELETE FROM employees WHERE employee_id = :eid"),
                        {"eid": emp_id},
                    )
                if proc_id is not None:
                    cleanup_db.execute(
                        text("DELETE FROM processes WHERE process_id = :pid"),
                        {"pid": proc_id},
                    )
                if brand_id is not None:
                    cleanup_db.execute(
                        text("DELETE FROM brands WHERE brand_id = :bid"),
                        {"bid": brand_id},
                    )
                cleanup_db.commit()
            finally:
                cleanup_db.close()


if __name__ == "__main__":
    unittest.main()
