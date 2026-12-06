import logging
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

logger = logging.getLogger(__name__)

_EXTENDED_ROSTER_STATUSES = (
    "Draft",
    "Pending Pod Approval",
    "Pending Ops Approval",
    "Approved",
    "Published",
    "Finalised",
    "Archived",
)

_SCHEMA_READY = False


def _ensure_on_connection(conn: Connection) -> None:
    """Apply idempotent extended schema DDL only when not yet present."""
    # 1. Widen check_roster_status constraint on rosters if still narrow.
    con_row = conn.execute(
        text(
            """
            SELECT pg_get_constraintdef(oid) AS def
            FROM pg_constraint
            WHERE conrelid = 'rosters'::regclass
              AND conname = 'check_roster_status'
            """
        )
    ).first()
    con_def = str(con_row[0]) if con_row is not None and con_row[0] is not None else ""
    if "Pending Pod Approval" not in con_def or "Approved" not in con_def:
        conn.execute(
            text("ALTER TABLE rosters DROP CONSTRAINT IF EXISTS check_roster_status")
        )
        statuses_sql = ", ".join(f"'{s}'::character varying" for s in _EXTENDED_ROSTER_STATUSES)
        conn.execute(
            text(
                f"""
                ALTER TABLE rosters
                ADD CONSTRAINT check_roster_status
                CHECK (((status)::text = ANY ((ARRAY[{statuses_sql}])::text[])))
                """
            )
        )

    # 2. Check existing tables before emitting CREATE TABLE statements.
    existing_tables = set(
        conn.execute(
            text(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_name IN (
                      'employee_preferences',
                      'roster_approvals',
                      'roster_notifications'
                  )
                """
            )
        ).scalars().all()
    )

    if "employee_preferences" not in existing_tables:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS employee_preferences (
                    preference_id SERIAL PRIMARY KEY,
                    employee_id INTEGER NOT NULL UNIQUE
                        REFERENCES employees(employee_id) ON DELETE CASCADE,
                    preferred_process_id INTEGER NULL
                        REFERENCES processes(process_id) ON DELETE SET NULL,
                    preferred_shift_start TIME NULL,
                    preferred_shift_end TIME NULL,
                    preferred_off_days JSONB NOT NULL DEFAULT '[]'::jsonb,
                    avoid_days JSONB NOT NULL DEFAULT '[]'::jsonb,
                    max_consecutive_days INTEGER NOT NULL DEFAULT 5
                        CHECK (max_consecutive_days BETWEEN 1 AND 7),
                    notes TEXT NULL,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )

    if "roster_approvals" not in existing_tables:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS roster_approvals (
                    approval_id SERIAL PRIMARY KEY,
                    roster_id INTEGER NOT NULL
                        REFERENCES rosters(roster_id) ON DELETE CASCADE,
                    stage VARCHAR(40) NOT NULL
                        CHECK (stage IN ('Pod Lead', 'Operations Manager')),
                    decision VARCHAR(20) NOT NULL
                        CHECK (decision IN ('Pending', 'Approved', 'Rejected')),
                    reviewer_name VARCHAR(100) NULL,
                    comments TEXT NULL,
                    decided_at TIMESTAMP NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS idx_roster_approvals_roster_id
                ON roster_approvals (roster_id, approval_id DESC)
                """
            )
        )

    if "roster_notifications" not in existing_tables:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS roster_notifications (
                    notification_id SERIAL PRIMARY KEY,
                    roster_id INTEGER NULL
                        REFERENCES rosters(roster_id) ON DELETE CASCADE,
                    employee_id INTEGER NULL
                        REFERENCES employees(employee_id) ON DELETE CASCADE,
                    severity VARCHAR(20) NOT NULL DEFAULT 'info'
                        CHECK (severity IN ('info', 'warning', 'critical')),
                    event_type VARCHAR(60) NOT NULL,
                    title VARCHAR(200) NOT NULL,
                    message TEXT NOT NULL,
                    is_read BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    read_at TIMESTAMP NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE INDEX IF NOT EXISTS idx_roster_notifications_unread
                ON roster_notifications (is_read, created_at DESC)
                """
            )
        )


def ensure_extended_schema(engine: Engine, *, force: bool = False) -> None:
    """
    Ensure optional Go-Beyond-the-Basics tables and widened roster status constraint
    exist in PostgreSQL idempotently without holding unnecessary DDL locks on repeat calls.
    """
    global _SCHEMA_READY
    if _SCHEMA_READY and not force:
        return
    try:
        with engine.begin() as conn:
            _ensure_on_connection(conn)
        _SCHEMA_READY = True
    except Exception:  # noqa: BLE001
        logger.exception("Failed checking/applying extended Smart Roster schema")
        raise
