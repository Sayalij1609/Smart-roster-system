import asyncio
import json
import os
import sys
import unittest
from datetime import date, time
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


class MasterDataApiTests(unittest.TestCase):
    """Comprehensive Phase 6 integration tests across all 5 master-data entities."""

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
        # Ensure outer SAVEPOINT transaction is active before API requests run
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

    def test_seed_list_endpoints_return_paginated_contracts(self) -> None:
        endpoints = (
            "/api/employees",
            "/api/brands",
            "/api/processes",
            "/api/pods",
            "/api/employee-assignments",
        )
        for endpoint in endpoints:
            status_code, payload = _asgi_request(
                "GET", endpoint, params={"page": 1, "page_size": 10}
            )
            self.assertEqual(status_code, 200, msg=f"{endpoint} failed: {payload}")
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
            self.assertGreaterEqual(payload["total_count"], 1)

        bad_status, bad_payload = _asgi_request(
            "GET", "/api/employees", params={"status": "Archived"}
        )
        self.assertEqual(bad_status, 400)
        self.assertIn("Active", bad_payload["detail"])

    def test_pods_crud_members_and_delete_protection(self) -> None:
        # Create pod
        code, created = _asgi_request(
            "POST",
            "/api/pods",
            json_body={
                "pod_name": "Phase6 Pod Alpha",
                "description": "Night shift coverage team",
            },
        )
        self.assertEqual(code, 201, msg=created)
        pod_id = created["pod_id"]
        self.assertEqual(created["status"], "Active")
        self.assertEqual(created["member_count"], 0)

        # Duplicate pod name rejected case-insensitively with 409
        dup_code, _ = _asgi_request(
            "POST",
            "/api/pods",
            json_body={"pod_name": "phase6 pod alpha"},
        )
        self.assertEqual(dup_code, 409)

        # Assign an employee into this pod and check pod detail members[]
        emp_code, created_emp = _asgi_request(
            "POST",
            "/api/employees",
            json_body={
                "employee_code": "P6_POD_E1",
                "full_name": "Pod Member One",
                "pod_id": pod_id,
            },
        )
        self.assertEqual(emp_code, 201, msg=created_emp)
        emp_id = created_emp["employee_id"]

        detail_code, detail = _asgi_request("GET", f"/api/pods/{pod_id}")
        self.assertEqual(detail_code, 200, msg=detail)
        self.assertEqual(detail["member_count"], 1)
        self.assertEqual(len(detail["members"]), 1)
        self.assertEqual(detail["members"][0]["employee_id"], emp_id)

        # Deleting pod with assigned member fails with 409
        del_blocked_code, del_blocked = _asgi_request(
            "DELETE", f"/api/pods/{pod_id}"
        )
        self.assertEqual(del_blocked_code, 409, msg=del_blocked)

        # Deactivate works cleanly
        patch_code, patched = _asgi_request(
            "PATCH",
            f"/api/pods/{pod_id}",
            json_body={"status": "Inactive", "description": None},
        )
        self.assertEqual(patch_code, 200, msg=patched)
        self.assertEqual(patched["status"], "Inactive")
        self.assertIsNone(patched["description"])

        # Unassign member and clean up pod via DELETE
        unassign_code, _ = _asgi_request(
            "PATCH",
            f"/api/employees/{emp_id}",
            json_body={"pod_id": None},
        )
        self.assertEqual(unassign_code, 200)

        del_ok_code, _ = _asgi_request("DELETE", f"/api/pods/{pod_id}")
        self.assertEqual(del_ok_code, 200)

        missing_code, _ = _asgi_request("GET", f"/api/pods/{pod_id}")
        self.assertEqual(missing_code, 404)

    def test_brands_and_processes_crud_fk_and_protection(self) -> None:
        # Create brand A and brand B
        c1, brand_a = _asgi_request(
            "POST",
            "/api/brands",
            json_body={
                "brand_code": "P6B_ALPHA",
                "brand_name": "Phase6 Alpha Brand",
                "description": "Primary test brand",
            },
        )
        self.assertEqual(c1, 201, msg=brand_a)
        brand_a_id = brand_a["brand_id"]

        c2, brand_b = _asgi_request(
            "POST",
            "/api/brands",
            json_body={
                "brand_code": "P6B_BETA",
                "brand_name": "Phase6 Beta Brand",
            },
        )
        self.assertEqual(c2, 201, msg=brand_b)
        brand_b_id = brand_b["brand_id"]

        # Duplicate brand code rejected with 409
        dup_code, _ = _asgi_request(
            "POST",
            "/api/brands",
            json_body={"brand_code": "p6b_alpha", "brand_name": "Another Name"},
        )
        self.assertEqual(dup_code, 409)

        # Create process under brand A
        p_code, proc_a = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand_a_id,
                "process_code": "CHAT_SUP",
                "process_name": "Chat Support",
            },
        )
        self.assertEqual(p_code, 201, msg=proc_a)
        proc_a_id = proc_a["process_id"]

        # Duplicate process code under same brand fails (409), same code on brand B succeeds (201)
        dup_proc_code, _ = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand_a_id,
                "process_code": "chat_sup",
                "process_name": "Different Name",
            },
        )
        self.assertEqual(dup_proc_code, 409)

        other_proc_code, proc_b = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand_b_id,
                "process_code": "CHAT_SUP",
                "process_name": "Chat Support",
            },
        )
        self.assertEqual(other_proc_code, 201, msg=proc_b)

        # Search + brand filter returns matching process
        list_code, list_res = _asgi_request(
            "GET",
            "/api/processes",
            params={"brand_id": brand_a_id, "search": "CHAT_SUP"},
        )
        self.assertEqual(list_code, 200)
        self.assertEqual(list_res["total_count"], 1)
        self.assertEqual(list_res["items"][0]["process_id"], proc_a_id)

        # Cannot delete brand while processes exist
        del_brand_blocked, _ = _asgi_request(
            "DELETE", f"/api/brands/{brand_a_id}"
        )
        self.assertEqual(del_brand_blocked, 409)

        # Cannot create Active process under Inactive brand
        inact_brand_code, _ = _asgi_request(
            "PATCH",
            f"/api/brands/{brand_a_id}",
            json_body={"status": "Inactive"},
        )
        self.assertEqual(inact_brand_code, 200)

        inact_proc_code, _ = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand_a_id,
                "process_code": "VOICE_IN",
                "process_name": "Inbound Voice",
            },
        )
        self.assertEqual(inact_proc_code, 400)

        # Clean delete process then brand
        del_proc_ok, _ = _asgi_request("DELETE", f"/api/processes/{proc_a_id}")
        self.assertEqual(del_proc_ok, 200)
        del_brand_ok, _ = _asgi_request("DELETE", f"/api/brands/{brand_a_id}")
        self.assertEqual(del_brand_ok, 200)

    def test_employees_crud_validation_and_assignments_lifecycle(self) -> None:
        # Setup brand + two processes + pod
        _, brand_1 = _asgi_request(
            "POST",
            "/api/brands",
            json_body={"brand_code": "P6_BR1", "brand_name": "P6 Brand One"},
        )
        _, brand_2 = _asgi_request(
            "POST",
            "/api/brands",
            json_body={"brand_code": "P6_BR2", "brand_name": "P6 Brand Two"},
        )
        _, proc_1 = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand_1["brand_id"],
                "process_code": "P6P1",
                "process_name": "Process One",
            },
        )
        _, proc_2 = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand_2["brand_id"],
                "process_code": "P6P2",
                "process_name": "Process Two",
            },
        )
        _, pod = _asgi_request(
            "POST",
            "/api/pods",
            json_body={"pod_name": "P6 Assignment Pod"},
        )

        # Multiple employees with email=None should succeed
        e1_code, emp1 = _asgi_request(
            "POST",
            "/api/employees",
            json_body={
                "employee_code": "P6E01",
                "full_name": "Asha Nair",
                "email": "asha.nair@example.com",
                "phone": "+91-9811111111",
                "joining_date": "2026-10-01",
                "pod_id": pod["pod_id"],
            },
        )
        self.assertEqual(e1_code, 201, msg=emp1)

        e2_code, emp2 = _asgi_request(
            "POST",
            "/api/employees",
            json_body={
                "employee_code": "P6E02",
                "full_name": "Vikram Rao",
                "email": None,
            },
        )
        self.assertEqual(e2_code, 201, msg=emp2)

        e3_code, emp3 = _asgi_request(
            "POST",
            "/api/employees",
            json_body={
                "employee_code": "P6E03",
                "full_name": "Meera Sen",
                "email": None,
            },
        )
        self.assertEqual(e3_code, 201, msg=emp3)

        # Duplicate email rejected (409)
        dup_email_code, _ = _asgi_request(
            "POST",
            "/api/employees",
            json_body={
                "employee_code": "P6E04",
                "full_name": "Dup Email",
                "email": "ASHA.NAIR@example.com",
            },
        )
        self.assertEqual(dup_email_code, 409)

        # Extra disallowed fields rejected by Pydantic (422)
        extra_field_code, _ = _asgi_request(
            "POST",
            "/api/employees",
            json_body={
                "employee_code": "P6E05",
                "full_name": "Extra",
                "unknown_col": 123,
            },
        )
        self.assertEqual(extra_field_code, 422)

        # Reject assignment when end_date < start_date (400)
        bad_date_code, bad_date = _asgi_request(
            "POST",
            "/api/employee-assignments",
            json_body={
                "employee_id": emp1["employee_id"],
                "brand_id": brand_1["brand_id"],
                "process_id": proc_1["process_id"],
                "start_date": "2027-01-10",
                "end_date": "2027-01-05",
            },
        )
        self.assertEqual(bad_date_code, 400, msg=bad_date)

        # Reject assignment with mismatched (process_id, brand_id) (400)
        mismatch_code, mismatch = _asgi_request(
            "POST",
            "/api/employee-assignments",
            json_body={
                "employee_id": emp1["employee_id"],
                "brand_id": brand_1["brand_id"],
                "process_id": proc_2["process_id"],
                "start_date": "2027-01-01",
            },
        )
        self.assertEqual(mismatch_code, 400, msg=mismatch)

        # Create valid assignment
        assign_code, assignment = _asgi_request(
            "POST",
            "/api/employee-assignments",
            json_body={
                "employee_id": emp1["employee_id"],
                "brand_id": brand_1["brand_id"],
                "process_id": proc_1["process_id"],
                "start_date": "2027-01-01",
                "end_date": "2027-06-30",
            },
        )
        self.assertEqual(assign_code, 201, msg=assignment)
        assign_id = assignment["assignment_id"]
        self.assertEqual(assignment["employee_code"], "P6E01")
        self.assertEqual(assignment["process_code"], "P6P1")

        # Cannot move process 1 to brand 2 while assignment exists (409)
        move_proc_code, _ = _asgi_request(
            "PATCH",
            f"/api/processes/{proc_1['process_id']}",
            json_body={"brand_id": brand_2["brand_id"]},
        )
        self.assertEqual(move_proc_code, 409)

        # Cannot delete employee while assignment exists (409)
        del_emp_blocked, _ = _asgi_request(
            "DELETE", f"/api/employees/{emp1['employee_id']}"
        )
        self.assertEqual(del_emp_blocked, 409)

        # Patch assignment: clear end_date and deactivate
        patch_assign_code, patched_assign = _asgi_request(
            "PATCH",
            f"/api/employee-assignments/{assign_id}",
            json_body={"end_date": None, "status": "Inactive"},
        )
        self.assertEqual(patch_assign_code, 200, msg=patched_assign)
        self.assertIsNone(patched_assign["end_date"])
        self.assertEqual(patched_assign["status"], "Inactive")

        # Delete unreferenced assignment succeeds, then unreferenced employee delete succeeds
        del_assign_ok, _ = _asgi_request(
            "DELETE", f"/api/employee-assignments/{assign_id}"
        )
        self.assertEqual(del_assign_ok, 200)

        del_emp_ok, _ = _asgi_request(
            "DELETE", f"/api/employees/{emp1['employee_id']}"
        )
        self.assertEqual(del_emp_ok, 200)

    def test_delete_assignment_blocked_when_roster_entries_exist(self) -> None:
        _, brand = _asgi_request(
            "POST",
            "/api/brands",
            json_body={"brand_code": "P6_RBLK", "brand_name": "P6 Roster Block"},
        )
        _, proc = _asgi_request(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand["brand_id"],
                "process_code": "P6_RP",
                "process_name": "P6 Roster Queue",
            },
        )
        _, emp = _asgi_request(
            "POST",
            "/api/employees",
            json_body={"employee_code": "P6_RE1", "full_name": "P6 Roster Worker"},
        )
        _, assign = _asgi_request(
            "POST",
            "/api/employee-assignments",
            json_body={
                "employee_id": emp["employee_id"],
                "brand_id": brand["brand_id"],
                "process_id": proc["process_id"],
                "start_date": "2027-01-01",
            },
        )

        next_version = int(
            self.db.execute(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM rosters WHERE month = 7 AND year = 2035"
                )
            ).scalar_one()
        )
        roster_id = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (7, 2035, :v, 'Draft', 'test_master_data') RETURNING roster_id"
            ),
            {"v": next_version},
        ).scalar_one()

        self.db.execute(
            text(
                "INSERT INTO roster_entries "
                "(roster_id, employee_id, assignment_id, roster_date, schedule_status, shift_start, shift_end, is_manual_change) "
                "VALUES (:rid, :eid, :aid, :d, 'Working', :ss, :se, TRUE)"
            ),
            {
                "rid": roster_id,
                "eid": emp["employee_id"],
                "aid": assign["assignment_id"],
                "d": date(2035, 7, 1),
                "ss": time(9, 0),
                "se": time(17, 30),
            },
        )

        get_code, assign_detail = _asgi_request(
            "GET", f"/api/employee-assignments/{assign['assignment_id']}"
        )
        self.assertEqual(get_code, 200)
        self.assertEqual(assign_detail["roster_entry_count"], 1)

        assign_code, assign_err = _asgi_request(
            "DELETE", f"/api/employee-assignments/{assign['assignment_id']}"
        )
        self.assertEqual(assign_code, 409, msg=assign_err)

        emp_code, emp_err = _asgi_request(
            "DELETE", f"/api/employees/{emp['employee_id']}"
        )
        self.assertEqual(emp_code, 409, msg=emp_err)


if __name__ == "__main__":
    unittest.main()
