import asyncio
from datetime import date, time
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
import xml.etree.ElementTree as ET
import zipfile

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.extended_schema import ensure_extended_schema  # noqa: E402
from app.services.roster_service import (  # noqa: E402
    create_roster,
    create_roster_entry,
)


def _asgi_request(
    method: str,
    path: str,
    params: dict[str, object] | None = None,
    json_body: dict[str, object] | None = None,
    raw_bytes: bool = False,
    extra_headers: dict[str, str] | None = None,
) -> tuple[int, object, dict[str, str]]:
    query_str = urlencode(params or {}, doseq=True)
    raw_body = (
        json.dumps(json_body).encode("utf-8") if json_body is not None else b""
    )
    headers: list[tuple[bytes, bytes]] = []
    if json_body is not None:
        headers.append((b"content-type", b"application/json"))
    for h_key, h_val in (extra_headers or {}).items():
        headers.append((h_key.lower().encode("ascii"), str(h_val).encode("latin-1")))

    async def _call() -> tuple[int, object, dict[str, str]]:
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
        start_msg = next(m for m in messages if m["type"] == "http.response.start")
        status_code = start_msg["status"]
        resp_headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in start_msg.get("headers", [])
        }
        body = b"".join(
            m.get("body", b"") for m in messages if m["type"] == "http.response.body"
        )
        if raw_bytes:
            return status_code, body, resp_headers
        parsed = json.loads(body.decode("utf-8")) if body else {}
        return status_code, parsed, resp_headers

    return asyncio.run(_call())


