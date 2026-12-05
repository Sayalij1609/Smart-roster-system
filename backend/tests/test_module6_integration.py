import asyncio
from datetime import date, time
import json
import os
from pathlib import Path
import sys
import threading
import time as time_mod
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import SessionLocal, engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.roster_service import create_roster_entry  # noqa: E402


def _asgi_request(
    method: str,
    path: str,
    *,
    params: dict[str, object] | None = None,
    body_dict: dict[str, object] | None = None,
) -> tuple[int, dict]:
    """Invoke a FastAPI ASGI route in-process without requiring httpx."""
    query_str = urlencode(params or {}, doseq=True)
    raw_body = json.dumps(body_dict).encode("utf-8") if body_dict is not None else b""
    headers: list[tuple[bytes, bytes]] = []
    if body_dict is not None:
        headers.extend(
            [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(raw_body)).encode("ascii")),
            ]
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
            "query_string": query_str.encode("ascii"),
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
        status = next(
            m["status"] for m in messages if m["type"] == "http.response.start"
        )
        body = b"".join(
            m.get("body", b"") for m in messages if m["type"] == "http.response.body"
        )
        return status, json.loads(body.decode("utf-8"))

    return asyncio.run(_call())


class Module6EndToEndApiLifecycleTests(unittest.TestCase):
    """
    Phase 5C Task 1 & Task 6 integration tests using real independent PostgreSQL
    connections per HTTP request (no test transaction wrapper), plus isolated cleanup
    and advisory-lock / developer-data integrity verification.
    """

    def _setup_committed_fixture(self) -> dict[str, int]:
        db = SessionLocal()
        try:
            brand_id = db.execute(
                text(
                    "INSERT INTO brands (brand_code, brand_name, status) "
                    "VALUES ('BR_E2E_5C', 'E2E Phase 5C Brand', 'Active') RETURNING brand_id"
                )
            ).scalar_one()
            proc_id = db.execute(
                text(
                    "INSERT INTO processes (brand_id, process_code, process_name, status) "
                    "VALUES (:bid, 'PE2E_5C', 'E2E Phase 5C Proc', 'Active') RETURNING process_id"
                ),
                {"bid": brand_id},
            ).scalar_one()
            rule_id = db.execute(
                text(
                    "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                    "VALUES (:pid, 'Weekly', DATE '2027-01-01') RETURNING rule_id"
                ),
                {"pid": proc_id},
            ).scalar_one()
            for dow in range(7):
                db.execute(
                    text(
                        "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                        "VALUES (:rid, :dow, TRUE, 1)"
                    ),
                    {"rid": rule_id, "dow": dow},
                )

            emp_id = db.execute(
                text(
                    "INSERT INTO employees (employee_code, full_name, email, status) "
                    "VALUES ('EE2E_5C', 'E2E Lifecycle Employee', 'ee2e5c@example.com', 'Active') RETURNING employee_id"
                )
            ).scalar_one()
            for dow in range(7):
                db.execute(
                    text(
                        "INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from) "
                        "VALUES (:eid, :dow, 'Available', DATE '2027-01-01')"
                    ),
                    {"eid": emp_id, "dow": dow},
                )

            assign_id = db.execute(
                text(
                    "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                    "VALUES (:eid, :bid, :pid, DATE '2027-01-01', NULL, 'Active') RETURNING assignment_id"
                ),
                {"eid": emp_id, "bid": brand_id, "pid": proc_id},
            ).scalar_one()

            next_version = db.execute(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM rosters WHERE month = 12 AND year = 2029"
                )
            ).scalar_one()
            roster_id = db.execute(
                text(
                    "INSERT INTO rosters (month, year, version, status, created_by) "
                    "VALUES (12, 2029, :v, 'Draft', 'e2e_5c_test') RETURNING roster_id"
                ),
                {"v": int(next_version)},
            ).scalar_one()
            db.commit()

            return {
                "brand_id": int(brand_id),
                "proc_id": int(proc_id),
                "rule_id": int(rule_id),
                "emp_id": int(emp_id),
                "assign_id": int(assign_id),
                "roster_id": int(roster_id),
            }
        finally:
            db.close()

    def _cleanup_committed_fixture(self, ids: dict[str, int] | None) -> None:
        app.dependency_overrides.clear()
        if not ids:
            return
        db = SessionLocal()
        try:
            db.execute(
                text("DELETE FROM roster_entry_audit WHERE roster_id = :rid"),
                {"rid": ids["roster_id"]},
            )
            db.execute(
                text("DELETE FROM roster_entries WHERE roster_id = :rid"),
                {"rid": ids["roster_id"]},
            )
            db.execute(
                text("DELETE FROM rosters WHERE roster_id = :rid"),
                {"rid": ids["roster_id"]},
            )
            db.execute(
                text("DELETE FROM employee_assignments WHERE assignment_id = :aid"),
                {"aid": ids["assign_id"]},
            )
            db.execute(
                text("DELETE FROM leaves WHERE employee_id = :eid"),
                {"eid": ids["emp_id"]},
            )
            db.execute(
                text("DELETE FROM employee_availability WHERE employee_id = :eid"),
                {"eid": ids["emp_id"]},
            )
            db.execute(
                text("DELETE FROM employees WHERE employee_id = :eid"),
                {"eid": ids["emp_id"]},
            )
            db.execute(
                text("DELETE FROM process_day_rules WHERE rule_id = :rid"),
                {"rid": ids["rule_id"]},
            )
            db.execute(
                text("DELETE FROM process_rules WHERE rule_id = :rid"),
                {"rid": ids["rule_id"]},
            )
            db.execute(
                text("DELETE FROM processes WHERE process_id = :pid"),
                {"pid": ids["proc_id"]},
            )
            db.execute(
                text("DELETE FROM brands WHERE brand_id = :bid"),
                {"bid": ids["brand_id"]},
            )
            db.commit()
        finally:
            db.close()

    def test_01_complete_crud_and_audit_lifecycle_via_real_http_requests(self) -> None:
        # Snapshot seeded baseline before running committed HTTP lifecycle requests
        snap_db = SessionLocal()
        try:
            seeded_rosters_before = (
                snap_db.execute(
                    text("SELECT roster_id, status FROM rosters WHERE roster_id = 1")
                )
                .mappings()
                .all()
            )
            seeded_procs_before = (
                snap_db.execute(
                    text(
                        "SELECT process_id, status FROM processes "
                        "WHERE process_id <= 6 ORDER BY process_id"
                    )
                )
                .mappings()
                .all()
            )
        finally:
            snap_db.close()

        ids = self._setup_committed_fixture()
        try:
            app.dependency_overrides[get_db] = get_db
            roster_id = ids["roster_id"]
            emp_id = ids["emp_id"]
            assign_id = ids["assign_id"]

            # 1. POST a new roster entry
            s_post, p_post = _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": emp_id,
                    "assignment_id": assign_id,
                    "roster_date": "2029-12-03",
                    "schedule_status": "Working",
                    "shift_start": "09:00:00",
                    "shift_end": "17:00:00",
                    "changed_by": "e2e_creator",
                },
            )
            self.assertEqual(s_post, 201)
            entry_id = int(p_post["entry_id"])
            self.assertEqual(p_post["change_action"], "CREATE")
            self.assertEqual(p_post["shift_start"], "09:00:00")
            self.assertEqual(p_post["shift_end"], "17:00:00")
            self.assertTrue(p_post["is_manual_change"])

            # 2. GET roster entries and verify the created entry across a fresh connection
            s_get1, p_get1 = _asgi_request(
                "GET",
                "/api/roster/entries",
                params={"roster_id": roster_id},
            )
            self.assertEqual(s_get1, 200)
            self.assertEqual(p_get1["total_count"], 1)
            self.assertEqual(len(p_get1["entries"]), 1)
            got1 = p_get1["entries"][0]
            self.assertEqual(got1["entry_id"], entry_id)
            self.assertEqual(got1["roster_date"], "2029-12-03")
            self.assertEqual(got1["schedule_status"], "Working")
            self.assertEqual(got1["shift_start"], "09:00:00")
            self.assertEqual(got1["shift_end"], "17:00:00")
            self.assertEqual(got1["employee"]["full_name"], "E2E Lifecycle Employee")
            self.assertEqual(got1["process"]["process_name"], "E2E Phase 5C Proc")
            self.assertEqual(got1["brand"]["brand_name"], "E2E Phase 5C Brand")

            # 3. PATCH the entry (partial update changing shift_start and clearing shift_end)
            s_patch, p_patch = _asgi_request(
                "PATCH",
                f"/api/roster/entries/{entry_id}",
                body_dict={
                    "shift_start": "10:30:00",
                    "shift_end": None,
                    "changed_by": "e2e_updater",
                },
            )
            self.assertEqual(s_patch, 200)
            self.assertEqual(p_patch["entry_id"], entry_id)
            self.assertEqual(p_patch["change_action"], "UPDATE")
            self.assertEqual(p_patch["shift_start"], "10:30:00")
            self.assertIsNone(p_patch["shift_end"])

            # 4. GET again and verify updated values
            s_get2, p_get2 = _asgi_request(
                "GET",
                "/api/roster/entries",
                params={"roster_id": roster_id},
            )
            self.assertEqual(s_get2, 200)
            self.assertEqual(p_get2["total_count"], 1)
            got2 = p_get2["entries"][0]
            self.assertEqual(got2["entry_id"], entry_id)
            self.assertEqual(got2["shift_start"], "10:30:00")
            self.assertIsNone(got2["shift_end"])
            self.assertEqual(got2["schedule_status"], "Working")

            # 5. DELETE the entry
            s_del, p_del = _asgi_request(
                "DELETE",
                f"/api/roster/entries/{entry_id}",
                params={"changed_by": "e2e_deleter"},
            )
            self.assertEqual(s_del, 200)
            self.assertEqual(p_del["entry_id"], entry_id)
            self.assertEqual(p_del["change_action"], "DELETE")
            self.assertEqual(p_del["changed_by"], "e2e_deleter")

            # 6. GET again and verify the entry is absent
            s_get3, p_get3 = _asgi_request(
                "GET",
                "/api/roster/entries",
                params={"roster_id": roster_id},
            )
            self.assertEqual(s_get3, 200)
            self.assertEqual(p_get3["total_count"], 0)
            self.assertEqual(p_get3["entries"], [])

            # Verify full audit lifecycle directly in PostgreSQL + zero leaked advisory locks
            check_db = SessionLocal()
            try:
                audits = (
                    check_db.execute(
                        text(
                            "SELECT audit_id, roster_id, entry_id, change_action, "
                            "old_values, new_values, changed_by, changed_at "
                            "FROM roster_entry_audit "
                            "WHERE roster_id = :rid "
                            "ORDER BY audit_id ASC"
                        ),
                        {"rid": roster_id},
                    )
                    .mappings()
                    .all()
                )
                self.assertEqual(
                    [a["change_action"] for a in audits],
                    ["CREATE", "UPDATE", "DELETE"],
                )
                self.assertEqual(
                    [a["changed_by"] for a in audits],
                    ["e2e_creator", "e2e_updater", "e2e_deleter"],
                )

                create_audit, update_audit, delete_audit = audits
                # ON DELETE SET NULL clears FK entry_id on all remaining audit rows
                for audit in audits:
                    self.assertIsNone(audit["entry_id"])
                    self.assertEqual(int(audit["roster_id"]), roster_id)
                    self.assertIsNotNone(audit["changed_at"])

                # CREATE snapshot checks
                self.assertIsNone(create_audit["old_values"])
                self.assertIsNotNone(create_audit["new_values"])
                self.assertEqual(create_audit["new_values"]["entry_id"], entry_id)
                self.assertEqual(create_audit["new_values"]["shift_start"], "09:00:00")
                self.assertEqual(create_audit["new_values"]["shift_end"], "17:00:00")
                self.assertTrue(create_audit["new_values"]["is_manual_change"])

                # UPDATE snapshot checks
                self.assertEqual(update_audit["old_values"], create_audit["new_values"])
                self.assertEqual(update_audit["new_values"]["entry_id"], entry_id)
                self.assertEqual(update_audit["new_values"]["shift_start"], "10:30:00")
                self.assertIsNone(update_audit["new_values"]["shift_end"])

                # DELETE snapshot checks (last snapshot preserved in old_values, new_values=NULL)
                self.assertEqual(delete_audit["old_values"], update_audit["new_values"])
                self.assertIsNone(delete_audit["new_values"])
                self.assertEqual(delete_audit["old_values"]["entry_id"], entry_id)

                advisory_locks = check_db.execute(
                    text("SELECT COUNT(*) FROM pg_locks WHERE locktype = 'advisory'")
                ).scalar_one()
                self.assertEqual(advisory_locks, 0)
            finally:
                check_db.close()
        finally:
            self._cleanup_committed_fixture(ids)

        # Verify guaranteed cleanup left zero test rows and zero impact on seeded data
        verify_clean_db = SessionLocal()
        try:
            self.assertEqual(
                verify_clean_db.execute(
                    text("SELECT COUNT(*) FROM rosters WHERE roster_id = :rid"),
                    {"rid": ids["roster_id"]},
                ).scalar_one(),
                0,
            )
            self.assertEqual(
                verify_clean_db.execute(
                    text("SELECT COUNT(*) FROM roster_entries WHERE roster_id = :rid"),
                    {"rid": ids["roster_id"]},
                ).scalar_one(),
                0,
            )
            self.assertEqual(
                verify_clean_db.execute(
                    text("SELECT COUNT(*) FROM roster_entry_audit WHERE roster_id = :rid"),
                    {"rid": ids["roster_id"]},
                ).scalar_one(),
                0,
            )
            self.assertEqual(
                verify_clean_db.execute(
                    text("SELECT COUNT(*) FROM pg_locks WHERE locktype = 'advisory'")
                ).scalar_one(),
                0,
            )
            self.assertEqual(
                verify_clean_db.execute(
                    text("SELECT roster_id, status FROM rosters WHERE roster_id = 1")
                )
                .mappings()
                .all(),
                seeded_rosters_before,
            )
            self.assertEqual(
                verify_clean_db.execute(
                    text(
                        "SELECT process_id, status FROM processes "
                        "WHERE process_id <= 6 ORDER BY process_id"
                    )
                )
                .mappings()
                .all(),
                seeded_procs_before,
            )
        finally:
            verify_clean_db.close()

    def test_02_concurrent_duplicate_post_returns_http_409_and_cleans_up(self) -> None:
        # Task 5 + Task 6: Real PostgreSQL concurrent duplicate POST -> HTTP 409, zero partial rows or locks
        ids = self._setup_committed_fixture()
        try:
            leave_dt = date(2029, 12, 4)
            prep_db = SessionLocal()
            try:
                prep_db.execute(
                    text(
                        "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                        "VALUES (:eid, :dt, :dt, 'Sick', 'Approved')"
                    ),
                    {"eid": ids["emp_id"], "dt": leave_dt},
                )
                prep_db.commit()
            finally:
                prep_db.close()

            app.dependency_overrides[get_db] = get_db

            db_a = SessionLocal()
            db_a.begin()
            b_started = threading.Event()
            b_result: dict[str, object] = {}

            try:
                res_a = create_roster_entry(
                    db_a,
                    roster_id=ids["roster_id"],
                    employee_id=ids["emp_id"],
                    assignment_id=ids["assign_id"],
                    roster_date="2029-12-04",
                    schedule_status="Leave",
                    changed_by="dup_e2e_a",
                )
                self.assertEqual(res_a["schedule_status"], "Leave")

                def run_dup_post() -> None:
                    try:
                        b_started.set()
                        t0 = time_mod.monotonic()
                        status_code, payload = _asgi_request(
                            "POST",
                            "/api/roster/entries",
                            body_dict={
                                "roster_id": ids["roster_id"],
                                "employee_id": ids["emp_id"],
                                "assignment_id": ids["assign_id"],
                                "roster_date": "2029-12-04",
                                "schedule_status": "Leave",
                                "changed_by": "dup_e2e_b",
                            },
                        )
                        b_result["status"] = status_code
                        b_result["payload"] = payload
                        b_result["elapsed"] = time_mod.monotonic() - t0
                    except Exception as exc:  # noqa: BLE001
                        b_result["exc"] = exc

                t_b = threading.Thread(target=run_dup_post, daemon=True)
                t_b.start()
                self.assertTrue(b_started.wait(timeout=5))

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
            self.assertEqual(b_result["status"], 409)
            self.assertIn("already has an entry", str(b_result["payload"]["detail"]))
        finally:
            self._cleanup_committed_fixture(ids)


