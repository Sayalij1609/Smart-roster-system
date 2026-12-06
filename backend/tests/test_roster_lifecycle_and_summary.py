import asyncio
import json
import os
import sys
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from sqlalchemy import event, text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import SessionLocal, engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.roster_service import (  # noqa: E402
    DraftRosterRequiredError,
    DuplicateDraftRosterError,
    InvalidRosterStatusTransitionError,
    RosterNotFoundError,
    create_roster,
    create_roster_entry,
    finalise_roster,
    get_roster_summary,
    list_rosters,
    publish_roster,
    validate_daily_roster,
)


def _asgi_request(
    method: str,
    path: str,
    params: dict[str, object] | None = None,
    json_body: dict[str, object] | None = None,
) -> tuple[int, dict]:
    query_str = urlencode(params or {}, doseq=True)
    raw_body = (
        json.dumps(json_body).encode("utf-8") if json_body is not None else b""
    )
    headers: list[tuple[bytes, bytes]] = []
    if json_body is not None:
        headers.append((b"content-type", b"application/json"))

    async def _call() -> tuple[int, dict]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_str.encode("ascii"),
            "headers": headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }
        sent = False
        messages: list[dict] = []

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


class RosterLifecycleAndSummaryTests(unittest.TestCase):
    """Comprehensive Phase 5 tests for roster lifecycle APIs and read-only dashboard summary."""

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

        # Isolate active processes & clean test rosters inside this transaction
        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))
        self.db.execute(text("UPDATE rosters SET status = 'Archived' WHERE year >= 2030"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_P5_MAIN', 'Phase5 Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

        self.proc_a = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PP5A', 'Phase5 Alpha', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        self.proc_b = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PP5B', 'Phase5 Beta', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()

        self._configure_weekday_rule(self.proc_a, weekdays={1, 2, 3}, minimum_staff=2)
        self._configure_weekday_rule(self.proc_b, weekdays={1, 2}, minimum_staff=1)

        self.emp1 = self._create_employee("EP5_1", "Alpha One")
        self.emp2 = self._create_employee("EP5_2", "Alpha Two")
        self.emp3 = self._create_employee("EP5_3", "Beta One")

        self.assign1 = self._create_assignment(self.emp1, self.proc_a)
        self.assign2 = self._create_assignment(self.emp2, self.proc_a)
        self.assign3 = self._create_assignment(self.emp3, self.proc_b)

        for emp_id in (self.emp1, self.emp2, self.emp3):
            for dow in range(7):
                self.db.execute(
                    text(
                        "INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from, effective_to) "
                        "VALUES (:eid, :dow, 'Available', DATE '2025-01-01', NULL)"
                    ),
                    {"eid": emp_id, "dow": dow},
                )

    def tearDown(self) -> None:
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def _configure_weekday_rule(
        self, process_id: int, weekdays: set[int], minimum_staff: int
    ) -> None:
        rule_id = self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from, effective_to) "
                "VALUES (:pid, 'Fixed', DATE '2025-01-01', NULL) RETURNING rule_id"
            ),
            {"pid": process_id},
        ).scalar_one()
        for dow in range(7):
            is_op = dow in weekdays
            self.db.execute(
                text(
                    "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                    "VALUES (:rid, :dow, :op, :ms)"
                ),
                {"rid": rule_id, "dow": dow, "op": is_op, "ms": minimum_staff if is_op else 0},
            )

    def _create_employee(self, code: str, name: str) -> int:
        return self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES (:c, :n, :e, 'Active') RETURNING employee_id"
            ),
            {"c": code, "n": name, "e": f"{code.lower()}@example.com"},
        ).scalar_one()

    def _create_assignment(self, emp_id: int, proc_id: int) -> int:
        return self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2026-01-01', NULL, 'Active') RETURNING assignment_id"
            ),
            {"eid": emp_id, "bid": self.brand_id, "pid": proc_id},
        ).scalar_one()

    def _override_db(self):
        def _dep():
            yield self.db

        return patch.dict(app.dependency_overrides, {get_db: _dep})

    def test_create_list_filters_and_versioning_http(self) -> None:
        with self._override_db():
            # 1. Create Draft v1 for April 2031
            st_c1, p_c1 = _asgi_request(
                "POST",
                "/api/rosters",
                json_body={"month": 4, "year": 2031, "created_by": "  Ops Lead  "},
            )
            self.assertEqual(st_c1, 201)
            self.assertEqual(p_c1["month"], 4)
            self.assertEqual(p_c1["year"], 2031)
            self.assertEqual(p_c1["version"], 1)
            self.assertEqual(p_c1["roster_status"], "Draft")
            self.assertEqual(p_c1["created_by"], "Ops Lead")
            self.assertEqual(p_c1["entry_count"], 0)
            self.assertIsNotNone(p_c1["created_at"])

            # 2. Duplicate Draft for same period -> 409 Conflict
            st_dup, p_dup = _asgi_request(
                "POST",
                "/api/rosters",
                json_body={"month": 4, "year": 2031},
            )
            self.assertEqual(st_dup, 409)
            self.assertIn("already exists", p_dup["detail"])

            # 3. Unknown field rejected -> 422
            st_extra, _ = _asgi_request(
                "POST",
                "/api/rosters",
                json_body={"month": 5, "year": 2031, "status": "Published"},
            )
            self.assertEqual(st_extra, 422)

            # 4. Create second period (May 2031) and test list filters & pagination
            st_c2, p_c2 = _asgi_request(
                "POST",
                "/api/rosters",
                json_body={"month": 5, "year": 2031},
            )
            self.assertEqual(st_c2, 201)

            st_list, p_list = _asgi_request(
                "GET",
                "/api/rosters",
                params={"year": 2031, "roster_status": "Draft", "page": 1, "page_size": 1},
            )
            self.assertEqual(st_list, 200)
            self.assertEqual(p_list["total_count"], 2)
            self.assertEqual(p_list["total_pages"], 2)
            self.assertTrue(p_list["has_next"])
            self.assertFalse(p_list["has_previous"])
            self.assertEqual(p_list["rosters"][0]["roster_id"], p_c2["roster_id"])

            st_list_m4, p_m4 = _asgi_request(
                "GET",
                "/api/rosters",
                params={"month": 4, "year": 2031},
            )
            self.assertEqual(st_list_m4, 200)
            self.assertEqual(p_m4["total_count"], 1)
            self.assertEqual(p_m4["rosters"][0]["roster_id"], p_c1["roster_id"])

            st_bad_status, _ = _asgi_request(
                "GET",
                "/api/rosters",
                params={"roster_status": "InvalidStatus"},
            )
            self.assertEqual(st_bad_status, 400)

    def test_status_transitions_preserve_history_and_lock_mutations(self) -> None:
        r = create_roster(self.db, month=6, year=2031, created_by="manager")
        rid = r["roster_id"]

        # Create an entry and validation run under Draft
        # Note: 2031-06-02 is Monday (pg_weekday = 1, operational for proc_a & proc_b)
        entry = create_roster_entry(
            self.db,
            roster_id=rid,
            employee_id=self.emp1,
            assignment_id=self.assign1,
            roster_date=date(2031, 6, 2),
            schedule_status="Working",
            changed_by="creator",
        )
        val_run = validate_daily_roster(
            self.db,
            roster_id=rid,
            roster_date=date(2031, 6, 2),
            validated_by="reviewer",
        )

        with self._override_db():
            # Invalid direct Draft -> Finalised rejected with 409
            st_inv, _ = _asgi_request("POST", f"/api/rosters/{rid}/finalise")
            self.assertEqual(st_inv, 409)

            # Valid Draft -> Published
            st_pub, p_pub = _asgi_request("POST", f"/api/rosters/{rid}/publish")
            self.assertEqual(st_pub, 200)
            self.assertEqual(p_pub["previous_status"], "Draft")
            self.assertEqual(p_pub["roster_status"], "Published")
            self.assertEqual(p_pub["entry_count"], 1)

            # Re-publishing Published -> 409 Conflict
            st_repub, _ = _asgi_request("POST", f"/api/rosters/{rid}/publish")
            self.assertEqual(st_repub, 409)

            # Once Published, mutation & Draft validation are blocked
            with self.assertRaises(DraftRosterRequiredError):
                create_roster_entry(
                    self.db,
                    roster_id=rid,
                    employee_id=self.emp2,
                    assignment_id=self.assign2,
                    roster_date=date(2031, 6, 3),
                    schedule_status="Working",
                )
            with self.assertRaises(DraftRosterRequiredError):
                validate_daily_roster(self.db, roster_id=rid, roster_date=date(2031, 6, 2))

            # Sequential Draft v2 can now be created because Published != Draft
            v2 = create_roster(self.db, month=6, year=2031)
            self.assertEqual(v2["version"], 2)
            self.assertEqual(v2["roster_status"], "Draft")

            # Valid Published -> Finalised
            st_fin, p_fin = _asgi_request("POST", f"/api/rosters/{rid}/finalise")
            self.assertEqual(st_fin, 200)
            self.assertEqual(p_fin["previous_status"], "Published")
            self.assertEqual(p_fin["roster_status"], "Finalised")

            # Re-finalising or publishing Finalised -> 409 Conflict
            st_refin, _ = _asgi_request("POST", f"/api/rosters/{rid}/finalise")
            self.assertEqual(st_refin, 409)
            st_fin_pub, _ = _asgi_request("POST", f"/api/rosters/{rid}/publish")
            self.assertEqual(st_fin_pub, 409)

            # Missing roster -> 404
            st_404, _ = _asgi_request("POST", "/api/rosters/9999999/publish")
            self.assertEqual(st_404, 404)

        # Validation run and entry remain intact in DB after Finalise
        remaining_val = self.db.execute(
            text("SELECT COUNT(*) FROM roster_validation_runs WHERE validation_id = :vid"),
            {"vid": val_run["validation_id"]},
        ).scalar_one()
        remaining_entry = self.db.execute(
            text("SELECT COUNT(*) FROM roster_entries WHERE entry_id = :eid"),
            {"eid": entry["entry_id"]},
        ).scalar_one()
        self.assertEqual(remaining_val, 1)
        self.assertEqual(remaining_entry, 1)

    def test_summary_for_empty_and_populated_rosters_without_n_plus_one(self) -> None:
        # July 2031:
        # Calendar days = 31.
        # Mondays(1): Jul 7, 14, 21, 28 (4 days -> proc_a req 2, proc_b req 1)
        # Tuesdays(2): Jul 1, 8, 15, 22, 29 (5 days -> proc_a req 2, proc_b req 1)
        # Wednesdays(3): Jul 2, 9, 16, 23, 30 (5 days -> proc_a req 2, proc_b non-op)
        # Total operational days = 14; proc_a op days = 14 (req 28); proc_b op days = 9 (req 9).
        # Total process-days = 23; Total required staff = 37.
        r = create_roster(self.db, month=7, year=2031)
        rid = r["roster_id"]

        with self._override_db():
            # 1. Empty Draft summary
            st_empty, p_empty = _asgi_request("GET", f"/api/rosters/{rid}/summary")
            self.assertEqual(st_empty, 200)
            self.assertEqual(p_empty["total_days"], 31)
            self.assertEqual(p_empty["total_operational_days"], 14)
            self.assertEqual(p_empty["total_processes"], 2)
            self.assertEqual(p_empty["total_process_days"], 23)
            self.assertEqual(p_empty["total_entries"], 0)
            self.assertEqual(p_empty["total_required_staff"], 37)
            self.assertEqual(p_empty["total_assigned_staff"], 0)
            self.assertEqual(p_empty["total_shortage"], 37)
            self.assertEqual(p_empty["fully_staffed_process_days"], 0)
            self.assertFalse(p_empty["is_fully_staffed"])
            self.assertEqual(len(p_empty["process_breakdown"]), 2)

            # 2. Populate entries: Jul 1 (Tue): emp1+emp2 Working on proc_a, emp3 Working on proc_b;
            #    Jul 2 (Wed): emp1 Leave (must NOT count as assigned Working staff!), emp2 Working on proc_a
            create_roster_entry(
                self.db,
                roster_id=rid,
                employee_id=self.emp1,
                assignment_id=self.assign1,
                roster_date=date(2031, 7, 1),
                schedule_status="Working",
            )
            create_roster_entry(
                self.db,
                roster_id=rid,
                employee_id=self.emp2,
                assignment_id=self.assign2,
                roster_date=date(2031, 7, 1),
                schedule_status="Working",
            )
            create_roster_entry(
                self.db,
                roster_id=rid,
                employee_id=self.emp3,
                assignment_id=self.assign3,
                roster_date=date(2031, 7, 1),
                schedule_status="Working",
            )
            self.db.execute(
                text(
                    "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                    "VALUES (:eid, DATE '2031-07-02', DATE '2031-07-02', 'Casual', 'Approved')"
                ),
                {"eid": self.emp1},
            )
            create_roster_entry(
                self.db,
                roster_id=rid,
                employee_id=self.emp1,
                assignment_id=self.assign1,
                roster_date=date(2031, 7, 2),
                schedule_status="Leave",
            )
            create_roster_entry(
                self.db,
                roster_id=rid,
                employee_id=self.emp2,
                assignment_id=self.assign2,
                roster_date=date(2031, 7, 2),
                schedule_status="Working",
            )

            # Verify query count stays bounded (no N+1 across 31 days)
            query_count = 0

            def _count_queries(*_args, **_kwargs) -> None:
                nonlocal query_count
                query_count += 1

            event.listen(engine, "before_cursor_execute", _count_queries)
            try:
                st_pop, p_pop = _asgi_request("GET", f"/api/rosters/{rid}/summary")
            finally:
                event.remove(engine, "before_cursor_execute", _count_queries)

            self.assertEqual(st_pop, 200)
            self.assertLessEqual(query_count, 5)
            self.assertEqual(p_pop["total_entries"], 5)
            self.assertEqual(p_pop["total_working_entries"], 4)
            self.assertEqual(p_pop["total_assigned_staff"], 4)
            self.assertEqual(p_pop["total_shortage"], 33)
            self.assertEqual(p_pop["fully_staffed_process_days"], 2)

            jul1 = next(d for d in p_pop["daily_rosters"] if d["date"] == "2031-07-01")
            self.assertEqual(jul1["total_required_staff"], 3)
            self.assertEqual(jul1["total_assigned_staff"], 3)
            self.assertEqual(jul1["total_shortage"], 0)

            jul2 = next(d for d in p_pop["daily_rosters"] if d["date"] == "2031-07-02")
            self.assertEqual(jul2["total_entries"], 2)
            self.assertEqual(jul2["total_required_staff"], 2)
            self.assertEqual(jul2["total_assigned_staff"], 1)
            self.assertEqual(jul2["total_shortage"], 1)

            # 3. Validation runs table must remain untouched (0 automatic validations)
            val_runs = self.db.execute(
                text("SELECT COUNT(*) FROM roster_validation_runs WHERE roster_id = :rid"),
                {"rid": rid},
            ).scalar_one()
            self.assertEqual(val_runs, 0)

            # 4. 404 for unknown roster
            st_404, _ = _asgi_request("GET", "/api/rosters/9999999/summary")
            self.assertEqual(st_404, 404)

    def test_transaction_rollback_and_concurrent_create_and_publish(self) -> None:
        # 1. Nested savepoint rollback inside caller transaction
        try:
            with self.db.begin_nested():
                create_roster(self.db, month=8, year=2031, created_by="rollback_check")
                raise RuntimeError("Force rollback")
        except RuntimeError:
            pass

        found = self.db.execute(
            text("SELECT roster_id FROM rosters WHERE month = 8 AND year = 2031")
        ).first()
        self.assertIsNone(found)

        # 2. Concurrent Draft creation & concurrent Publish across independent sessions
        target_month, target_year = 9, 2031
        created_results: list[dict] = []
        create_errors: list[Exception] = []
        barrier = threading.Barrier(2)

        def create_worker(actor: str) -> None:
            s = SessionLocal()
            try:
                barrier.wait(timeout=5)
                res = create_roster(s, month=target_month, year=target_year, created_by=actor)
                created_results.append(res)
            except Exception as exc:  # noqa: BLE001
                create_errors.append(exc)
            finally:
                s.close()

        threads = [
            threading.Thread(target=create_worker, args=("w1",)),
            threading.Thread(target=create_worker, args=("w2",)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        created_roster_id = None
        try:
            self.assertEqual(len(created_results), 1)
            self.assertEqual(len(create_errors), 1)
            self.assertIsInstance(create_errors[0], DuplicateDraftRosterError)
            created_roster_id = created_results[0]["roster_id"]

            # Race two workers calling publish_roster simultaneously
            pub_results: list[dict] = []
            pub_errors: list[Exception] = []
            pub_barrier = threading.Barrier(2)

            def pub_worker() -> None:
                s = SessionLocal()
                try:
                    pub_barrier.wait(timeout=5)
                    res = publish_roster(s, created_roster_id)
                    pub_results.append(res)
                except Exception as exc:  # noqa: BLE001
                    pub_errors.append(exc)
                finally:
                    s.close()

            p_threads = [threading.Thread(target=pub_worker), threading.Thread(target=pub_worker)]
            for t in p_threads:
                t.start()
            for t in p_threads:
                t.join(timeout=10)

            self.assertEqual(len(pub_results), 1)
            self.assertEqual(len(pub_errors), 1)
            self.assertIsInstance(pub_errors[0], InvalidRosterStatusTransitionError)
        finally:
            if created_roster_id is not None:
                cleanup = SessionLocal()
                try:
                    cleanup.execute(
                        text("DELETE FROM rosters WHERE roster_id = :rid"),
                        {"rid": created_roster_id},
                    )
                    cleanup.commit()
                finally:
                    cleanup.close()


if __name__ == "__main__":
    unittest.main()