class GoBeyondBasicsTests(unittest.TestCase):
    """Comprehensive tests for all Go-Beyond-the-Basics enhancements."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_extended_schema(engine)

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

        def _override_get_db():
            yield self.db

        self._prev_overrides = dict(app.dependency_overrides)
        app.dependency_overrides[get_db] = _override_get_db

        self.brand_id = int(
            self.db.execute(
                text(
                    """
                    INSERT INTO brands (brand_code, brand_name, status)
                    VALUES ('GBB_BRD', 'GoBeyond Brand', 'Active')
                    RETURNING brand_id
                    """
                )
            ).scalar_one()
        )
        self.proc_id = int(
            self.db.execute(
                text(
                    """
                    INSERT INTO processes (brand_id, process_code, process_name, status)
                    VALUES (:bid, 'GBB_PROC', 'GoBeyond Queue', 'Active')
                    RETURNING process_id
                    """
                ),
                {"bid": self.brand_id},
            ).scalar_one()
        )
        self.rule_id = int(
            self.db.execute(
                text(
                    """
                    INSERT INTO process_rules (process_id, operating_type, effective_from)
                    VALUES (:pid, 'Weekly', DATE '2035-01-01')
                    RETURNING rule_id
                    """
                ),
                {"pid": self.proc_id},
            ).scalar_one()
        )
        for dow in range(7):
            self.db.execute(
                text(
                    """
                    INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff)
                    VALUES (:rid, :dow, TRUE, 1)
                    """
                ),
                {"rid": self.rule_id, "dow": dow},
            )

        self.employees: list[dict] = []
        for idx in range(1, 5):
            eid = int(
                self.db.execute(
                    text(
                        """
                        INSERT INTO employees (employee_code, full_name, status)
                        VALUES (:code, :name, 'Active')
                        RETURNING employee_id
                        """
                    ),
                    {"code": f"GBB_E{idx}", "name": f"Agent Beyond {idx}"},
                ).scalar_one()
            )
            aid = int(
                self.db.execute(
                    text(
                        """
                        INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, status)
                        VALUES (:eid, :bid, :pid, DATE '2035-01-01', 'Active')
                        RETURNING assignment_id
                        """
                    ),
                    {"eid": eid, "bid": self.brand_id, "pid": self.proc_id},
                ).scalar_one()
            )
            for dow in range(7):
                self.db.execute(
                    text(
                        """
                        INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from)
                        VALUES (:eid, :dow, 'Available', DATE '2035-01-01')
                        """
                    ),
                    {"eid": eid, "dow": dow},
                )
            self.employees.append({"employee_id": eid, "assignment_id": aid, "code": f"GBB_E{idx}"})

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self._prev_overrides)
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def test_step1_export_csv_xlsx_and_tsv(self) -> None:
        roster = create_roster(self.db, month=1, year=2035, created_by="export_tester")
        rid = roster["roster_id"]
        create_roster_entry(
            self.db,
            roster_id=rid,
            employee_id=self.employees[0]["employee_id"],
            assignment_id=self.employees[0]["assignment_id"],
            roster_date=date(2035, 1, 2),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(18, 0),
            changed_by="export_tester",
        )

        # CSV export
        st_csv, csv_bytes, csv_hdrs = _asgi_request(
            "GET",
            f"/api/rosters/{rid}/export",
            params={"format": "csv"},
            raw_bytes=True,
        )
        self.assertEqual(st_csv, 200)
        self.assertIn(".csv", csv_hdrs["content-disposition"])
        self.assertEqual(csv_hdrs["x-export-row-count"], "1")
        decoded_csv = bytes(csv_bytes).decode("utf-8-sig")
        self.assertIn("Agent Beyond 1", decoded_csv)
        self.assertIn("GoBeyond Queue", decoded_csv)
        self.assertIn("2035-01-02", decoded_csv)

        # XLSX multi-sheet OOXML export
        st_xlsx, xlsx_bytes, xlsx_hdrs = _asgi_request(
            "GET",
            f"/api/rosters/{rid}/export",
            params={"format": "xlsx", "include_summary": "true"},
            raw_bytes=True,
        )
        self.assertEqual(st_xlsx, 200)
        self.assertIn(".xlsx", xlsx_hdrs["content-disposition"])
        with zipfile.ZipFile(io.BytesIO(bytes(xlsx_bytes)), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("xl/workbook.xml", names)
            self.assertIn("xl/worksheets/sheet1.xml", names)
            self.assertIn("xl/worksheets/sheet2.xml", names)
            self.assertIn("xl/worksheets/sheet3.xml", names)
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_titles = [
                el.attrib.get("name")
                for el in wb_root.iter()
                if el.tag.endswith("sheet")
            ]
            self.assertEqual(
                sheet_titles,
                ["Schedule Entries", "Process Summary", "Daily Coverage"],
            )
            s1_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("Agent Beyond 1", s1_xml)

        # TSV Google Sheets clipboard export
        st_tsv, tsv_bytes, tsv_hdrs = _asgi_request(
            "GET",
            f"/api/rosters/{rid}/export",
            params={"format": "tsv"},
            raw_bytes=True,
        )
        self.assertEqual(st_tsv, 200)
        self.assertIn("\tAgent Beyond 1\t", bytes(tsv_bytes).decode("utf-8"))

        # 404 for unknown roster
        st_404, _, _ = _asgi_request("GET", "/api/rosters/9999999/export")
        self.assertEqual(st_404, 404)

    def test_step2_backup_recommendations_and_plan_comparison(self) -> None:
        # 1. Create Draft roster v1 for Feb 2035 and populate day 1 with emp 1
        r1 = create_roster(self.db, month=2, year=2035, created_by="planner_a")
        rid1 = r1["roster_id"]
        create_roster_entry(
            self.db,
            roster_id=rid1,
            employee_id=self.employees[0]["employee_id"],
            assignment_id=self.employees[0]["assignment_id"],
            roster_date=date(2035, 2, 1),
            schedule_status="Working",
            changed_by="planner_a",
        )

        # Backup recommendations should exclude emp 1 (already Working on 2035-02-01)
        # and return employees 2, 3, 4 ranked cleanly.
        st_bk, p_bk, _ = _asgi_request(
            "GET",
            "/api/roster/backups",
            params={
                "process_id": self.proc_id,
                "roster_date": "2035-02-01",
                "roster_id": rid1,
            },
        )
        self.assertEqual(st_bk, 200, msg=p_bk)
        self.assertEqual(p_bk["eligible_backup_count"], 3)
        backup_ids = {b["employee_id"] for b in p_bk["eligible_backups"]}
        self.assertNotIn(self.employees[0]["employee_id"], backup_ids)
        self.assertIn(self.employees[1]["employee_id"], backup_ids)
        self.assertEqual(p_bk["eligible_backups"][0]["fairness_rank"], 1)

        # Publish r1 and create Draft v2 with emp 2 on same slot, then compare both rosters
        from app.services.roster_service import publish_roster

        publish_roster(self.db, rid1)
        r2 = create_roster(self.db, month=2, year=2035, created_by="planner_b")
        rid2 = r2["roster_id"]
        create_roster_entry(
            self.db,
            roster_id=rid2,
            employee_id=self.employees[1]["employee_id"],
            assignment_id=self.employees[1]["assignment_id"],
            roster_date=date(2035, 2, 1),
            schedule_status="Working",
            changed_by="planner_b",
        )

        st_cmp, p_cmp, _ = _asgi_request(
            "GET",
            "/api/rosters/compare",
            params={"left_roster_id": rid1, "right_roster_id": rid2},
        )
        self.assertEqual(st_cmp, 200, msg=p_cmp)
        self.assertEqual(p_cmp["changed_slots_count"], 1)
        self.assertEqual(p_cmp["slot_differences"][0]["date"], "2035-02-01")
        self.assertEqual(p_cmp["slot_differences"][0]["left_employees"], ["Agent Beyond 1"])
        self.assertEqual(p_cmp["slot_differences"][0]["right_employees"], ["Agent Beyond 2"])

        # Same roster comparison returns 400
        st_same, _, _ = _asgi_request(
            "GET",
            "/api/rosters/compare",
            params={"left_roster_id": rid1, "right_roster_id": rid1},
        )
        self.assertEqual(st_same, 400)

        # Strategy simulation compares all 3 strategies cleanly without writing DB entries
        st_strat, p_strat, _ = _asgi_request(
            "GET",
            "/api/roster/compare-strategies",
            params={"roster_id": rid2},
        )
        self.assertEqual(st_strat, 200, msg=p_strat)
        self.assertEqual(len(p_strat["strategies"]), 3)
        self.assertEqual(p_strat["strategies"][0]["strategy_key"], "baseline_fairness")
        self.assertGreaterEqual(p_strat["strategies"][0]["total_assigned_staff"], 28)
        self.assertEqual(
            p_strat["strategies"][0]["total_required_staff"],
            p_strat["strategies"][0]["total_assigned_staff"]
            + p_strat["strategies"][0]["total_shortage"],
        )
        self.assertEqual(p_strat["strategies"][1]["strategy_key"], "fair_rotating_offs")
        self.assertEqual(p_strat["strategies"][2]["strategy_key"], "preference_weighted")
        self.assertGreaterEqual(len(p_strat["employee_breakdown"]), 4)

    def test_step3_fair_weekly_off_rotation_and_balancer(self) -> None:
        # 1. Fair rotating preview + commit for March 2035
        r3 = create_roster(self.db, month=3, year=2035, created_by="fair_planner")
        rid3 = r3["roster_id"]

        st_prev, p_prev, _ = _asgi_request(
            "GET",
            "/api/roster/monthly-preview",
            params={
                "month": 3,
                "year": 2035,
                "roster_id": rid3,
                "weekly_off_mode": "fair_rotating",
                "weekly_offs_per_week": 1,
            },
        )
        self.assertEqual(st_prev, 200, msg=p_prev)
        self.assertEqual(p_prev["weekly_off_mode"], "fair_rotating")
        self.assertGreater(p_prev["weekly_off_equity"]["total_rotating_rest_days"], 0)

        st_gen, p_gen, _ = _asgi_request(
            "POST",
            f"/api/rosters/{rid3}/generate",
            json_body={
                "weekly_off_mode": "fair_rotating",
                "weekly_offs_per_week": 1,
                "changed_by": "fair_planner",
            },
        )
        self.assertEqual(st_gen, 200, msg=p_gen)
        self.assertEqual(p_gen["weekly_off_mode"], "fair_rotating")
        self.assertGreater(p_gen["created_entries_count"], 0)

        # Weekly off equity report (scoped to test process) & validation passes cleanly with 0 errors
        st_eq, p_eq, _ = _asgi_request(
            "GET",
            f"/api/rosters/{rid3}/weekly-off-equity",
            params={"process_id": self.proc_id},
        )
        self.assertEqual(st_eq, 200, msg=p_eq)
        self.assertGreaterEqual(p_eq["equity_score"], 75, msg=p_eq)
        self.assertEqual(len(p_eq["employees"]), 4)

        st_val, p_val, _ = _asgi_request(
            "POST",
            "/api/roster/validate-monthly",
            params={"roster_id": rid3, "validated_by": "qa"},
        )
        self.assertEqual(st_val, 200, msg=p_val)
        self.assertEqual(p_val["error_count"], 0)

        # 2. Fair round-robin weekly-off availability balancer preview & apply
        st_bal_prev, p_bal_prev, _ = _asgi_request(
            "POST",
            "/api/operational/availability/fair-weekly-offs",
            json_body={
                "effective_from": "2035-04-01",
                "process_id": self.proc_id,
                "weekly_offs_per_week": 2,
                "apply": False,
            },
        )
        self.assertEqual(st_bal_prev, 200, msg=p_bal_prev)
        self.assertFalse(p_bal_prev["applied"])
        self.assertEqual(p_bal_prev["employee_count"], 4)

        st_bal_apply, p_bal_apply, _ = _asgi_request(
            "POST",
            "/api/operational/availability/fair-weekly-offs",
            json_body={
                "effective_from": "2035-04-01",
                "process_id": self.proc_id,
                "weekly_offs_per_week": 1,
                "apply": True,
            },
        )
        self.assertEqual(st_bal_apply, 200, msg=p_bal_apply)
        self.assertTrue(p_bal_apply["applied"])
        off_days_assigned = [plan["off_days"][0] for plan in p_bal_apply["employee_plans"]]
        self.assertEqual(len(set(off_days_assigned)), 4)

    def test_step4_preference_crud_and_preference_weighted_scheduling(self) -> None:
        e1 = self.employees[0]["employee_id"]
        # Upsert preference for emp 1: avoid Mondays (1), prefer Sundays off (0)
        st_put, p_put, _ = _asgi_request(
            "PUT",
            f"/api/employees/{e1}/preferences",
            json_body={
                "preferred_process_id": self.proc_id,
                "preferred_shift_start": "09:00:00",
                "preferred_shift_end": "18:00:00",
                "preferred_off_days": [0],
                "avoid_days": [1],
                "max_consecutive_days": 5,
                "notes": "Prefers Sunday off and morning queue",
            },
        )
        self.assertEqual(st_put, 200, msg=p_put)
        self.assertEqual(p_put["employee_id"], e1)
        self.assertEqual(p_put["avoid_days"], [1])

        st_list, p_list, _ = _asgi_request(
            "GET",
            "/api/preferences",
            params={"employee_id": e1},
        )
        self.assertEqual(st_list, 200, msg=p_list)
        self.assertEqual(p_list["total_count"], 1)

        # Preview with use_preferences=True honors preferences softly without understaffing
        r4 = create_roster(self.db, month=5, year=2035, created_by="pref_planner")
        st_prev, p_prev, _ = _asgi_request(
            "GET",
            "/api/roster/monthly-preview",
            params={
                "month": 5,
                "year": 2035,
                "roster_id": r4["roster_id"],
                "weekly_off_mode": "fair_rotating",
                "use_preferences": "true",
            },
        )
        self.assertEqual(st_prev, 200, msg=p_prev)
        self.assertTrue(p_prev["use_preferences"])
        self.assertIsNotNone(p_prev["preference_fit_pct"])
        self.assertGreaterEqual(p_prev["preference_fit_pct"], 80.0)

        # Clean up via DELETE
        st_del, _, _ = _asgi_request("DELETE", f"/api/employees/{e1}/preferences")
        self.assertEqual(st_del, 200)
        st_404, _, _ = _asgi_request("GET", f"/api/employees/{e1}/preferences")
        self.assertEqual(st_404, 404)

    def test_step5_auto_regeneration_on_leave_and_availability_changes(self) -> None:
        e1 = self.employees[0]["employee_id"]
        a1 = self.employees[0]["assignment_id"]
        e2 = self.employees[1]["employee_id"]
        a2 = self.employees[1]["assignment_id"]

        r5 = create_roster(self.db, month=6, year=2035, created_by="regen_tester")
        rid5 = r5["roster_id"]
        ent1 = create_roster_entry(
            self.db,
            roster_id=rid5,
            employee_id=e1,
            assignment_id=a1,
            roster_date=date(2035, 6, 5),
            schedule_status="Working",
            shift_start=time(9, 0),
            shift_end=time(18, 0),
            changed_by="regen_tester",
        )
        ent2 = create_roster_entry(
            self.db,
            roster_id=rid5,
            employee_id=e2,
            assignment_id=a2,
            roster_date=date(2035, 6, 6),  # Wednesday pg_dow=3
            schedule_status="Working",
            changed_by="regen_tester",
        )

        # Create pending leave for emp 1 on 2035-06-05
        st_lv, p_lv, _ = _asgi_request(
            "POST",
            "/api/leaves",
            json_body={
                "employee_id": e1,
                "start_date": "2035-06-05",
                "end_date": "2035-06-05",
                "leave_type": "Casual",
                "status": "Pending",
            },
        )
        self.assertEqual(st_lv, 201, msg=p_lv)
        leave_id = p_lv["leave_id"]

        # Approve leave -> auto-regenerates slot to a backup employee
        st_app, p_app, _ = _asgi_request(
            "PATCH",
            f"/api/leaves/{leave_id}",
            json_body={"status": "Approved", "approved_by": "ops_lead"},
        )
        self.assertEqual(st_app, 200, msg=p_app)
        regen = p_app.get("auto_regeneration")
        self.assertIsNotNone(regen)
        self.assertTrue(regen["triggered"])
        self.assertEqual(len(regen["replaced_slots"]), 1)
        rep = regen["replaced_slots"][0]
        self.assertEqual(rep["vacated_entry_id"], ent1["entry_id"])
        self.assertNotEqual(rep["replacement_employee_id"], e1)

        # Old entry is now 'Leave' and new replacement entry is 'Working' with shift inherited
        old_status = self.db.execute(
            text("SELECT schedule_status FROM roster_entries WHERE entry_id = :eid"),
            {"eid": ent1["entry_id"]},
        ).scalar_one()
        self.assertEqual(old_status, "Leave")
        new_row = (
            self.db.execute(
                text(
                    "SELECT schedule_status, shift_start, is_manual_change FROM roster_entries WHERE entry_id = :eid"
                ),
                {"eid": rep["replacement_entry_id"]},
            )
            .mappings()
            .one()
        )
        self.assertEqual(new_row["schedule_status"], "Working")
        self.assertEqual(new_row["shift_start"], time(9, 0))
        self.assertFalse(new_row["is_manual_change"])

        # Switch Emp 2 Wednesday rule to 'Weekly Off' -> auto-regenerates ent2 cleanly
        av_id = int(
            self.db.execute(
                text(
                    "SELECT availability_id FROM employee_availability "
                    "WHERE employee_id = :eid AND day_of_week = 3 LIMIT 1"
                ),
                {"eid": e2},
            ).scalar_one()
        )
        st_av, p_av, _ = _asgi_request(
            "PATCH",
            f"/api/employee-availability/{av_id}",
            json_body={"availability_type": "Weekly Off"},
        )
        self.assertEqual(st_av, 200, msg=p_av)
        self.assertIsNotNone(p_av.get("auto_regeneration"))
        self.assertEqual(len(p_av["auto_regeneration"]["replaced_slots"]), 1)
        self.assertEqual(p_av["auto_regeneration"]["replaced_slots"][0]["vacated_entry_id"], ent2["entry_id"])

        # Validate both regenerated dates -> 0 errors
        st_v1, p_v1, _ = _asgi_request(
            "POST",
            "/api/roster/validate-daily",
            params={"roster_id": rid5, "roster_date": "2035-06-05"},
        )
        self.assertEqual(st_v1, 200, msg=p_v1)
        self.assertEqual(p_v1["error_count"], 0)

    def test_step6_approval_workflow_and_published_change_notifications(self) -> None:
        e1 = self.employees[0]["employee_id"]
        a1 = self.employees[0]["assignment_id"]
        e2 = self.employees[1]["employee_id"]
        a2 = self.employees[1]["assignment_id"]

        r6 = create_roster(self.db, month=7, year=2035, created_by="ops_coordinator")
        rid6 = r6["roster_id"]
        entry = create_roster_entry(
            self.db,
            roster_id=rid6,
            employee_id=e1,
            assignment_id=a1,
            roster_date=date(2035, 7, 10),
            schedule_status="Working",
            changed_by="ops_coordinator",
        )

        # 1. Submit for Pod Lead approval
        st_sub, p_sub, _ = _asgi_request(
            "POST",
            f"/api/rosters/{rid6}/submit-approval",
            json_body={"submitted_by": "Planner A", "comments": "Ready for Pod review"},
        )
        self.assertEqual(st_sub, 200, msg=p_sub)
        self.assertEqual(p_sub["roster_status"], "Pending Pod Approval")

        # 2. Pod Lead rejects once -> goes back to Draft
        st_rej, p_rej, _ = _asgi_request(
            "POST",
            f"/api/rosters/{rid6}/pod-approve",
            json_body={"decision": "Rejected", "reviewer_name": "Pod Lead 1", "comments": "Need check"},
        )
        self.assertEqual(st_rej, 200, msg=p_rej)
        self.assertEqual(p_rej["roster_status"], "Draft")

        # 3. Re-submit -> Pod Lead Approves -> Ops Manager Approves -> Publish -> Approved transition works
        st_sub2, _, _ = _asgi_request("POST", f"/api/rosters/{rid6}/submit-approval")
        self.assertEqual(st_sub2, 200)

        st_pod, p_pod, _ = _asgi_request(
            "POST",
            f"/api/rosters/{rid6}/pod-approve",
            json_body={"decision": "Approved", "reviewer_name": "Pod Lead 1"},
        )
        self.assertEqual(st_pod, 200, msg=p_pod)
        self.assertEqual(p_pod["roster_status"], "Pending Ops Approval")

        st_ops, p_ops, _ = _asgi_request(
            "POST",
            f"/api/rosters/{rid6}/ops-approve",
            json_body={"decision": "Approved", "reviewer_name": "Ops Manager 1"},
        )
        self.assertEqual(st_ops, 200, msg=p_ops)
        self.assertEqual(p_ops["roster_status"], "Approved")

        st_pub, p_pub, _ = _asgi_request("POST", f"/api/rosters/{rid6}/publish")
        self.assertEqual(st_pub, 200, msg=p_pub)
        self.assertEqual(p_pub["previous_status"], "Approved")
        self.assertEqual(p_pub["roster_status"], "Published")

        st_hist, p_hist, _ = _asgi_request("GET", f"/api/rosters/{rid6}/approvals")
        self.assertEqual(st_hist, 200, msg=p_hist)
        self.assertGreaterEqual(len(p_hist["approvals"]), 3)

        # 4. Controlled amendment on Published roster + Leave conflict on Published roster emit Notifications
        st_amd, p_amd, _ = _asgi_request(
            "POST",
            f"/api/rosters/{rid6}/amend",
            json_body={
                "entry_id": entry["entry_id"],
                "new_employee_id": e2,
                "new_assignment_id": a2,
                "reason": "Medical emergency coverage",
                "changed_by": "Ops Director",
            },
        )
        self.assertEqual(st_amd, 200, msg=p_amd)
        self.assertEqual(p_amd["employee_id"], e2)
        self.assertEqual(p_amd["notification"]["event_type"], "PUBLISHED_ROSTER_AMENDED")

        # Notifications API returns unread notifications and supports marking read
        st_notif, p_notif, _ = _asgi_request("GET", "/api/notifications")
        self.assertEqual(st_notif, 200, msg=p_notif)
        self.assertGreaterEqual(p_notif["unread_count"], 1)
        nid = p_amd["notification"]["notification_id"]
        st_read, p_read, _ = _asgi_request("PATCH", f"/api/notifications/{nid}/read")
        self.assertEqual(st_read, 200, msg=p_read)
        self.assertTrue(p_read["is_read"])

    def test_step7_ai_conflict_explainer_and_validation_advisor(self) -> None:
        e1 = self.employees[0]["employee_id"]
        a1 = self.employees[0]["assignment_id"]
        r7 = create_roster(self.db, month=8, year=2035, created_by="explainer_tester")
        rid7 = r7["roster_id"]
        create_roster_entry(
            self.db,
            roster_id=rid7,
            employee_id=e1,
            assignment_id=a1,
            roster_date=date(2035, 8, 12),
            schedule_status="Working",
            changed_by="explainer_tester",
        )
        # Insert an Approved leave directly to simulate an existing conflict before validation
        self.db.execute(
            text(
                """
                INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status, approved_by)
                VALUES (:eid, DATE '2035-08-12', DATE '2035-08-12', 'Sick', 'Approved', 'Lead')
                """
            ),
            {"eid": e1},
        )
        st_val, p_val, _ = _asgi_request(
            "POST",
            "/api/roster/validate-daily",
            params={"roster_id": rid7, "roster_date": "2035-08-12", "validated_by": "qa"},
        )
        self.assertEqual(st_val, 200, msg=p_val)
        self.assertGreater(p_val["error_count"], 0)
        cid = p_val["conflicts"][0]["conflict_id"]
        vid = p_val["validation_id"]

        st_exp, p_exp, _ = _asgi_request("GET", f"/api/roster/conflicts/{cid}/explain")
        self.assertEqual(st_exp, 200, msg=p_exp)
        self.assertEqual(p_exp["conflict_id"], cid)
        self.assertIn("Sick", p_exp["root_cause_explanation"])
        self.assertIn("simple_explanation", p_exp)
        self.assertIn("what_happened", p_exp["simple_explanation"])
        self.assertIn("what_to_do_next", p_exp["simple_explanation"])
        self.assertGreater(len(p_exp["recommended_actions"]), 0)
        self.assertGreater(len(p_exp["backup_candidates"]), 0)

        st_run, p_run, _ = _asgi_request("POST", f"/api/roster/validation/{vid}/explain")
        self.assertEqual(st_run, 200, msg=p_run)
        self.assertEqual(p_run["validation_id"], vid)
        self.assertGreater(p_run["conflict_count"], 0)
        self.assertEqual(p_run["generation_mode"], "rule_engine")

        # Verify Groq API path when GROQ_API_KEY is configured (without real network calls)
        captured_requests: list[tuple[str, dict[str, str], dict]] = []

        class _FakeGroqResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self) -> bytes:
                return json.dumps(
                    {
                        "choices": [
                            {
                                "message": {
                                    "content": "Agent Beyond 1 has Approved Sick leave; reassign to top backup."
                                }
                            }
                        ]
                    }
                ).encode("utf-8")

        def _fake_urlopen(req, timeout=8):  # noqa: ARG001
            hdrs = {k.lower(): v for k, v in req.header_items()}
            body = json.loads(req.data.decode("utf-8"))
            captured_requests.append((req.full_url, hdrs, body))
            return _FakeGroqResp()

        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "gsk_test_mock_key"}, clear=False),
            patch(
                "app.services.roster_enhancements_service.urllib.request.urlopen",
                side_effect=_fake_urlopen,
            ),
        ):
            st_gq, p_gq, _ = _asgi_request("GET", f"/api/roster/conflicts/{cid}/explain")
            self.assertEqual(st_gq, 200, msg=p_gq)
            self.assertEqual(p_gq["generation_mode"], "groq")
            self.assertIn("Approved Sick leave", p_gq["ai_summary"])

            st_gqr, p_gqr, _ = _asgi_request("POST", f"/api/roster/validation/{vid}/explain")
            self.assertEqual(st_gqr, 200, msg=p_gqr)
            self.assertEqual(p_gqr["generation_mode"], "groq")
            self.assertIn("Approved Sick leave", p_gqr["ai_summary"])

        self.assertEqual(len(captured_requests), 2)
        self.assertEqual(
            captured_requests[0][0], "https://api.groq.com/openai/v1/chat/completions"
        )
        self.assertEqual(captured_requests[0][1]["authorization"], "Bearer gsk_test_mock_key")
        self.assertEqual(captured_requests[0][2]["model"], "llama-3.3-70b-versatile")

        # AI status endpoint reflects configuration cleanly without leaking secrets
        with patch.dict(os.environ, {"GROQ_API_KEY": "", "GEMINI_API_KEY": ""}, clear=False):
            st_off, p_off, _ = _asgi_request("GET", "/api/roster/ai-status")
            self.assertEqual(st_off, 200, msg=p_off)
            self.assertFalse(p_off["ai_configured"])
            self.assertFalse(p_off["groq_configured"])
            self.assertEqual(p_off["provider"], "rule_engine")

        with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_test_status"}, clear=False):
            st_on, p_on, _ = _asgi_request("GET", "/api/roster/ai-status")
            self.assertEqual(st_on, 200, msg=p_on)
            self.assertTrue(p_on["ai_configured"])
            self.assertTrue(p_on["groq_configured"])
            self.assertEqual(p_on["provider"], "groq")
            self.assertEqual(p_on["model"], "llama-3.3-70b-versatile")
            self.assertNotIn("gsk_test_status", json.dumps(p_on))

        # Roster-level plain-English AI analysis (offline Rule Engine + Groq AI mocked)
        with patch.dict(os.environ, {"GROQ_API_KEY": "", "GEMINI_API_KEY": ""}, clear=False):
            st_an_off, p_an_off, _ = _asgi_request("GET", f"/api/rosters/{rid7}/ai-analysis")
            self.assertEqual(st_an_off, 200, msg=p_an_off)
            self.assertEqual(p_an_off["roster_id"], rid7)
            self.assertEqual(p_an_off["generation_mode"], "rule_engine")
            self.assertTrue(p_an_off["headline"])
            self.assertGreater(len(p_an_off["strengths"]), 0)
            self.assertGreater(len(p_an_off["step_by_step_next_actions"]), 0)

        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "gsk_test_analysis"}, clear=False),
            patch(
                "app.services.roster_enhancements_service.urllib.request.urlopen",
                side_effect=_fake_urlopen,
            ),
        ):
            st_an_gq, p_an_gq, _ = _asgi_request("GET", f"/api/rosters/{rid7}/ai-analysis")
            self.assertEqual(st_an_gq, 200, msg=p_an_gq)
            self.assertEqual(p_an_gq["generation_mode"], "groq")
            self.assertTrue(p_an_gq["ai_summary"])

    def test_step8_ops_manager_rule_authentication(self) -> None:
        # 1. Missing or invalid bearer token is rejected
        st_unauth, _, _ = _asgi_request("GET", "/api/auth/me")
        self.assertEqual(st_unauth, 401)
        st_bad_tok, _, _ = _asgi_request(
            "GET",
            "/api/auth/me",
            extra_headers={"Authorization": "Bearer invalid.token.sig"},
        )
        self.assertEqual(st_bad_tok, 401)

        # 2. Fixed credentials demo endpoint returns configured backend rule account
        st_demo, p_demo, _ = _asgi_request("GET", "/api/auth/demo-credentials")
        self.assertEqual(st_demo, 200, msg=p_demo)
        self.assertEqual(p_demo["role"], "Operations Manager")
        self.assertTrue(p_demo["username"])
        self.assertTrue(p_demo["password"])

        # 3. Wrong password rejected with 401
        st_bad_pw, _, _ = _asgi_request(
            "POST",
            "/api/auth/login",
            json_body={"username": p_demo["username"], "password": "WrongPassword!"},
        )
        self.assertEqual(st_bad_pw, 401)

        # 4. Valid fixed credentials return signed bearer token verified by /api/auth/me
        st_ok, p_ok, _ = _asgi_request(
            "POST",
            "/api/auth/login",
            json_body={"username": p_demo["username"], "password": p_demo["password"]},
        )
        self.assertEqual(st_ok, 200, msg=p_ok)
        self.assertEqual(p_ok["token_type"], "bearer")
        self.assertEqual(p_ok["user"]["role"], "Operations Manager")
        token = p_ok["access_token"]

        st_me, p_me, _ = _asgi_request(
            "GET",
            "/api/auth/me",
            extra_headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(st_me, 200, msg=p_me)
        self.assertTrue(p_me["authenticated"])
        self.assertEqual(p_me["user"]["username"], p_demo["username"])

        st_out, _, _ = _asgi_request("POST", "/api/auth/logout")
        self.assertEqual(st_out, 200)


if __name__ == "__main__":
    unittest.main()