class Module6CrossModuleIntegrationTests(unittest.TestCase):
    """
    Phase 5C Tasks 2–6: End-to-end HTTP API integration across Module 4 (Monthly Preview),
    Module 5 (Daily & Monthly Validation), and Module 6 (Manual Roster Entries)
    inside an isolated PostgreSQL savepoint-backed test transaction.
    """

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

        # Isolate active processes/rosters inside the rolled-back transaction so
        # seeded developer rows never distort Module 4 / Module 5 staffing checks.
        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_5C_INT', 'Integration Brand 5C', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

        # Primary operational Mon-Fri process (requires 1 staff Mon-Fri; closed Sat/Sun)
        self.proc1_id = self._create_process(
            "P5C_1",
            "Integration Queue 1",
            weekday_staff={
                0: (False, 0),
                1: (True, 1),
                2: (True, 1),
                3: (True, 1),
                4: (True, 1),
                5: (True, 1),
                6: (False, 0),
            },
        )
        # Secondary Monday/Tuesday process for cross-process Working conflict regression
        self.proc2_id = self._create_process(
            "P5C_2",
            "Integration Queue 2",
            weekday_staff={1: (True, 1), 2: (True, 1)},
        )

        self.emp1_id = self._create_employee("E5C_1", "Alice Integration", available_days=[1, 2, 3, 4, 5])
        self.emp2_id = self._create_employee("E5C_2", "Bob Integration", available_days=[1, 2, 3, 4, 5])
        self.assign1_p1 = self._assign(self.emp1_id, self.proc1_id)
        self.assign1_p2 = self._assign(self.emp1_id, self.proc2_id)
        self.assign2_p1 = self._assign(self.emp2_id, self.proc1_id)

        self.draft_roster_id = self._create_roster(month=5, year=2028, status="Draft")

        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def _create_roster(self, *, month: int = 5, year: int = 2028, status: str = "Draft") -> int:
        next_version = self.db.execute(
            text(
                "SELECT COALESCE(MAX(version), 0) + 1 "
                "FROM rosters WHERE month = :m AND year = :y"
            ),
            {"m": month, "y": year},
        ).scalar_one()
        return int(
            self.db.execute(
                text(
                    "INSERT INTO rosters (month, year, version, status, created_by) "
                    "VALUES (:m, :y, :v, :s, 'integration_5c') RETURNING roster_id"
                ),
                {"m": month, "y": year, "v": int(next_version), "s": status},
            ).scalar_one()
        )

    def _create_process(
        self,
        code: str,
        name: str,
        *,
        weekday_staff: dict[int, tuple[bool, int]] | None = None,
        status: str = "Active",
    ) -> int:
        proc_id = int(
            self.db.execute(
                text(
                    "INSERT INTO processes (brand_id, process_code, process_name, status) "
                    "VALUES (:bid, :code, :name, :status) RETURNING process_id"
                ),
                {"bid": self.brand_id, "code": code, "name": name, "status": status},
            ).scalar_one()
        )
        if weekday_staff is not None:
            rule_id = int(
                self.db.execute(
                    text(
                        "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                        "VALUES (:pid, 'Weekly', DATE '2027-01-01') RETURNING rule_id"
                    ),
                    {"pid": proc_id},
                ).scalar_one()
            )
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
        emp_id = int(
            self.db.execute(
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
        )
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
        return int(
            self.db.execute(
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
        )

    def _snapshot_table(self, sql: str, params: dict[str, object]) -> list[dict]:
        return [dict(row) for row in self.db.execute(text(sql), params).mappings().all()]

    def test_03_module5_daily_validation_blocks_delete_with_409_then_patch_fixes_and_revalidates(self) -> None:
        # Task 2: Daily validation + DELETE 409 protection + PATCH correction + revalidation + immutable history
        # Temporarily deactivate proc2 so daily check on proc1 evaluates cleanly to Passed after fix
        self.db.execute(
            text("UPDATE processes SET status = 'Inactive' WHERE process_id = :pid"),
            {"pid": self.proc2_id},
        )
        roster_id = self.draft_roster_id
        target_date = "2028-05-01"  # Monday

        # Create Working entry for emp1 on proc1 and covering Working entry or fix via PATCH;
        # Using emp1 on proc1 + emp2 covering proc1? Or keep only emp1 -> fixing to Leave yields Passed with Warnings (or add emp2 to get Passed).
        # Let's include emp2 Working on proc1 as well so fixing emp1 -> Leave yields clean Passed (0 errors, 0 warnings).
        s_emp2, _ = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_id,
                "employee_id": self.emp2_id,
                "assignment_id": self.assign2_p1,
                "roster_date": target_date,
                "schedule_status": "Working",
                "changed_by": "seed_cover",
            },
        )
        self.assertEqual(s_emp2, 201)

        s_emp1, p_emp1 = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_id,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_p1,
                "roster_date": target_date,
                "schedule_status": "Working",
                "shift_start": "09:00:00",
                "shift_end": "17:00:00",
                "changed_by": "sched_init",
            },
        )
        self.assertEqual(s_emp1, 201)
        emp1_entry_id = int(p_emp1["entry_id"])

        # Controlled fixture event: an Approved leave is later approved for emp1 on 2028-05-01,
        # making the previously created Working entry violate Approved Leave rules.
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-05-01', DATE '2028-05-01', 'Casual', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )

        # 3 & 4. Run daily validation via API -> Failed with conflict referencing emp1_entry_id
        s_val1, p_val1 = _asgi_request(
            "POST",
            "/api/roster/validate-daily",
            params={"roster_id": roster_id, "roster_date": target_date, "validated_by": "val_1"},
        )
        self.assertEqual(s_val1, 200)
        val1_id = int(p_val1["validation_id"])
        self.assertEqual(p_val1["validation_status"], "Failed")
        self.assertEqual(p_val1["error_count"], 1)
        self.assertEqual(p_val1["invalid_entries"], 1)
        referenced_conflicts = [
            c for c in p_val1["conflicts"] if c["roster_entry_id"] == emp1_entry_id
        ]
        self.assertEqual(len(referenced_conflicts), 1)
        self.assertEqual(referenced_conflicts[0]["conflict_type"], "APPROVED_LEAVE_VIOLATION")

        val1_run_snapshot = self._snapshot_table(
            "SELECT * FROM roster_validation_runs WHERE validation_id = :vid",
            {"vid": val1_id},
        )
        val1_conflicts_snapshot = self._snapshot_table(
            "SELECT * FROM roster_conflicts WHERE validation_id = :vid ORDER BY conflict_id",
            {"vid": val1_id},
        )

        # 5 & 6. Attempt DELETE on the conflict-referenced entry -> must return HTTP 409 Conflict
        s_del_409, p_del_409 = _asgi_request(
            "DELETE",
            f"/api/roster/entries/{emp1_entry_id}",
            params={"changed_by": "blocked_deleter"},
        )
        self.assertEqual(s_del_409, 409)
        self.assertIn("conflict", p_del_409["detail"].lower())

        # 7. PATCH entry to correct the violation via API (Working -> Leave matching Approved Leave)
        s_fix, p_fix = _asgi_request(
            "PATCH",
            f"/api/roster/entries/{emp1_entry_id}",
            body_dict={
                "schedule_status": "Leave",
                "shift_start": None,
                "shift_end": None,
                "changed_by": "val_fixer",
            },
        )
        self.assertEqual(s_fix, 200)
        self.assertEqual(p_fix["schedule_status"], "Leave")
        self.assertIsNone(p_fix["shift_start"])

        # 8 & 9. Run daily validation again -> new run reflects corrected Passed state
        s_val2, p_val2 = _asgi_request(
            "POST",
            "/api/roster/validate-daily",
            params={"roster_id": roster_id, "roster_date": target_date, "validated_by": "val_2"},
        )
        self.assertEqual(s_val2, 200)
        val2_id = int(p_val2["validation_id"])
        self.assertGreater(val2_id, val1_id)
        self.assertEqual(p_val2["validation_status"], "Passed")
        self.assertEqual(p_val2["error_count"], 0)
        self.assertEqual(p_val2["warning_count"], 0)
        self.assertEqual(p_val2["valid_entries"], 2)

        # 10. Previous Failed validation run and its conflicts remain completely unchanged
        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_validation_runs WHERE validation_id = :vid",
                {"vid": val1_id},
            ),
            val1_run_snapshot,
        )
        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_conflicts WHERE validation_id = :vid ORDER BY conflict_id",
                {"vid": val1_id},
            ),
            val1_conflicts_snapshot,
        )

    def test_04_module5_monthly_validation_and_history_preservation(self) -> None:
        # Task 2 Monthly part & Task 4 validation history / audit invariance checks
        roster_id = self.draft_roster_id
        self.db.execute(
            text("UPDATE processes SET status = 'Inactive' WHERE process_id = :pid"),
            {"pid": self.proc2_id},
        )

        # Schedule emp1 on 2028-05-01 and emp2 on 2028-05-02, then approve leave on 2028-05-01
        s1, p1 = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_id,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_p1,
                "roster_date": "2028-05-01",
                "schedule_status": "Working",
                "changed_by": "mval_seed",
            },
        )
        self.assertEqual(s1, 201)
        bad_entry_id = int(p1["entry_id"])

        s2, p2 = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_id,
                "employee_id": self.emp2_id,
                "assignment_id": self.assign2_p1,
                "roster_date": "2028-05-02",
                "schedule_status": "Working",
                "changed_by": "mval_seed",
            },
        )
        self.assertEqual(s2, 201)
        del_target_id = int(p2["entry_id"])

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-05-01', DATE '2028-05-01', 'Annual', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )

        audits_before_mval = self._snapshot_table(
            "SELECT * FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id",
            {"rid": roster_id},
        )

        # Run Monthly Validation #1 via API
        s_mval1, p_mval1 = _asgi_request(
            "POST",
            "/api/roster/validate-monthly",
            params={"roster_id": roster_id, "validated_by": "mval_run1"},
        )
        self.assertEqual(s_mval1, 200)
        mval1_id = int(p_mval1["validation_id"])
        self.assertEqual(p_mval1["validation_scope"], "MONTHLY")
        self.assertIsNone(p_mval1["validation_date"])
        self.assertEqual(p_mval1["total_days"], 31)
        self.assertEqual(len(p_mval1["daily_summary"]), 31)
        self.assertEqual(p_mval1["validation_status"], "Failed")
        self.assertEqual(p_mval1["error_count"], 1)

        err_conflicts1 = [c for c in p_mval1["conflicts"] if c["severity"] == "Error"]
        self.assertEqual(len(err_conflicts1), 1)
        self.assertEqual(err_conflicts1[0]["conflict_date"], "2028-05-01")
        self.assertEqual(err_conflicts1[0]["conflict_type"], "APPROVED_LEAVE_VIOLATION")

        # Verify all conflicts lie strictly inside May 2028
        for c in p_mval1["conflicts"]:
            self.assertTrue(c["conflict_date"].startswith("2028-05-"))

        # Validation must NOT alter roster_entry_audit
        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id",
                {"rid": roster_id},
            ),
            audits_before_mval,
        )

        runs_after_mval1 = self._snapshot_table(
            "SELECT * FROM roster_validation_runs WHERE roster_id = :rid ORDER BY validation_id",
            {"rid": roster_id},
        )
        conflicts_after_mval1 = self._snapshot_table(
            "SELECT * FROM roster_conflicts WHERE validation_id = :vid ORDER BY conflict_id",
            {"vid": mval1_id},
        )
        self.assertEqual(len(runs_after_mval1), 1)

        # Task 4: CREATE, PATCH, and DELETE (for unreferenced entry) do NOT auto-trigger validation
        # and do NOT modify existing runs or conflicts.
        with (
            patch(
                "app.services.roster_service.validate_daily_roster",
                side_effect=AssertionError("Manual edits must not trigger daily validation"),
            ),
            patch(
                "app.services.roster_service.validate_monthly_roster",
                side_effect=AssertionError("Manual edits must not trigger monthly validation"),
            ),
        ):
            # CREATE
            s_cre, _ = _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp2_id,
                    "assignment_id": self.assign2_p1,
                    "roster_date": "2028-05-03",
                    "schedule_status": "Working",
                    "changed_by": "manual_create",
                },
            )
            self.assertEqual(s_cre, 201)

            # PATCH fix bad_entry_id (2028-05-01 Working -> Leave)
            s_upd, _ = _asgi_request(
                "PATCH",
                f"/api/roster/entries/{bad_entry_id}",
                body_dict={"schedule_status": "Leave", "changed_by": "manual_patch"},
            )
            self.assertEqual(s_upd, 200)

            # DELETE unreferenced del_target_id on 2028-05-02
            s_del, _ = _asgi_request(
                "DELETE",
                f"/api/roster/entries/{del_target_id}",
                params={"changed_by": "manual_delete"},
            )
            self.assertEqual(s_del, 200)

        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_validation_runs WHERE roster_id = :rid ORDER BY validation_id",
                {"rid": roster_id},
            ),
            runs_after_mval1,
        )
        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_conflicts WHERE validation_id = :vid ORDER BY conflict_id",
                {"vid": mval1_id},
            ),
            conflicts_after_mval1,
        )

        audits_before_mval2 = self._snapshot_table(
            "SELECT * FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id",
            {"rid": roster_id},
        )
        self.assertEqual(len(audits_before_mval2), 5)
        self.assertEqual(
            [a["change_action"] for a in audits_before_mval2],
            ["CREATE", "CREATE", "CREATE", "UPDATE", "DELETE"],
        )

    def test_04b_monthly_revalidation_creates_new_run_preserves_old_and_audits(self) -> None:
        # Companion check for monthly revalidation after fix
        roster_id = self.draft_roster_id
        self.db.execute(
            text("UPDATE processes SET status = 'Inactive' WHERE process_id = :pid"),
            {"pid": self.proc2_id},
        )
        s1, p1 = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_id,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_p1,
                "roster_date": "2028-05-01",
                "schedule_status": "Working",
            },
        )
        self.assertEqual(s1, 201)
        entry_id = int(p1["entry_id"])

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-05-01', DATE '2028-05-01', 'Sick', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        s_v1, p_v1 = _asgi_request(
            "POST",
            "/api/roster/validate-monthly",
            params={"roster_id": roster_id, "validated_by": "mval_old"},
        )
        self.assertEqual(s_v1, 200)
        v1_id = int(p_v1["validation_id"])
        v1_run_before = self._snapshot_table(
            "SELECT * FROM roster_validation_runs WHERE validation_id = :vid",
            {"vid": v1_id},
        )
        v1_conflicts_before = self._snapshot_table(
            "SELECT * FROM roster_conflicts WHERE validation_id = :vid ORDER BY conflict_id",
            {"vid": v1_id},
        )

        # Fix violation via PATCH
        s_patch, _ = _asgi_request(
            "PATCH",
            f"/api/roster/entries/{entry_id}",
            body_dict={"schedule_status": "Leave"},
        )
        self.assertEqual(s_patch, 200)

        audits_before_v2 = self._snapshot_table(
            "SELECT * FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id",
            {"rid": roster_id},
        )

        # Re-run Monthly Validation #2 -> new validation_id, zero errors, old run & audits preserved
        s_v2, p_v2 = _asgi_request(
            "POST",
            "/api/roster/validate-monthly",
            params={"roster_id": roster_id, "validated_by": "mval_new"},
        )
        self.assertEqual(s_v2, 200)
        v2_id = int(p_v2["validation_id"])
        self.assertGreater(v2_id, v1_id)
        self.assertEqual(p_v2["error_count"], 0)
        self.assertIn(p_v2["validation_status"], ("Passed", "Passed with Warnings"))

        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_validation_runs WHERE validation_id = :vid",
                {"vid": v1_id},
            ),
            v1_run_before,
        )
        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_conflicts WHERE validation_id = :vid ORDER BY conflict_id",
                {"vid": v1_id},
            ),
            v1_conflicts_before,
        )
        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id",
                {"rid": roster_id},
            ),
            audits_before_v2,
        )

    def test_05_module4_monthly_preview_vs_manual_entry_option_a_integration(self) -> None:
        # Task 3: Module 4 monthly preview integration with Module 6 manual entries
        roster_may = self.draft_roster_id
        roster_apr = self._create_roster(month=4, year=2028, status="Draft")

        entries_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()

        # 1. Empty Draft roster -> monthly preview returns 200 and writes zero DB rows
        s_prev1, p_prev1 = _asgi_request(
            "GET",
            "/api/roster/monthly-preview",
            params={"month": 5, "year": 2028, "roster_id": roster_may},
        )
        self.assertEqual(s_prev1, 200)
        self.assertEqual(p_prev1["roster_id"], roster_may)
        self.assertEqual(p_prev1["total_days"], 31)
        self.assertGreater(p_prev1["total_assigned_staff"], 0)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)

        # 2. Manually add one entry to May roster -> monthly preview rejects with 409 (Option A)
        s_post, p_post = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_may,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_p1,
                "roster_date": "2028-05-01",
                "schedule_status": "Working",
            },
        )
        self.assertEqual(s_post, 201)
        created_entry_id = int(p_post["entry_id"])

        s_prev_populated, p_prev_populated = _asgi_request(
            "GET",
            "/api/roster/monthly-preview",
            params={"month": 5, "year": 2028, "roster_id": roster_may},
        )
        self.assertEqual(s_prev_populated, 409)
        self.assertIn("already contains existing roster entries", p_prev_populated["detail"])

        # 3. Another empty Draft roster (April 2028) still generates a read-only preview cleanly
        entries_mid = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()
        audits_mid = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()
        s_prev_apr, p_prev_apr = _asgi_request(
            "GET",
            "/api/roster/monthly-preview",
            params={"month": 4, "year": 2028, "roster_id": roster_apr},
        )
        self.assertEqual(s_prev_apr, 200)
        self.assertEqual(p_prev_apr["roster_id"], roster_apr)
        self.assertEqual(p_prev_apr["total_days"], 30)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_mid)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_mid)

        # 4. Delete the manual entry from May roster -> preview works again while audit history stays untouched
        s_del, _ = _asgi_request(
            "DELETE",
            f"/api/roster/entries/{created_entry_id}",
            params={"changed_by": "clear_for_preview"},
        )
        self.assertEqual(s_del, 200)
        audits_after_del = self._snapshot_table(
            "SELECT * FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id",
            {"rid": roster_may},
        )
        self.assertEqual([a["change_action"] for a in audits_after_del], ["CREATE", "DELETE"])

        s_prev_after_del, _ = _asgi_request(
            "GET",
            "/api/roster/monthly-preview",
            params={"month": 5, "year": 2028, "roster_id": roster_may},
        )
        self.assertEqual(s_prev_after_del, 200)
        self.assertEqual(
            self._snapshot_table(
                "SELECT * FROM roster_entry_audit WHERE roster_id = :rid ORDER BY audit_id",
                {"rid": roster_may},
            ),
            audits_after_del,
        )

    def test_06_cross_module_business_rules_regression_via_api(self) -> None:
        # Task 5: Cross-module business-rule regression via POST, PATCH, DELETE, GET
        roster_id = self.draft_roster_id
        pub_roster = self._create_roster(month=6, year=2028, status="Published")
        fin_roster = self._create_roster(month=7, year=2028, status="Finalised")
        arch_roster = self._create_roster(month=8, year=2028, status="Archived")

        # Seed 1 entry into each non-Draft roster directly to verify GET readable vs mutations rejected
        pub_eid = int(
            self.db.execute(
                text(
                    "INSERT INTO roster_entries (roster_id, employee_id, assignment_id, roster_date, schedule_status, is_manual_change) "
                    "VALUES (:rid, :eid, :aid, DATE '2028-06-05', 'Working', FALSE) RETURNING entry_id"
                ),
                {"rid": pub_roster, "eid": self.emp1_id, "aid": self.assign1_p1},
            ).scalar_one()
        )
        fin_eid = int(
            self.db.execute(
                text(
                    "INSERT INTO roster_entries (roster_id, employee_id, assignment_id, roster_date, schedule_status, is_manual_change) "
                    "VALUES (:rid, :eid, :aid, DATE '2028-07-03', 'Working', FALSE) RETURNING entry_id"
                ),
                {"rid": fin_roster, "eid": self.emp1_id, "aid": self.assign1_p1},
            ).scalar_one()
        )
        arch_eid = int(
            self.db.execute(
                text(
                    "INSERT INTO roster_entries (roster_id, employee_id, assignment_id, roster_date, schedule_status, is_manual_change) "
                    "VALUES (:rid, :eid, :aid, DATE '2028-08-07', 'Working', FALSE) RETURNING entry_id"
                ),
                {"rid": arch_roster, "eid": self.emp1_id, "aid": self.assign1_p1},
            ).scalar_one()
        )

        # GET succeeds on Published, Finalised, and Archived rosters
        for r_id, expected_eid in ((pub_roster, pub_eid), (fin_roster, fin_eid), (arch_roster, arch_eid)):
            s_get, p_get = _asgi_request("GET", "/api/roster/entries", params={"roster_id": r_id})
            self.assertEqual(s_get, 200)
            self.assertEqual([e["entry_id"] for e in p_get["entries"]], [expected_eid])

        # Non-Draft mutations (POST, PATCH, DELETE) rejected with 400
        for r_id, dt_str, eid in (
            (pub_roster, "2028-06-06", pub_eid),
            (fin_roster, "2028-07-04", fin_eid),
            (arch_roster, "2028-08-08", arch_eid),
        ):
            s_p, _ = _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": r_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": dt_str,
                    "schedule_status": "Working",
                },
            )
            self.assertEqual(s_p, 400)
            s_u, _ = _asgi_request("PATCH", f"/api/roster/entries/{eid}", body_dict={"shift_start": "10:00:00"})
            self.assertEqual(s_u, 400)
            s_d, _ = _asgi_request("DELETE", f"/api/roster/entries/{eid}")
            self.assertEqual(s_d, 400)

        # Valid editable baseline entry on Draft May 2028
        s_base, p_base = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_id,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_p1,
                "roster_date": "2028-05-01",
                "schedule_status": "Working",
            },
        )
        self.assertEqual(s_base, 201)
        base_id = int(p_base["entry_id"])

        # Inactive employee rejected on POST and PATCH
        inact_emp = self._create_employee("E5C_INACT", "Inactive 5C", status="Inactive", available_days=[1])
        inact_emp_assign = self._assign(inact_emp, self.proc1_id)
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": inact_emp,
                    "assignment_id": inact_emp_assign,
                    "roster_date": "2028-05-02",
                    "schedule_status": "Working",
                },
            )[0],
            400,
        )
        self.assertEqual(
            _asgi_request(
                "PATCH",
                f"/api/roster/entries/{base_id}",
                body_dict={"employee_id": inact_emp, "assignment_id": inact_emp_assign},
            )[0],
            400,
        )

        # Employee/assignment ownership mismatch rejected on POST and PATCH
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign2_p1,
                    "roster_date": "2028-05-02",
                    "schedule_status": "Working",
                },
            )[0],
            400,
        )
        self.assertEqual(
            _asgi_request(
                "PATCH",
                f"/api/roster/entries/{base_id}",
                body_dict={"assignment_id": self.assign2_p1},
            )[0],
            400,
        )

        # Invalid assignment date window rejected on POST and PATCH
        dated_assign = self._assign(
            self.emp2_id, self.proc1_id, start_date=date(2028, 5, 10), end_date=date(2028, 5, 20)
        )
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp2_id,
                    "assignment_id": dated_assign,
                    "roster_date": "2028-05-02",
                    "schedule_status": "Working",
                },
            )[0],
            400,
        )
        s_ok_e2, p_ok_e2 = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_id,
                "employee_id": self.emp2_id,
                "assignment_id": self.assign2_p1,
                "roster_date": "2028-05-02",
                "schedule_status": "Working",
            },
        )
        self.assertEqual(s_ok_e2, 201)
        e2_id = int(p_ok_e2["entry_id"])
        self.assertEqual(
            _asgi_request(
                "PATCH",
                f"/api/roster/entries/{e2_id}",
                body_dict={"assignment_id": dated_assign},
            )[0],
            400,
        )

        # Closed process on Saturday (2028-05-06) and Inactive process reject Working
        sat_emp = self._create_employee("E5C_SAT", "Saturday Worker", available_days=[6])
        sat_assign = self._assign(sat_emp, self.proc1_id)
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": sat_emp,
                    "assignment_id": sat_assign,
                    "roster_date": "2028-05-06",
                    "schedule_status": "Working",
                },
            )[0],
            400,
        )
        inact_proc = self._create_process(
            "P5C_INACT", "Inactive Queue", weekday_staff={1: (True, 1)}, status="Inactive"
        )
        inact_proc_assign = self._assign(self.emp2_id, inact_proc)
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp2_id,
                    "assignment_id": inact_proc_assign,
                    "roster_date": "2028-05-08",
                    "schedule_status": "Working",
                },
            )[0],
            400,
        )

        # Duplicate Working across different process (proc2) blocked on POST and PATCH
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p2,
                    "roster_date": "2028-05-01",
                    "schedule_status": "Working",
                },
            )[0],
            400,
        )
        s_e1_d2, p_e1_d2 = _asgi_request(
            "POST",
            "/api/roster/entries",
            body_dict={
                "roster_id": roster_id,
                "employee_id": self.emp1_id,
                "assignment_id": self.assign1_p2,
                "roster_date": "2028-05-02",
                "schedule_status": "Working",
            },
        )
        self.assertEqual(s_e1_d2, 201)
        self.assertEqual(
            _asgi_request(
                "PATCH",
                f"/api/roster/entries/{p_e1_d2['entry_id']}",
                body_dict={"roster_date": "2028-05-01"},
            )[0],
            400,
        )

        # Weekly Off, Approved Leave, Comp-Off, and Non-Working rules enforced
        # Weekly Off fails on Monday (2028-05-08, Available), succeeds on Saturday (2028-05-06, Weekly Off)
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": "2028-05-08",
                    "schedule_status": "Weekly Off",
                },
            )[0],
            400,
        )
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": "2028-05-06",
                    "schedule_status": "Weekly Off",
                },
            )[0],
            201,
        )

        # Comp-Off & Leave require Approved records; Approved leave blocks Working too
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": "2028-05-09",
                    "schedule_status": "Comp-Off",
                },
            )[0],
            400,
        )
        self.db.execute(
            text(
                "INSERT INTO comp_offs (employee_id, earned_date, off_date, status) "
                "VALUES (:eid, DATE '2028-05-06', DATE '2028-05-09', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": "2028-05-09",
                    "schedule_status": "Comp-Off",
                },
            )[0],
            201,
        )

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-05-10', DATE '2028-05-10', 'Casual', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": "2028-05-10",
                    "schedule_status": "Working",
                },
            )[0],
            400,
        )
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": "2028-05-10",
                    "schedule_status": "Leave",
                },
            )[0],
            201,
        )

        # Public Holiday Off enforcement on non-holiday vs holiday date
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": "2028-05-11",
                    "schedule_status": "Public Holiday Off",
                },
            )[0],
            400,
        )
        cal_id = int(
            self.db.execute(
                text(
                    "INSERT INTO holiday_calendars (calendar_name, status) VALUES ('5C Cal', 'Active') RETURNING calendar_id"
                )
            ).scalar_one()
        )
        self.db.execute(
            text(
                "INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from) "
                "VALUES (:cid, :bid, DATE '2027-01-01')"
            ),
            {"cid": cal_id, "bid": self.brand_id},
        )
        self.db.execute(
            text(
                "INSERT INTO public_holidays (calendar_id, holiday_date, holiday_name) "
                "VALUES (:cid, DATE '2028-05-11', 'Integration Holiday')"
            ),
            {"cid": cal_id},
        )
        self.assertEqual(
            _asgi_request(
                "POST",
                "/api/roster/entries",
                body_dict={
                    "roster_id": roster_id,
                    "employee_id": self.emp1_id,
                    "assignment_id": self.assign1_p1,
                    "roster_date": "2028-05-11",
                    "schedule_status": "Public Holiday Off",
                },
            )[0],
            201,
        )


if __name__ == "__main__":
    unittest.main()
