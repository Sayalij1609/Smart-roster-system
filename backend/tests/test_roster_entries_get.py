import asyncio
import json
import os
import sys
import unittest
from datetime import date, time
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.roster_service import (  # noqa: E402
    RosterNotFoundError,
    get_roster_entries,
    validate_daily_roster,
)


def _asgi_get(path: str, params: dict[str, object] | None = None) -> tuple[int, dict]:
    """Invoke a FastAPI GET endpoint in-process without requiring httpx."""
    query_str = urlencode(params or {}, doseq=True)

    async def _call() -> tuple[int, dict]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_str.encode("ascii"),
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


class RosterEntriesGetTests(unittest.TestCase):
    """Comprehensive PostgreSQL-backed tests for Module 6 Phase 4 (Retrieve Roster Entries)."""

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

        self.brand_a_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_GET_A', 'Alpha Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()
        self.brand_b_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_GET_B', 'Beta Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

        self.draft_roster_id = self._create_roster(month=3, year=2028, status="Draft")
        self.empty_roster_id = self._create_roster(month=4, year=2028, status="Draft")

        self.proc_a1_id = self._create_process(self.brand_a_id, "PGA1", "Alpha Support")
        self.proc_a2_id = self._create_process(self.brand_a_id, "PGA2", "Alpha Sales")
        self.proc_b1_id = self._create_process(self.brand_b_id, "PGB1", "Beta Desk")

        self.emp1_id = self._create_employee("EGET1", "Alice Zero")
        self.emp2_id = self._create_employee("EGET2", "Bob Middle")
        self.emp3_id = self._create_employee("EGET3", "Charlie Zeta")

        self.assign_e1_a1 = self._assign(self.emp1_id, self.brand_a_id, self.proc_a1_id)
        self.assign_e1_a2 = self._assign(
            self.emp1_id,
            self.brand_a_id,
            self.proc_a2_id,
            start_date=date(2028, 1, 1),
            end_date=date(2028, 12, 31),
        )
        self.assign_e2_b1 = self._assign(self.emp2_id, self.brand_b_id, self.proc_b1_id)
        self.assign_e3_a2 = self._assign(self.emp3_id, self.brand_a_id, self.proc_a2_id)

        # Insert 7 entries across March 2028 with varied dates, brands, processes, and statuses
        self.e_mar04_e1_wo = self._insert_entry(
            roster_id=self.draft_roster_id,
            employee_id=self.emp1_id,
            assignment_id=self.assign_e1_a1,
            roster_date=date(2028, 3, 4),
            schedule_status="Weekly Off",
            shift_start=None,
            shift_end=None,
            is_manual_change=False,
        )
        self.e_mar06_e1_work = self._insert_entry(
            roster_id=self.draft_roster_id,
            employee_id=self.emp1_id,
            assignment_id=self.assign_e1_a1,
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(17, 30),
            is_manual_change=True,
        )
        self.e_mar06_e2_work = self._insert_entry(
            roster_id=self.draft_roster_id,
            employee_id=self.emp2_id,
            assignment_id=self.assign_e2_b1,
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
            shift_start=time(10, 0),
            shift_end=time(18, 0),
            is_manual_change=False,
        )
        self.e_mar08_e3_leave = self._insert_entry(
            roster_id=self.draft_roster_id,
            employee_id=self.emp3_id,
            assignment_id=self.assign_e3_a2,
            roster_date=date(2028, 3, 8),
            schedule_status="Leave",
            shift_start=None,
            shift_end=None,
            is_manual_change=True,
        )
        self.e_mar10_e1_co = self._insert_entry(
            roster_id=self.draft_roster_id,
            employee_id=self.emp1_id,
            assignment_id=self.assign_e1_a2,
            roster_date=date(2028, 3, 10),
            schedule_status="Comp-Off",
            shift_start=None,
            shift_end=None,
            is_manual_change=True,
        )
        self.e_mar12_e2_ph = self._insert_entry(
            roster_id=self.draft_roster_id,
            employee_id=self.emp2_id,
            assignment_id=self.assign_e2_b1,
            roster_date=date(2028, 3, 12),
            schedule_status="Public Holiday Off",
            shift_start=None,
            shift_end=None,
            is_manual_change=False,
        )
        self.e_mar15_e3_work = self._insert_entry(
            roster_id=self.draft_roster_id,
            employee_id=self.emp3_id,
            assignment_id=self.assign_e3_a2,
            roster_date=date(2028, 3, 15),
            schedule_status="Working",
            shift_start=time(8, 30),
            shift_end=time(16, 30),
            is_manual_change=False,
        )

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def _create_roster(self, *, month: int, year: int, status: str) -> int:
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

    def _create_process(self, brand_id: int, code: str, name: str) -> int:
        proc_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, :code, :name, 'Active') RETURNING process_id"
            ),
            {"bid": brand_id, "code": code, "name": name},
        ).scalar_one()
        rule_id = self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                "VALUES (:pid, 'Weekly', DATE '2027-01-01') RETURNING rule_id"
            ),
            {"pid": proc_id},
        ).scalar_one()
        for dow in (1, 2, 3, 4, 5):
            self.db.execute(
                text(
                    "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                    "VALUES (:rid, :dow, TRUE, 1)"
                ),
                {"rid": rule_id, "dow": dow},
            )
        return proc_id

    def _create_employee(self, code: str, full_name: str) -> int:
        return self.db.execute(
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

    def _assign(
        self,
        employee_id: int,
        brand_id: int,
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
                "bid": brand_id,
                "pid": process_id,
                "start": start_date,
                "end": end_date,
            },
        ).scalar_one()

    def _insert_entry(
        self,
        *,
        roster_id: int,
        employee_id: int,
        assignment_id: int,
        roster_date: date,
        schedule_status: str,
        shift_start: time | None,
        shift_end: time | None,
        is_manual_change: bool,
    ) -> int:
        return self.db.execute(
            text(
                "INSERT INTO roster_entries "
                "(roster_id, employee_id, assignment_id, roster_date, schedule_status, shift_start, shift_end, is_manual_change) "
                "VALUES (:rid, :eid, :aid, :d, :st, :ss, :se, :manual) RETURNING entry_id"
            ),
            {
                "rid": roster_id,
                "eid": employee_id,
                "aid": assignment_id,
                "d": roster_date,
                "st": schedule_status,
                "ss": shift_start,
                "se": shift_end,
                "manual": is_manual_change,
            },
        ).scalar_one()

    # =========================================================================
    # Scenarios 1, 2, 21, 22: All Entries, Empty Roster, Nested Data & Statuses
    # =========================================================================

    def test_01_retrieve_all_entries_empty_roster_nested_data_and_all_statuses(self) -> None:
        # Scenario 1: All entries for roster
        res_all = get_roster_entries(self.db, self.draft_roster_id)
        self.assertEqual(res_all["roster_id"], self.draft_roster_id)
        self.assertEqual(res_all["month"], 3)
        self.assertEqual(res_all["year"], 2028)
        self.assertEqual(res_all["version"], 1)
        self.assertEqual(res_all["roster_status"], "Draft")
        self.assertEqual(res_all["page"], 1)
        self.assertEqual(res_all["page_size"], 50)
        self.assertEqual(res_all["total_count"], 7)
        self.assertEqual(res_all["total_pages"], 1)
        self.assertFalse(res_all["has_next"])
        self.assertFalse(res_all["has_previous"])
        self.assertEqual(
            [item["entry_id"] for item in res_all["entries"]],
            [
                self.e_mar04_e1_wo,
                self.e_mar06_e1_work,
                self.e_mar06_e2_work,
                self.e_mar08_e3_leave,
                self.e_mar10_e1_co,
                self.e_mar12_e2_ph,
                self.e_mar15_e3_work,
            ],
        )

        # Scenario 21: Complete nested objects check (Working entry + bounded assignment end_date entry)
        mar06_e1 = res_all["entries"][1]
        self.assertEqual(mar06_e1["entry_id"], self.e_mar06_e1_work)
        self.assertEqual(mar06_e1["roster_date"], "2028-03-06")
        self.assertEqual(mar06_e1["schedule_status"], "Working")
        self.assertEqual(mar06_e1["shift_start"], "09:00:00")
        self.assertEqual(mar06_e1["shift_end"], "17:30:00")
        self.assertTrue(mar06_e1["is_manual_change"])
        self.assertIsNotNone(mar06_e1["created_at"])
        self.assertEqual(
            mar06_e1["employee"],
            {
                "employee_id": self.emp1_id,
                "employee_code": "EGET1",
                "full_name": "Alice Zero",
                "status": "Active",
            },
        )
        self.assertEqual(
            mar06_e1["assignment"],
            {
                "assignment_id": self.assign_e1_a1,
                "start_date": "2027-01-01",
                "end_date": None,
                "status": "Active",
            },
        )
        self.assertEqual(
            mar06_e1["process"],
            {
                "process_id": self.proc_a1_id,
                "process_code": "PGA1",
                "process_name": "Alpha Support",
                "status": "Active",
            },
        )
        self.assertEqual(
            mar06_e1["brand"],
            {
                "brand_id": self.brand_a_id,
                "brand_code": "BR_GET_A",
                "brand_name": "Alpha Brand",
                "status": "Active",
            },
        )

        mar10_e1 = res_all["entries"][4]
        self.assertEqual(mar10_e1["assignment"]["end_date"], "2028-12-31")
        self.assertIsNone(mar10_e1["shift_start"])
        self.assertIsNone(mar10_e1["shift_end"])

        # Scenario 2: Empty roster -> total_count = 0, total_pages = 0
        res_empty = get_roster_entries(self.db, self.empty_roster_id)
        self.assertEqual(res_empty["total_count"], 0)
        self.assertEqual(res_empty["total_pages"], 0)
        self.assertFalse(res_empty["has_next"])
        self.assertFalse(res_empty["has_previous"])
        self.assertEqual(res_empty["entries"], [])

        # Scenario 22: Published, Finalised, and Archived rosters are readable
        for status_val in ("Published", "Finalised", "Archived"):
            rid = self._create_roster(month=5, year=2028, status=status_val)
            eid = self._insert_entry(
                roster_id=rid,
                employee_id=self.emp1_id,
                assignment_id=self.assign_e1_a1,
                roster_date=date(2028, 5, 1),
                schedule_status="Working",
                shift_start=time(9, 0),
                shift_end=time(17, 0),
                is_manual_change=False,
            )
            res_st = get_roster_entries(self.db, rid)
            self.assertEqual(res_st["roster_status"], status_val)
            self.assertEqual(res_st["total_count"], 1)
            self.assertEqual(res_st["entries"][0]["entry_id"], eid)

    # =========================================================================
    # Scenarios 3-11, 16: Filtering & Combined Filters
    # =========================================================================

    def test_02_date_and_attribute_filters_and_unmatched_optional_ids(self) -> None:
        # Scenario 3: Filter by exact roster_date
        r_date = get_roster_entries(self.db, self.draft_roster_id, roster_date="2028-03-06")
        self.assertEqual(
            [e["entry_id"] for e in r_date["entries"]],
            [self.e_mar06_e1_work, self.e_mar06_e2_work],
        )

        # Scenario 4: start_date only
        r_start = get_roster_entries(self.db, self.draft_roster_id, start_date="2028-03-10")
        self.assertEqual(
            [e["entry_id"] for e in r_start["entries"]],
            [self.e_mar10_e1_co, self.e_mar12_e2_ph, self.e_mar15_e3_work],
        )

        # Scenario 5: end_date only
        r_end = get_roster_entries(self.db, self.draft_roster_id, end_date="2028-03-06")
        self.assertEqual(
            [e["entry_id"] for e in r_end["entries"]],
            [self.e_mar04_e1_wo, self.e_mar06_e1_work, self.e_mar06_e2_work],
        )

        # Scenario 6: both start_date and end_date (including equal single-day range)
        r_range = get_roster_entries(
            self.db,
            self.draft_roster_id,
            start_date="2028-03-08",
            end_date="2028-03-12",
        )
        self.assertEqual(
            [e["entry_id"] for e in r_range["entries"]],
            [self.e_mar08_e3_leave, self.e_mar10_e1_co, self.e_mar12_e2_ph],
        )
        r_same_range = get_roster_entries(
            self.db,
            self.draft_roster_id,
            start_date="2028-03-08",
            end_date="2028-03-08",
        )
        self.assertEqual([e["entry_id"] for e in r_same_range["entries"]], [self.e_mar08_e3_leave])

        # Scenario 7: employee_id filter
        r_emp = get_roster_entries(self.db, self.draft_roster_id, employee_id=self.emp1_id)
        self.assertEqual(
            [e["entry_id"] for e in r_emp["entries"]],
            [self.e_mar04_e1_wo, self.e_mar06_e1_work, self.e_mar10_e1_co],
        )

        # Scenario 8: process_id filter
        r_proc = get_roster_entries(self.db, self.draft_roster_id, process_id=self.proc_a2_id)
        self.assertEqual(
            [e["entry_id"] for e in r_proc["entries"]],
            [self.e_mar08_e3_leave, self.e_mar10_e1_co, self.e_mar15_e3_work],
        )

        # Scenario 9: brand_id filter
        r_brand_b = get_roster_entries(self.db, self.draft_roster_id, brand_id=self.brand_b_id)
        self.assertEqual(
            [e["entry_id"] for e in r_brand_b["entries"]],
            [self.e_mar06_e2_work, self.e_mar12_e2_ph],
        )

        # Scenario 10: schedule_status filter (normalized case-insensitively)
        r_work = get_roster_entries(self.db, self.draft_roster_id, schedule_status="working")
        self.assertEqual(
            [e["entry_id"] for e in r_work["entries"]],
            [self.e_mar06_e1_work, self.e_mar06_e2_work, self.e_mar15_e3_work],
        )
        r_comp = get_roster_entries(self.db, self.draft_roster_id, schedule_status=" COMP-OFF ")
        self.assertEqual([e["entry_id"] for e in r_comp["entries"]], [self.e_mar10_e1_co])

        # Scenario 11: Combined filters
        r_combo = get_roster_entries(
            self.db,
            self.draft_roster_id,
            start_date="2028-03-01",
            end_date="2028-03-20",
            employee_id=self.emp1_id,
            process_id=self.proc_a1_id,
            brand_id=self.brand_a_id,
            schedule_status="Working",
        )
        self.assertEqual(r_combo["total_count"], 1)
        self.assertEqual([e["entry_id"] for e in r_combo["entries"]], [self.e_mar06_e1_work])

        # Scenario 16: Unmatched or non-existent optional IDs return empty list with total_count = 0
        for filter_kwargs in (
            {"employee_id": 9999999},
            {"process_id": 9999999},
            {"brand_id": 9999999},
        ):
            r_unmatched = get_roster_entries(self.db, self.draft_roster_id, **filter_kwargs)
            self.assertEqual(r_unmatched["total_count"], 0)
            self.assertEqual(r_unmatched["total_pages"], 0)
            self.assertEqual(r_unmatched["entries"], [])

    # =========================================================================
    # Scenarios 12-15, 17: Validation Errors & 404 Not Found
    # =========================================================================

    def test_03_filter_conflicts_invalid_ranges_month_mismatch_and_404(self) -> None:
        # Scenario 15: nonexistent roster_id -> RosterNotFoundError
        with self.assertRaises(RosterNotFoundError):
            get_roster_entries(self.db, 9999999)

        # Scenario 12: conflicting roster_date with start_date / end_date
        with self.assertRaises(ValueError):
            get_roster_entries(
                self.db, self.draft_roster_id, roster_date="2028-03-06", start_date="2028-03-01"
            )
        with self.assertRaises(ValueError):
            get_roster_entries(
                self.db, self.draft_roster_id, roster_date="2028-03-06", end_date="2028-03-10"
            )
        with self.assertRaises(ValueError):
            get_roster_entries(
                self.db,
                self.draft_roster_id,
                roster_date="2028-03-06",
                start_date="2028-03-01",
                end_date="2028-03-10",
            )

        # Scenario 13: end_date earlier than start_date & invalid date strings
        with self.assertRaises(ValueError):
            get_roster_entries(
                self.db, self.draft_roster_id, start_date="2028-03-10", end_date="2028-03-05"
            )
        with self.assertRaises(ValueError):
            get_roster_entries(self.db, self.draft_roster_id, roster_date="not-a-date")

        # Scenario 14: dates outside selected roster month/year
        for bad_date_kwargs in (
            {"roster_date": "2028-04-01"},
            {"roster_date": "2029-03-06"},
            {"start_date": "2028-02-28"},
            {"end_date": "2028-04-01"},
        ):
            with self.assertRaises(ValueError):
                get_roster_entries(self.db, self.draft_roster_id, **bad_date_kwargs)

        # Scenario 17 + invalid inputs & status
        with self.assertRaises(ValueError):
            get_roster_entries(None, self.draft_roster_id)  # type: ignore[arg-type]
        for bad_id in (0, -1, True, False, "1"):
            with self.assertRaises(ValueError):
                get_roster_entries(self.db, bad_id)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                get_roster_entries(self.db, self.draft_roster_id, employee_id=bad_id)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                get_roster_entries(self.db, self.draft_roster_id, process_id=bad_id)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                get_roster_entries(self.db, self.draft_roster_id, brand_id=bad_id)  # type: ignore[arg-type]
        for bad_page in (0, -1, True):
            with self.assertRaises(ValueError):
                get_roster_entries(self.db, self.draft_roster_id, page=bad_page)  # type: ignore[arg-type]
        for bad_size in (0, -1, 201, True):
            with self.assertRaises(ValueError):
                get_roster_entries(self.db, self.draft_roster_id, page_size=bad_size)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            get_roster_entries(self.db, self.draft_roster_id, schedule_status="InvalidStatus")

    # =========================================================================
    # Scenarios 17-20: Pagination Metadata, Out-of-Range & Ordering Determinism
    # =========================================================================

    def test_04_pagination_boundaries_out_of_range_and_deterministic_ordering(self) -> None:
        # Scenario 18 & 20: 7 total items split cleanly by page_size=3 -> pages 3, 3, 1
        p1 = get_roster_entries(self.db, self.draft_roster_id, page=1, page_size=3)
        p2 = get_roster_entries(self.db, self.draft_roster_id, page=2, page_size=3)
        p3 = get_roster_entries(self.db, self.draft_roster_id, page=3, page_size=3)

        self.assertEqual(p1["total_count"], 7)
        self.assertEqual(p1["total_pages"], 3)
        self.assertTrue(p1["has_next"])
        self.assertFalse(p1["has_previous"])

        self.assertEqual(p2["total_count"], 7)
        self.assertEqual(p2["total_pages"], 3)
        self.assertTrue(p2["has_next"])
        self.assertTrue(p2["has_previous"])

        self.assertEqual(p3["total_count"], 7)
        self.assertEqual(p3["total_pages"], 3)
        self.assertFalse(p3["has_next"])
        self.assertTrue(p3["has_previous"])

        combined_ids = (
            [e["entry_id"] for e in p1["entries"]]
            + [e["entry_id"] for e in p2["entries"]]
            + [e["entry_id"] for e in p3["entries"]]
        )
        self.assertEqual(len(combined_ids), 7)
        self.assertEqual(len(set(combined_ids)), 7)

        # Scenario 20: Tie-break determinism when two entries share same roster_date AND employee name
        tie_emp = self._create_employee("ETIE", "Same Name Tie")
        assign_tie_1 = self._assign(tie_emp, self.brand_a_id, self.proc_a1_id)
        assign_tie_2 = self._assign(tie_emp, self.brand_a_id, self.proc_a2_id)
        tie_roster = self._create_roster(month=6, year=2028, status="Draft")
        tie_e1 = self._insert_entry(
            roster_id=tie_roster,
            employee_id=tie_emp,
            assignment_id=assign_tie_1,
            roster_date=date(2028, 6, 5),
            schedule_status="Working",
            shift_start=None,
            shift_end=None,
            is_manual_change=True,
        )
        tie_e2 = self._insert_entry(
            roster_id=tie_roster,
            employee_id=tie_emp,
            assignment_id=assign_tie_2,
            roster_date=date(2028, 6, 5),
            schedule_status="Leave",
            shift_start=None,
            shift_end=None,
            is_manual_change=True,
        )
        tp1 = get_roster_entries(self.db, tie_roster, page=1, page_size=1)
        tp2 = get_roster_entries(self.db, tie_roster, page=2, page_size=1)
        self.assertEqual([e["entry_id"] for e in tp1["entries"]], [tie_e1])
        self.assertEqual([e["entry_id"] for e in tp2["entries"]], [tie_e2])

        # Scenario 19: Out-of-range page still returns accurate total_count and total_pages
        p_out = get_roster_entries(self.db, self.draft_roster_id, page=10, page_size=3)
        self.assertEqual(p_out["entries"], [])
        self.assertEqual(p_out["total_count"], 7)
        self.assertEqual(p_out["total_pages"], 3)
        self.assertFalse(p_out["has_next"])
        self.assertTrue(p_out["has_previous"])

        # Scenario 17: Max valid boundary page_size=200 succeeds
        p_max = get_roster_entries(self.db, self.draft_roster_id, page=1, page_size=200)
        self.assertEqual(p_max["page_size"], 200)
        self.assertEqual(len(p_max["entries"]), 7)

    # =========================================================================
    # Scenarios 23-26: Read-Only Integrity, Caller Tx, N+1 Bound & HTTP API
    # =========================================================================

    def test_05_read_only_behavior_caller_tx_and_bounded_query_count(self) -> None:
        # Scenario 23: No DB mutations, audits, validation runs, or side-effect calls
        validate_daily_roster(self.db, self.draft_roster_id, "2028-03-06")
        entries_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()
        audits_before = self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one()
        runs_before = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()
        conflicts_before = self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one()

        with (
            patch(
                "app.services.roster_service.validate_daily_roster",
                side_effect=AssertionError("Daily validation must not run"),
            ),
            patch(
                "app.services.roster_service.validate_monthly_roster",
                side_effect=AssertionError("Monthly validation must not run"),
            ),
            patch(
                "app.services.roster_service.allocate_employees_for_date",
                side_effect=AssertionError("Allocation must not run"),
            ),
            patch(
                "app.services.roster_service.generate_monthly_roster",
                side_effect=AssertionError("Monthly generation must not run"),
            ),
        ):
            _ = get_roster_entries(self.db, self.draft_roster_id)

        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one(), entries_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_entry_audit")).scalar_one(), audits_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one(), runs_before)
        self.assertEqual(self.db.execute(text("SELECT COUNT(*) FROM roster_conflicts")).scalar_one(), conflicts_before)

        # Scenario 25: Bounded query count (no N+1) and no unnecessary COALESCE
        captured_sql: list[str] = []
        real_execute = self.db.execute

        def spy_execute(statement, params=None, *args, **kwargs):
            captured_sql.append(str(statement))
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=spy_execute):
            _ = get_roster_entries(self.db, self.draft_roster_id, brand_id=self.brand_a_id)

        self.assertEqual(len(captured_sql), 3)
        self.assertFalse(any("COALESCE" in s.upper() for s in captured_sql))
        self.assertTrue(any("ea.brand_id = :brand_id" in s for s in captured_sql))

        # Verify query count remains constant (3) even when returning more entries
        bulk_roster = self._create_roster(month=7, year=2028, status="Draft")
        for day in range(1, 21):
            self._insert_entry(
                roster_id=bulk_roster,
                employee_id=self.emp1_id,
                assignment_id=self.assign_e1_a1,
                roster_date=date(2028, 7, day),
                schedule_status="Working",
                shift_start=None,
                shift_end=None,
                is_manual_change=False,
            )
        captured_bulk_sql: list[str] = []

        def spy_bulk(statement, params=None, *args, **kwargs):
            captured_bulk_sql.append(str(statement))
            return real_execute(statement, params, *args, **kwargs)

        with patch.object(self.db, "execute", side_effect=spy_bulk):
            bulk_res = get_roster_entries(self.db, bulk_roster)

        self.assertEqual(bulk_res["total_count"], 20)
        self.assertEqual(len(captured_bulk_sql), 3)

        # Scenario 24: Caller-owned transaction preserved + clean idle session closes read tx
        self.db.commit()
        caller_emp = self._create_employee("EGET_TX", "Caller Tx")
        self.assertTrue(self.db.in_transaction())
        outer_tx = self.db.get_transaction()

        res_in_tx = get_roster_entries(self.db, self.draft_roster_id)
        self.assertEqual(res_in_tx["total_count"], 7)
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)

        with self.assertRaises(RosterNotFoundError):
            get_roster_entries(self.db, 9999999)
        self.assertTrue(self.db.in_transaction())
        self.assertIs(self.db.get_transaction(), outer_tx)

        # Caller work is still present before rollback and undone after rollback
        self.assertEqual(
            self.db.execute(
                text("SELECT full_name FROM employees WHERE employee_id = :eid"),
                {"eid": caller_emp},
            ).scalar_one(),
            "Caller Tx",
        )
        self.db.rollback()
        self.assertEqual(
            self.db.execute(
                text("SELECT COUNT(*) FROM employees WHERE employee_id = :eid"),
                {"eid": caller_emp},
            ).scalar_one(),
            0,
        )
        self.db.commit()

        CleanSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        clean_db = CleanSession()
        try:
            self.assertFalse(clean_db.in_transaction())
            with self.assertRaises(RosterNotFoundError):
                get_roster_entries(clean_db, 9999999)
            self.assertFalse(clean_db.in_transaction())
        finally:
            clean_db.close()

    def test_06_api_get_roster_entries_http_200_and_error_codes(self) -> None:
        # Scenario 26
        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db

        openapi_paths = app.openapi()["paths"]
        self.assertIn("/api/roster/entries", openapi_paths)
        self.assertIn("get", openapi_paths["/api/roster/entries"])

        # 200 OK with filters and pagination
        status_200, payload_200 = _asgi_get(
            "/api/roster/entries",
            {
                "roster_id": self.draft_roster_id,
                "brand_id": self.brand_a_id,
                "schedule_status": "working",
                "page": 1,
                "page_size": 10,
            },
        )
        self.assertEqual(status_200, 200)
        self.assertEqual(
            set(payload_200.keys()),
            {
                "roster_id",
                "month",
                "year",
                "version",
                "roster_status",
                "page",
                "page_size",
                "total_count",
                "total_pages",
                "has_next",
                "has_previous",
                "entries",
                "message",
            },
        )
        self.assertEqual(payload_200["total_count"], 2)
        self.assertEqual(payload_200["total_pages"], 1)
        self.assertEqual(
            [item["entry_id"] for item in payload_200["entries"]],
            [self.e_mar06_e1_work, self.e_mar15_e3_work],
        )

        # 200 OK with unmatched optional employee_id
        status_unmatched, payload_unmatched = _asgi_get(
            "/api/roster/entries",
            {"roster_id": self.draft_roster_id, "employee_id": 9999999},
        )
        self.assertEqual(status_unmatched, 200)
        self.assertEqual(payload_unmatched["total_count"], 0)
        self.assertEqual(payload_unmatched["total_pages"], 0)
        self.assertEqual(payload_unmatched["entries"], [])

        # 404 Not Found - nonexistent roster_id
        status_404, _ = _asgi_get("/api/roster/entries", {"roster_id": 9999999})
        self.assertEqual(status_404, 404)

        # 400 Bad Request - conflicting dates, out-of-month date, invalid status
        status_400_conflict, _ = _asgi_get(
            "/api/roster/entries",
            {
                "roster_id": self.draft_roster_id,
                "roster_date": "2028-03-06",
                "start_date": "2028-03-01",
            },
        )
        self.assertEqual(status_400_conflict, 400)

        status_400_month, _ = _asgi_get(
            "/api/roster/entries",
            {"roster_id": self.draft_roster_id, "roster_date": "2028-04-01"},
        )
        self.assertEqual(status_400_month, 400)

        status_400_status, _ = _asgi_get(
            "/api/roster/entries",
            {"roster_id": self.draft_roster_id, "schedule_status": "Unknown"},
        )
        self.assertEqual(status_400_status, 400)

        # 422 Unprocessable Entity - FastAPI query validation errors
        for bad_params in (
            {},
            {"roster_id": 0},
            {"roster_id": self.draft_roster_id, "page": 0},
            {"roster_id": self.draft_roster_id, "page_size": 0},
            {"roster_id": self.draft_roster_id, "page_size": 201},
            {"roster_id": self.draft_roster_id, "roster_date": "bad-date"},
            {"roster_id": self.draft_roster_id, "employee_id": -5},
        ):
            status_422, _ = _asgi_get("/api/roster/entries", bad_params)
            self.assertEqual(status_422, 422)

        # 500 Internal Server Error hides raw SQL error details
        with (
            patch(
                "app.routes.roster_routes.get_roster_entries",
                side_effect=RuntimeError("SELECT sensitive SQL error leakage"),
            ),
            self.assertLogs("app.routes.roster_routes", level="ERROR"),
        ):
            status_500, detail_500 = _asgi_get(
                "/api/roster/entries", {"roster_id": self.draft_roster_id}
            )
            self.assertEqual(status_500, 500)
            self.assertNotIn("sensitive SQL", detail_500["detail"])


if __name__ == "__main__":
    unittest.main()
