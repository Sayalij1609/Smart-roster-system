"""Initialize the Smart Roster PostgreSQL schema (and optional starter seed data)."""

import argparse
from datetime import date
from pathlib import Path
import sys

from dotenv import load_dotenv
from sqlalchemy import text

_BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(_BACKEND_DIR / ".env")
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.database import SessionLocal, engine
from app.services.extended_schema import ensure_extended_schema

_SCHEMA_PATH = _BACKEND_DIR / "database" / "schema.sql"


def initialize_database(*, seed: bool = False) -> None:
    """Create all 21 Smart Roster tables idempotently and optionally insert demo records."""
    if not _SCHEMA_PATH.is_file():
        raise FileNotFoundError(f"Schema SQL file not found at {_SCHEMA_PATH}")

    schema_sql = _SCHEMA_PATH.read_text(encoding="utf-8")
    raw_conn = engine.raw_connection()
    try:
        cur = raw_conn.cursor()
        cur.execute(schema_sql)
        raw_conn.commit()
    except Exception:
        raw_conn.rollback()
        raise
    finally:
        raw_conn.close()

    ensure_extended_schema(engine, force=True)
    print("Database schema verified/initialized cleanly (21 tables).")

    if seed:
        _seed_demo_data()


def _seed_starter_workspace(db, eff_date: date) -> None:
    """Insert demo pod, brand, processes, and staff when brands table is empty."""
    existing_brand = db.execute(text("SELECT brand_id FROM brands LIMIT 1")).scalar()
    if existing_brand is not None:
        print("Existing master data detected; skipping demo workspace insert.")
        return

    pod_id = db.execute(
        text(
            """
            INSERT INTO pods (pod_name, description, status)
            VALUES ('Core Operations Pod', 'Starter operations delivery team', 'Active')
            RETURNING pod_id
            """
        )
    ).scalar_one()

    brand_id = db.execute(
        text(
            """
            INSERT INTO brands (brand_code, brand_name, description, status)
            VALUES ('DEMO', 'Demo Client', 'Sample client brand for initial walkthrough', 'Active')
            RETURNING brand_id
            """
        )
    ).scalar_one()

    chat_proc_id = db.execute(
        text(
            """
            INSERT INTO processes (brand_id, process_code, process_name, description, status)
            VALUES (:bid, 'CHAT', 'Customer Chat Support', 'Live chat customer support queue', 'Active')
            RETURNING process_id
            """
        ),
        {"bid": brand_id},
    ).scalar_one()

    claims_proc_id = db.execute(
        text(
            """
            INSERT INTO processes (brand_id, process_code, process_name, description, status)
            VALUES (:bid, 'CLM', 'Claims Review Desk', 'Order claims verification queue', 'Active')
            RETURNING process_id
            """
        ),
        {"bid": brand_id},
    ).scalar_one()

    for proc_id, weekday_staff in ((chat_proc_id, 2), (claims_proc_id, 1)):
        rule_id = db.execute(
            text(
                """
                INSERT INTO process_rules (process_id, operating_type, effective_from)
                VALUES (:pid, 'Weekly', :eff)
                RETURNING rule_id
                """
            ),
            {"pid": proc_id, "eff": eff_date},
        ).scalar_one()

        for dow in range(7):
            is_op = dow in (1, 2, 3, 4, 5)
            db.execute(
                text(
                    """
                    INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff)
                    VALUES (:rid, :dow, :op, :min_staff)
                    """
                ),
                {
                    "rid": rule_id,
                    "dow": dow,
                    "op": is_op,
                    "min_staff": weekday_staff if is_op else 0,
                },
            )

    starter_staff = [
        ("EMP001", "Aarav Sharma", "aarav.sharma@example.com", [chat_proc_id, claims_proc_id]),
        ("EMP002", "Riya Verma", "riya.verma@example.com", [chat_proc_id, claims_proc_id]),
        ("EMP003", "Aman Patel", "aman.patel@example.com", [chat_proc_id]),
        ("EMP004", "Neha Nair", "neha.nair@example.com", [chat_proc_id]),
    ]

    for code, name, email, proc_ids in starter_staff:
        emp_id = db.execute(
            text(
                """
                INSERT INTO employees (employee_code, full_name, email, joining_date, pod_id, status)
                VALUES (:code, :name, :email, :joined, :pod_id, 'Active')
                RETURNING employee_id
                """
            ),
            {
                "code": code,
                "name": name,
                "email": email,
                "joined": eff_date,
                "pod_id": pod_id,
            },
        ).scalar_one()

        for pid in proc_ids:
            db.execute(
                text(
                    """
                    INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, status)
                    VALUES (:eid, :bid, :pid, :start_date, 'Active')
                    """
                ),
                {
                    "eid": emp_id,
                    "bid": brand_id,
                    "pid": pid,
                    "start_date": eff_date,
                },
            )

        for dow in range(7):
            avail = "Weekly Off" if dow in (0, 6) else "Available"
            db.execute(
                text(
                    """
                    INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from)
                    VALUES (:eid, :dow, :avail, :eff)
                    """
                ),
                {"eid": emp_id, "dow": dow, "avail": avail, "eff": eff_date},
            )

    print("Inserted demo starter workspace (1 Pod, 1 Brand, 2 Processes, 4 Employees).")


def _seed_starter_holiday_calendar(db, eff_date: date) -> None:
    """Insert a starter holiday calendar and sample holiday when none exist."""
    existing_calendar = db.execute(
        text("SELECT calendar_id FROM holiday_calendars LIMIT 1")
    ).scalar()
    if existing_calendar is not None:
        print("Existing holiday calendars detected; skipping starter calendar insert.")
        return

    calendar_id = db.execute(
        text(
            """
            INSERT INTO holiday_calendars (calendar_name, description, status)
            VALUES ('Standard Holiday Calendar', 'Default company holiday calendar for starter setup', 'Active')
            RETURNING calendar_id
            """
        )
    ).scalar_one()

    db.execute(
        text(
            """
            INSERT INTO public_holidays (calendar_id, holiday_name, holiday_date, description)
            VALUES (:cid, 'New Year Day', :hdate, 'Starter sample public holiday')
            ON CONFLICT (calendar_id, holiday_date) DO NOTHING
            """
        ),
        {"cid": calendar_id, "hdate": eff_date},
    )

    demo_brand_id = db.execute(
        text("SELECT brand_id FROM brands WHERE brand_code = 'DEMO' LIMIT 1")
    ).scalar()
    if demo_brand_id is not None:
        db.execute(
            text(
                """
                INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from)
                VALUES (:cid, :bid, :eff)
                """
            ),
            {"cid": calendar_id, "bid": demo_brand_id, "eff": eff_date},
        )

    print("Inserted starter holiday calendar ('Standard Holiday Calendar') with 1 sample holiday.")


def _seed_demo_data() -> None:
    """Insert an idempotent starter workspace and default holiday calendar."""
    db = SessionLocal()
    try:
        eff_date = date(date.today().year, 1, 1)
        _seed_starter_workspace(db, eff_date)
        _seed_starter_holiday_calendar(db, eff_date)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize Smart Roster PostgreSQL database.")
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Insert starter demo master data if database is currently empty.",
    )
    args = parser.parse_args()
    initialize_database(seed=args.seed)


if __name__ == "__main__":
    main()
