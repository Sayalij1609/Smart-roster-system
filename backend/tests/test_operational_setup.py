import asyncio
import json
import os
import sys
import unittest
from pathlib import Path
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402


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


class OperationalSetupApiTests(unittest.TestCase):
    """Comprehensive Phase 7 tests for operational setup APIs and Module 1/2 integration."""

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
        self.db.execute(text("SELECT 1")).scalar_one()

        def _override_get_db():
            yield self.db

        self._prev_overrides = dict(app.dependency_overrides)
        app.dependency_overrides[get_db] = _override_get_db

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self._prev_overrides)
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def _create_scheduler_fixture(self, tag: str) -> dict[str, int]:
        self.db.execute(
            text(
                "UPDATE rosters SET status = 'Archived' "
                "WHERE month = 3 AND year = 2031 AND status = 'Draft'"
            )
        )
        next_ver = int(
            self.db.execute(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM rosters "
                    "WHERE month = 3 AND year = 2031"
                )
            ).scalar_one()
        )
        roster_id = int(
            self.db.execute(
                text(
                    "INSERT INTO rosters (month, year, version, status, created_by) "
                    "VALUES (3, 2031, :v, 'Draft', 'test_operational_setup') RETURNING roster_id"
                ),
                {"v": next_ver},
            ).scalar_one()
        )
        _, brand = _asgi_request(
            "POST",
            "/api/brands",
            json_body={"brand_code": f"P7B_{tag}", "brand_name": f"P7 Brand {tag}"},
        )
        _, proc = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand["brand_id"],
                "process_code": f"P7P_{tag}",
                "process_name": f"P7 Process {tag}",
            },
        )
        _, emp = _asgi_request(
            "POST",
            "/api/employees",
            json_body={
                "employee_code": f"P7E_{tag}",
                "full_name": f"P7 Employee {tag}",
            },
        )
        _asgi_request(
            "POST",
            "/api/employee-assignments",
            json_body={
                "employee_id": emp["employee_id"],
                "brand_id": brand["brand_id"],
                "process_id": proc["process_id"],
                "start_date": "2031-01-01",
            },
        )
        day_rules = [
            {
                "day_of_week": dow,
                "is_operational": dow != 0,
                "minimum_staff": 0 if dow == 0 else 2,
            }
            for dow in range(7)
        ]
        _, rule = _asgi_request(
            "POST",
            "/api/process-rules",
            json_body={
                "process_id": proc["process_id"],
                "operating_type": "Weekly",
                "effective_from": "2031-01-01",
                "day_rules": day_rules,
            },
        )
        days = [
            {
                "day_of_week": dow,
                "availability_type": "Weekly Off" if dow == 0 else "Available",
            }
            for dow in range(7)
        ]
        _asgi_request(
            "POST",
            "/api/employee-availability/weekly-setup",
            json_body={
                "employee_id": emp["employee_id"],
                "effective_from": "2031-01-01",
                "days": days,
            },
        )
        return {
            "roster_id": roster_id,
            "brand_id": brand["brand_id"],
            "process_id": proc["process_id"],
            "employee_id": emp["employee_id"],
            "rule_id": rule["rule_id"],
        }

    def test_seed_list_endpoints_return_paginated_contracts(self) -> None:
        endpoints = (
            "/api/employee-availability",
            "/api/leaves",
            "/api/comp-offs",
            "/api/holiday-calendars",
            "/api/public-holidays",
            "/api/holiday-calendar-brands",
            "/api/process-rules",
        )
        for endpoint in endpoints:
            code, payload = _asgi_request(
                "GET", endpoint, params={"page": 1, "page_size": 10}
            )
            self.assertEqual(code, 200, msg=f"{endpoint} failed: {payload}")
            for key in (
                "page",
                "page_size",
                "total_count",
                "total_pages",
                "has_next",
                "has_previous",
                "items",
                "message",
            ):
                self.assertIn(key, payload, msg=f"Missing {key} on {endpoint}")

        bad_leave_code, _ = _asgi_request(
            "GET", "/api/leaves", params={"status": "InvalidStatus"}
        )
        self.assertEqual(bad_leave_code, 400)

        bad_dow_code, _ = _asgi_request(
            "GET", "/api/employee-availability", params={"day_of_week": 9}
        )
        self.assertEqual(bad_dow_code, 422)

    def test_availability_weekly_setup_overlap_and_eligibility(self) -> None:
        fx = self._create_scheduler_fixture("AVAIL")
        emp_id = fx["employee_id"]
        proc_id = fx["process_id"]

        # Monday 2031-03-03 -> employee is Available -> eligible
        st, elig = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-03"},
        )
        self.assertEqual(st, 200, msg=elig)
        self.assertIn(emp_id, [e["employee_id"] for e in elig["eligible_employees"]])

        # Overlapping Monday rule rejected with 409
        ov_code, _ = _asgi_request(
            "POST",
            "/api/employee-availability",
            json_body={
                "employee_id": emp_id,
                "day_of_week": 1,
                "availability_type": "Weekly Off",
                "effective_from": "2031-02-01",
            },
        )
        self.assertEqual(ov_code, 409)

        # Invalid date window rejected with 400
        bad_date_code, _ = _asgi_request(
            "POST",
            "/api/employee-availability",
            json_body={
                "employee_id": emp_id,
                "day_of_week": 1,
                "availability_type": "Weekly Off",
                "effective_from": "2032-01-10",
                "effective_to": "2032-01-01",
            },
        )
        self.assertEqual(bad_date_code, 400)

        # Find Monday availability row & switch to Weekly Off
        _, list_res = _asgi_request(
            "GET",
            "/api/employee-availability",
            params={"employee_id": emp_id, "day_of_week": 1},
        )
        self.assertEqual(list_res["total_count"], 1)
        mon_id = list_res["items"][0]["availability_id"]

        patch_code, patched = _asgi_request(
            "PATCH",
            f"/api/employee-availability/{mon_id}",
            json_body={"availability_type": "Weekly Off"},
        )
        self.assertEqual(patch_code, 200, msg=patched)
        self.assertEqual(patched["availability_type"], "Weekly Off")

        # Now Monday 2031-03-03 excludes employee as weekly off
        _, elig_after = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-03"},
        )
        excluded_map = {e["employee_id"]: e["exclusion_reason"] for e in elig_after["excluded_employees"]}
        self.assertEqual(excluded_map.get(emp_id), "Employee has a weekly off")

        # Expire Monday rule before 2031-03-03 -> excluded with no availability record
        _asgi_request(
            "PATCH",
            f"/api/employee-availability/{mon_id}",
            json_body={"availability_type": "Available", "effective_to": "2031-03-01"},
        )
        _, elig_expired = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-03"},
        )
        excluded_exp = {e["employee_id"]: e["exclusion_reason"] for e in elig_expired["excluded_employees"]}
        self.assertEqual(excluded_exp.get(emp_id), "Employee has no availability record")

        del_code, _ = _asgi_request("DELETE", f"/api/employee-availability/{mon_id}")
        self.assertEqual(del_code, 200)

    def test_leaves_crud_overlap_approval_and_eligibility(self) -> None:
        fx = self._create_scheduler_fixture("LEAVE")
        emp_id = fx["employee_id"]
        proc_id = fx["process_id"]

        # Reject invalid date range
        bad_code, _ = _asgi_request(
            "POST",
            "/api/leaves",
            json_body={
                "employee_id": emp_id,
                "start_date": "2031-03-05",
                "end_date": "2031-03-04",
                "leave_type": "Casual",
            },
        )
        self.assertEqual(bad_code, 400)

        # Create Pending leave on Tuesday 2031-03-04
        c_code, leave = _asgi_request(
            "POST",
            "/api/leaves",
            json_body={
                "employee_id": emp_id,
                "start_date": "2031-03-04",
                "end_date": "2031-03-05",
                "leave_type": "Casual",
                "reason": "Family event",
            },
        )
        self.assertEqual(c_code, 201, msg=leave)
        leave_id = leave["leave_id"]
        self.assertEqual(leave["status"], "Pending")
        self.assertEqual(leave["days_count"], 2)

        # Duplicate overlapping Pending leave blocked with 409
        ov_code, _ = _asgi_request(
            "POST",
            "/api/leaves",
            json_body={
                "employee_id": emp_id,
                "start_date": "2031-03-05",
                "end_date": "2031-03-06",
                "leave_type": "Sick",
            },
        )
        self.assertEqual(ov_code, 409)

        # Pending leave does NOT exclude from eligibility
        _, elig_pending = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-04"},
        )
        self.assertIn(emp_id, [e["employee_id"] for e in elig_pending["eligible_employees"]])

        # Approve leave -> blocks Working eligibility and blocks direct delete
        app_code, approved = _asgi_request(
            "PATCH",
            f"/api/leaves/{leave_id}",
            json_body={"status": "Approved", "approved_by": "Ops Manager"},
        )
        self.assertEqual(app_code, 200, msg=approved)
        self.assertEqual(approved["status"], "Approved")
        self.assertEqual(approved["approved_by"], "Ops Manager")

        _, elig_approved = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-04"},
        )
        excluded_map = {e["employee_id"]: e["exclusion_reason"] for e in elig_approved["excluded_employees"]}
        self.assertEqual(excluded_map.get(emp_id), "Employee is on approved leave")

        del_blocked_code, _ = _asgi_request("DELETE", f"/api/leaves/{leave_id}")
        self.assertEqual(del_blocked_code, 409)

        # Cancel leave -> restores eligibility & allows delete
        cancel_code, _ = _asgi_request(
            "PATCH",
            f"/api/leaves/{leave_id}",
            json_body={"status": "Cancelled"},
        )
        self.assertEqual(cancel_code, 200)

        _, elig_cancelled = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-04"},
        )
        self.assertIn(emp_id, [e["employee_id"] for e in elig_cancelled["eligible_employees"]])

        del_ok_code, _ = _asgi_request("DELETE", f"/api/leaves/{leave_id}")
        self.assertEqual(del_ok_code, 200)

    def test_comp_offs_validation_and_only_approved_off_date_blocks(self) -> None:
        fx = self._create_scheduler_fixture("COFF")
        emp_id = fx["employee_id"]
        proc_id = fx["process_id"]

        # Reject off_date < earned_date
        bad_code, _ = _asgi_request(
            "POST",
            "/api/comp-offs",
            json_body={
                "employee_id": emp_id,
                "earned_date": "2031-03-05",
                "off_date": "2031-03-04",
            },
        )
        self.assertEqual(bad_code, 400)

        # Create Pending comp-off earned Monday 2031-03-03, off Wednesday 2031-03-05
        c_code, comp = _asgi_request(
            "POST",
            "/api/comp-offs",
            json_body={
                "employee_id": emp_id,
                "earned_date": "2031-03-03",
                "off_date": "2031-03-05",
            },
        )
        self.assertEqual(c_code, 201, msg=comp)
        comp_id = comp["comp_off_id"]

        # Duplicate active claim for same earned_date or off_date blocked with 409
        dup_earned, _ = _asgi_request(
            "POST",
            "/api/comp-offs",
            json_body={"employee_id": emp_id, "earned_date": "2031-03-03"},
        )
        self.assertEqual(dup_earned, 409)

        dup_off, _ = _asgi_request(
            "POST",
            "/api/comp-offs",
            json_body={
                "employee_id": emp_id,
                "earned_date": "2031-03-02",
                "off_date": "2031-03-05",
            },
        )
        self.assertEqual(dup_off, 409)

        # Pending comp-off does NOT exclude employee on off_date
        _, elig_pending = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-05"},
        )
        self.assertIn(emp_id, [e["employee_id"] for e in elig_pending["eligible_employees"]])

        # Approve comp-off -> excludes ONLY off_date (2031-03-05), NOT earned_date (2031-03-03)
        app_code, _ = _asgi_request(
            "PATCH",
            f"/api/comp-offs/{comp_id}",
            json_body={"status": "Approved", "approved_by": "Team Lead"},
        )
        self.assertEqual(app_code, 200)

        _, elig_earned = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-03"},
        )
        self.assertIn(emp_id, [e["employee_id"] for e in elig_earned["eligible_employees"]])

        _, elig_off = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-05"},
        )
        excluded_off = {e["employee_id"]: e["exclusion_reason"] for e in elig_off["excluded_employees"]}
        self.assertEqual(excluded_off.get(emp_id), "Employee has an approved comp-off")

        # Delete blocked while Approved (409)
        del_blocked, _ = _asgi_request("DELETE", f"/api/comp-offs/{comp_id}")
        self.assertEqual(del_blocked, 409)

        # Used status stops blocking eligibility; Expired allows delete
        used_code, _ = _asgi_request(
            "PATCH", f"/api/comp-offs/{comp_id}", json_body={"status": "Used"}
        )
        self.assertEqual(used_code, 200)
        _, elig_used = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-05"},
        )
        self.assertIn(emp_id, [e["employee_id"] for e in elig_used["eligible_employees"]])

        _asgi_request("PATCH", f"/api/comp-offs/{comp_id}", json_body={"status": "Expired"})
        del_ok, _ = _asgi_request("DELETE", f"/api/comp-offs/{comp_id}")
        self.assertEqual(del_ok, 200)

    def test_public_holidays_calendars_brand_links_and_eligibility(self) -> None:
        fx = self._create_scheduler_fixture("HOL")
        brand_id = fx["brand_id"]
        proc_id = fx["process_id"]

        # Create Holiday Calendar
        c_code, cal = _asgi_request(
            "POST",
            "/api/holiday-calendars",
            json_body={"calendar_name": "Phase7 Regional Calendar", "description": "Test"},
        )
        self.assertEqual(c_code, 201, msg=cal)
        cal_id = cal["calendar_id"]

        # Duplicate calendar name blocked (409)
        dup_cal, _ = _asgi_request(
            "POST",
            "/api/holiday-calendars",
            json_body={"calendar_name": "phase7 regional calendar"},
        )
        self.assertEqual(dup_cal, 409)

        # Assign calendar to brand
        l_code, link = _asgi_request(
            "POST",
            "/api/holiday-calendar-brands",
            json_body={
                "calendar_id": cal_id,
                "brand_id": brand_id,
                "effective_from": "2031-01-01",
                "effective_to": "2031-12-31",
            },
        )
        self.assertEqual(l_code, 201, msg=link)
        link_id = link["id"]

        # Overlapping brand calendar assignment blocked (409)
        ov_link, _ = _asgi_request(
            "POST",
            "/api/holiday-calendar-brands",
            json_body={
                "calendar_id": cal_id,
                "brand_id": brand_id,
                "effective_from": "2031-06-01",
            },
        )
        self.assertEqual(ov_link, 409)

        # Add public holiday on 2031-03-10
        h_code, hol = _asgi_request(
            "POST",
            "/api/public-holidays",
            json_body={
                "calendar_id": cal_id,
                "holiday_name": "Founders Day",
                "holiday_date": "2031-03-10",
            },
        )
        self.assertEqual(h_code, 201, msg=hol)
        hol_id = hol["holiday_id"]
        self.assertEqual(len(hol["assigned_brands"]), 1)

        # Duplicate holiday on same calendar & date blocked (409)
        dup_h, _ = _asgi_request(
            "POST",
            "/api/public-holidays",
            json_body={
                "calendar_id": cal_id,
                "holiday_name": "Duplicate Day",
                "holiday_date": "2031-03-10",
            },
        )
        self.assertEqual(dup_h, 409)

        # Filter holidays by brand & date range
        flt_code, flt = _asgi_request(
            "GET",
            "/api/public-holidays",
            params={
                "brand_id": brand_id,
                "start_date": "2031-03-01",
                "end_date": "2031-03-31",
            },
        )
        self.assertEqual(flt_code, 200)
        self.assertEqual(flt["total_count"], 1)
        self.assertEqual(flt["items"][0]["holiday_name"], "Founders Day")

        # Module 1 eligibility detects public holiday for brand on 2031-03-10
        _, elig_hol = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-10"},
        )
        self.assertTrue(elig_hol["is_public_holiday"])
        self.assertEqual(elig_hol["holiday_name"], "Founders Day")

        # Deactivate calendar -> public holiday no longer triggers for brand
        _asgi_request(
            "PATCH",
            f"/api/holiday-calendars/{cal_id}",
            json_body={"status": "Inactive"},
        )
        _, elig_inactive_cal = _asgi_request(
            "GET",
            "/api/roster/eligible-employees",
            params={"process_id": proc_id, "roster_date": "2031-03-10"},
        )
        self.assertFalse(elig_inactive_cal["is_public_holiday"])

        # Delete calendar blocked while child records exist (409)
        del_cal_blocked, _ = _asgi_request(
            "DELETE", f"/api/holiday-calendars/{cal_id}"
        )
        self.assertEqual(del_cal_blocked, 409)

        # Cleanup children allows deleting calendar cleanly
        _asgi_request("DELETE", f"/api/public-holidays/{hol_id}")
        _asgi_request("DELETE", f"/api/holiday-calendar-brands/{link_id}")
        del_cal_ok, _ = _asgi_request("DELETE", f"/api/holiday-calendars/{cal_id}")
        self.assertEqual(del_cal_ok, 200)

    def test_process_rules_validation_overlap_and_module2_staffing(self) -> None:
        _, brand = _asgi_request(
            "POST",
            "/api/brands",
            json_body={"brand_code": "P7_PRB", "brand_name": "P7 Rule Brand"},
        )
        _, proc = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand["brand_id"],
                "process_code": "P7_PRP",
                "process_name": "P7 Rule Queue",
            },
        )
        proc_id = proc["process_id"]

        # Closed weekday with minimum_staff > 0 rejected with 400
        bad_closed, _ = _asgi_request(
            "POST",
            "/api/process-rules",
            json_body={
                "process_id": proc_id,
                "effective_from": "2031-04-01",
                "day_rules": [
                    {"day_of_week": 0, "is_operational": False, "minimum_staff": 2}
                ],
            },
        )
        self.assertEqual(bad_closed, 400)

        # Invalid weekday=7 rejected by Pydantic (422)
        bad_dow, _ = _asgi_request(
            "POST",
            "/api/process-rules",
            json_body={
                "process_id": proc_id,
                "effective_from": "2031-04-01",
                "day_rules": [
                    {"day_of_week": 7, "is_operational": True, "minimum_staff": 1}
                ],
            },
        )
        self.assertEqual(bad_dow, 422)

        # Create bounded effective rule for 2031-04-01..2031-04-15 (2031-04-06=Sun, 2031-04-07=Mon)
        c_code, rule = _asgi_request(
            "POST",
            "/api/process-rules",
            json_body={
                "process_id": proc_id,
                "operating_type": "Weekly",
                "effective_from": "2031-04-01",
                "effective_to": "2031-04-15",
                "day_rules": [
                    {"day_of_week": 0, "is_operational": False, "minimum_staff": 0},
                    {"day_of_week": 1, "is_operational": True, "minimum_staff": 4},
                    {"day_of_week": 2, "is_operational": True, "minimum_staff": 3},
                ],
            },
        )
        self.assertEqual(c_code, 201, msg=rule)
        rule_id = rule["rule_id"]
        self.assertEqual(rule["operational_days_count"], 2)

        # Overlapping period blocked (409)
        ov_code, _ = _asgi_request(
            "POST",
            "/api/process-rules",
            json_body={
                "process_id": proc_id,
                "effective_from": "2031-04-10",
                "day_rules": [
                    {"day_of_week": 1, "is_operational": True, "minimum_staff": 2}
                ],
            },
        )
        self.assertEqual(ov_code, 409)

        # Module 2 required staff reflects PG weekday targets
        st_sun, req_sun = _asgi_request(
            "GET",
            "/api/roster/required-staff",
            params={"process_id": proc_id, "roster_date": "2031-04-06"},
        )
        self.assertEqual(st_sun, 200)
        self.assertFalse(req_sun["process_operational"])
        self.assertEqual(req_sun["required_staff"], 0)

        st_mon, req_mon = _asgi_request(
            "GET",
            "/api/roster/required-staff",
            params={"process_id": proc_id, "roster_date": "2031-04-07"},
        )
        self.assertEqual(st_mon, 200)
        self.assertTrue(req_mon["process_operational"])
        self.assertEqual(req_mon["required_staff"], 4)

        # PATCH weekday staffing atomically updates Module 2 calculation
        p_code, updated = _asgi_request(
            "PATCH",
            f"/api/process-rules/{rule_id}",
            json_body={
                "day_rules": [
                    {"day_of_week": 1, "is_operational": True, "minimum_staff": 6},
                    {"day_of_week": 2, "is_operational": False, "minimum_staff": 0},
                ]
            },
        )
        self.assertEqual(p_code, 200, msg=updated)

        _, req_mon_2 = _asgi_request(
            "GET",
            "/api/roster/required-staff",
            params={"process_id": proc_id, "roster_date": "2031-04-07"},
        )
        self.assertEqual(req_mon_2["required_staff"], 6)

        _, req_tue = _asgi_request(
            "GET",
            "/api/roster/required-staff",
            params={"process_id": proc_id, "roster_date": "2031-04-08"},
        )
        self.assertFalse(req_tue["process_operational"])
        self.assertEqual(req_tue["required_staff"], 0)

        # Adjacent non-overlapping future rule allowed (201)
        f_code, future_rule = _asgi_request(
            "POST",
            "/api/process-rules",
            json_body={
                "process_id": proc_id,
                "effective_from": "2031-04-16",
                "day_rules": [
                    {"day_of_week": 1, "is_operational": True, "minimum_staff": 8}
                ],
            },
        )
        self.assertEqual(f_code, 201, msg=future_rule)

        # Delete removes process_day_rules + process_rules atomically
        del_code, _ = _asgi_request("DELETE", f"/api/process-rules/{rule_id}")
        self.assertEqual(del_code, 200)
        missing_code, _ = _asgi_request("GET", f"/api/process-rules/{rule_id}")
        self.assertEqual(missing_code, 404)


if __name__ == "__main__":
    unittest.main()
