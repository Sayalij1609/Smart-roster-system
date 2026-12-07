import asyncio
from datetime import date, time
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import _resolve_database_url, engine, get_db  # noqa: E402
from app.main import _get_cors_origins, app  # noqa: E402


def _asgi_request(
    method: str,
    path: str,
    params: dict[str, object] | None = None,
    json_body: dict[str, object] | None = None,
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[int, dict, dict[str, str]]:
    query_str = urlencode(params or {}, doseq=True)
    raw_body = (
        json.dumps(json_body).encode("utf-8") if json_body is not None else b""
    )
    req_headers = list(headers or [])
    if json_body is not None:
        req_headers.append((b"content-type", b"application/json"))

    async def _call() -> tuple[int, dict, dict[str, str]]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_str.encode("ascii"),
            "headers": req_headers,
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
        parsed_body = json.loads(body.decode("utf-8")) if body else {}
        return status_code, parsed_body, resp_headers

    return asyncio.run(_call())


def _req(
    method: str,
    path: str,
    params: dict[str, object] | None = None,
    json_body: dict[str, object] | None = None,
) -> tuple[int, dict]:
    st, body, _ = _asgi_request(method, path, params=params, json_body=json_body)
    return st, body


class Phase8EndToEndReadinessTests(unittest.TestCase):
    """Focused integration, audit-history, and deployment-readiness checks."""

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

    def test_environment_cors_and_database_url_helpers(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CORS_ORIGINS", None)
            self.assertEqual(
                _get_cors_origins(),
                ["http://localhost:5173", "http://127.0.0.1:5173"],
            )

        with patch.dict(
            os.environ,
            {"CORS_ORIGINS": "https://app.example.com/, http://localhost:5173 "},
        ):
            self.assertEqual(
                _get_cors_origins(),
                ["https://app.example.com", "http://localhost:5173"],
            )

        with patch.dict(
            os.environ, {"DATABASE_URL": "postgres://user:pass@host:5432/db"}
        ):
            self.assertEqual(
                _resolve_database_url(),
                "postgresql+psycopg2://user:pass@host:5432/db",
            )

        with patch.dict(os.environ, {"DATABASE_URL": "   "}):
            with self.assertRaises(RuntimeError):
                _resolve_database_url()

    def test_cors_header_emitted_for_configured_origin(self) -> None:
        code, payload, headers = _asgi_request(
            "GET",
            "/",
            headers=[(b"origin", b"http://localhost:5173")],
        )
        self.assertEqual(code, 200, msg=payload)
        self.assertEqual(
            headers.get("access-control-allow-origin"),
            "http://localhost:5173",
        )

    def test_full_roster_workflow_audit_history_preview_and_validation(self) -> None:
        # 1. Setup master + operational data
        _, brand = _req(
            "POST",
            "/api/brands",
            json_body={"brand_code": "P8_BRD", "brand_name": "Phase8 Brand"},
        )
        _, proc = _req(
            "POST",
            "/api/processes",
            json_body={
                "brand_id": brand["brand_id"],
                "process_code": "P8_PROC",
                "process_name": "Phase8 Support",
            },
        )
        _, emp = _req(
            "POST",
            "/api/employees",
            json_body={"employee_code": "P8_EMP1", "full_name": "Phase8 Agent"},
        )
        _, assign = _req(
            "POST",
            "/api/employee-assignments",
            json_body={
                "employee_id": emp["employee_id"],
                "brand_id": brand["brand_id"],
                "process_id": proc["process_id"],
                "start_date": "2032-01-01",
            },
        )
        _req(
            "POST",
            "/api/process-rules",
            json_body={
                "process_id": proc["process_id"],
                "operating_type": "Weekly",
                "effective_from": "2032-01-01",
                "day_rules": [
                    {"day_of_week": dow, "is_operational": dow != 0, "minimum_staff": 0 if dow == 0 else 1}
                    for dow in range(7)
                ],
            },
        )
        _req(
            "POST",
            "/api/employee-availability/weekly-setup",
            json_body={
                "employee_id": emp["employee_id"],
                "effective_from": "2032-01-01",
                "days": [
                    {"day_of_week": dow, "availability_type": "Weekly Off" if dow == 0 else "Available"}
                    for dow in range(7)
                ],
            },
        )

        # 2. Archive any existing Draft in 2032-05 inside savepoint and create Draft roster directly
        self.db.execute(
            text(
                "UPDATE rosters SET status = 'Archived' "
                "WHERE month = 5 AND year = 2032 AND status = 'Draft'"
            )
        )
        next_ver = int(
            self.db.execute(
                text("SELECT COALESCE(MAX(version), 0) + 1 FROM rosters WHERE month = 5 AND year = 2032")
            ).scalar_one()
        )
        roster_id = int(
            self.db.execute(
                text(
                    "INSERT INTO rosters (month, year, version, status, created_by) "
                    "VALUES (5, 2032, :v, 'Draft', 'phase8_e2e') RETURNING roster_id"
                ),
                {"v": next_ver},
            ).scalar_one()
        )

        # 3. Preview monthly auto-generation on empty Draft
        prev_code, preview = _req(
            "GET",
            "/api/roster/monthly-preview",
            params={"month": 5, "year": 2032, "roster_id": roster_id},
        )
        self.assertEqual(prev_code, 200, msg=preview)
        self.assertEqual(preview["roster_id"], roster_id)
        self.assertGreater(preview["total_operational_days"], 0)

        # 4. Manual Create -> Update -> Delete entry (each records roster_entry_audit)
        # 2032-05-03 is a Monday
        c_code, created_entry = _req(
            "POST",
            "/api/roster/entries",
            json_body={
                "roster_id": roster_id,
                "employee_id": emp["employee_id"],
                "assignment_id": assign["assignment_id"],
                "roster_date": "2032-05-03",
                "schedule_status": "Working",
                "shift_start": "09:00:00",
                "shift_end": "17:00:00",
                "changed_by": "QA Lead",
            },
        )
        self.assertEqual(c_code, 201, msg=created_entry)
        entry_id = created_entry["entry_id"]

        u_code, updated_entry = _req(
            "PATCH",
            f"/api/roster/entries/{entry_id}",
            json_body={
                "shift_end": "18:00:00",
                "changed_by": "Ops Supervisor",
            },
        )
        self.assertEqual(u_code, 200, msg=updated_entry)

        # 5. Validate day and inspect summary
        val_code, val_res = _req(
            "POST",
            "/api/roster/validate-daily",
            params={"roster_id": roster_id, "roster_date": "2032-05-03"},
        )
        self.assertEqual(val_code, 200, msg=val_res)

        sum_code, summary = _req("GET", f"/api/rosters/{roster_id}/summary")
        self.assertEqual(sum_code, 200, msg=summary)
        self.assertEqual(summary["total_entries"], 1)

        d_code, deleted_res = _req(
            "DELETE",
            f"/api/roster/entries/{entry_id}",
            params={"changed_by": "QA Lead"},
        )
        self.assertEqual(d_code, 200, msg=deleted_res)

        # 6. Verify live GET /api/roster/audit-history returns CREATE, UPDATE, and DELETE
        aud_code, audit_page = _req(
            "GET",
            "/api/roster/audit-history",
            params={"roster_id": roster_id, "page": 1, "page_size": 20},
        )
        self.assertEqual(aud_code, 200, msg=audit_page)
        self.assertEqual(audit_page["total_count"], 3)
        actions = [item["change_action"] for item in audit_page["items"]]
        self.assertEqual(actions, ["DELETE", "UPDATE", "CREATE"])
        self.assertIsNone(audit_page["items"][0]["entry_id"])
        self.assertIsNotNone(audit_page["items"][0]["old_values"])
        self.assertIsNone(audit_page["items"][0]["new_values"])

        # Filter by change_action and changed_by
        flt_code, flt_res = _req(
            "GET",
            "/api/roster/audit-history",
            params={
                "roster_id": roster_id,
                "change_action": "update",
                "changed_by": "Supervisor",
            },
        )
        self.assertEqual(flt_code, 200, msg=flt_res)
        self.assertEqual(flt_res["total_count"], 1)
        self.assertEqual(flt_res["items"][0]["change_action"], "UPDATE")

        # Reject invalid filter inputs
        bad_act, _ = _req(
            "GET",
            "/api/roster/audit-history",
            params={"change_action": "INVALID"},
        )
        self.assertEqual(bad_act, 400)


if __name__ == "__main__":
    unittest.main()
