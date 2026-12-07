import calendar
from collections import deque
from datetime import date, datetime, time, timedelta
import hashlib
import json
import logging
import struct
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.utils.export_utils import (
    export_rows_to_csv_bytes,
    export_rows_to_tsv_text,
    export_sheets_to_xlsx_bytes,
)

logger = logging.getLogger(__name__)

VALID_CHECK_MODES = {"allocation", "validation"}
VALID_ROSTER_STATUS_MAP = {
    "draft": "Draft",
    "pending pod approval": "Pending Pod Approval",
    "pending ops approval": "Pending Ops Approval",
    "approved": "Approved",
    "published": "Published",
    "finalised": "Finalised",
    "archived": "Archived",
}
_VALID_ROSTER_STATUS_TRANSITIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("draft", "published"): ("Draft", "Published"),
    ("approved", "published"): ("Approved", "Published"),
    ("published", "finalised"): ("Published", "Finalised"),
}
VALID_SCHEDULE_STATUS_MAP = {
    "working": "Working",
    "weekly off": "Weekly Off",
    "leave": "Leave",
    "comp-off": "Comp-Off",
    "public holiday off": "Public Holiday Off",
}


def _normalize_status(value: str | None) -> str:
    """Normalize status text for consistent case- and whitespace-insensitive comparison."""
    return (value or "").strip().lower()


class ProcessNotFoundError(LookupError):
    """Raised when the requested process_id does not exist in the database."""


class RosterNotFoundError(LookupError):
    """Raised when the requested roster_id does not exist in the database."""


class RosterEntryNotFoundError(LookupError):
    """Raised when the requested roster entry_id does not exist in the database."""


class DraftRosterRequiredError(ValueError):
    """Raised when allocation is attempted without a valid Draft roster."""


class RosterAlreadyPopulatedError(ValueError):
    """Raised when monthly generation is attempted on a Draft roster that already has entries."""


class RosterEntryReferencedByConflictError(Exception):
    """Raised when a roster entry cannot be deleted because validation conflicts reference it."""


class DuplicateRosterEntryError(Exception):
    """Raised when a roster entry conflicts with unique (roster_id, assignment_id, roster_date)."""


class DuplicateDraftRosterError(Exception):
    """Raised when creating a Draft roster conflicts with an existing Draft or unique version."""


class InvalidRosterStatusTransitionError(Exception):
    """Raised when an unsupported roster status transition is attempted."""


def _parse_roster_date(roster_date: date | datetime | str) -> date:
    """Normalize and validate roster_date as a datetime.date instance."""
    if isinstance(roster_date, datetime):
        return roster_date.date()
    if isinstance(roster_date, date):
        return roster_date
    if isinstance(roster_date, str):
        try:
            return date.fromisoformat(roster_date.strip())
        except ValueError as exc:
            raise ValueError(
                f"Invalid roster_date '{roster_date}'. Expected YYYY-MM-DD format."
            ) from exc
    raise ValueError("roster_date must be a date or ISO YYYY-MM-DD string.")


def _to_postgres_weekday(target_date: date) -> int:
    """
    Convert Python weekday (Monday=0 .. Sunday=6) to PostgreSQL EXTRACT(DOW)
    mapping (Sunday=0, Monday=1, ..., Saturday=6).
    """
    return (target_date.weekday() + 1) % 7


def _get_active_monthly_snapshot(
    db: Session,
    *,
    target_date: date | None = None,
    roster_id: int | None = None,
) -> dict[str, Any] | None:
    """Return active per-month read-only snapshot cached on db.info when scope matches."""
    session_info = getattr(db, "info", None)
    if not isinstance(session_info, dict):
        return None
    snapshot = session_info.get("_roster_monthly_snapshot")
    if not isinstance(snapshot, dict):
        return None
    if target_date is not None and (
        target_date.year != snapshot["year"] or target_date.month != snapshot["month"]
    ):
        return None
    if roster_id is not None and roster_id != snapshot["resolved_roster_id"]:
        return None
    return snapshot


def _build_monthly_snapshot(
    db: Session,
    *,
    month: int,
    year: int,
    resolved_roster_id: int,
) -> dict[str, Any]:
    """Preload all read-only monthly inputs in ~11 batched queries instead of N+1 loops."""
    _, total_days = calendar.monthrange(year, month)
    month_start = date(year, month, 1)
    month_end = date(year, month, total_days)

    process_rows = (
        db.execute(
            text(
                """
                SELECT process_id, brand_id, process_code, process_name, status
                FROM processes
                ORDER BY process_id ASC
                """
            )
        )
        .mappings()
        .all()
    )
    processes = [dict(r) for r in process_rows]
    process_by_id = {int(r["process_id"]): r for r in processes}

    rule_rows = (
        db.execute(
            text(
                """
                SELECT rule_id, process_id, operating_type, effective_from, effective_to
                FROM process_rules
                WHERE effective_from <= :month_end
                  AND (effective_to IS NULL OR effective_to >= :month_start)
                ORDER BY effective_from DESC, (effective_to IS NULL) ASC, rule_id DESC
                """
            ),
            {"month_start": month_start, "month_end": month_end},
        )
        .mappings()
        .all()
    )
    rules_by_process_id: dict[int, list[dict[str, Any]]] = {}
    rule_ids: list[int] = []
    for r in rule_rows:
        row_dict = dict(r)
        rule_ids.append(int(row_dict["rule_id"]))
        rules_by_process_id.setdefault(int(row_dict["process_id"]), []).append(row_dict)

    day_rules_by_rule_day: dict[tuple[int, int], dict[str, Any]] = {}
    if rule_ids:
        day_rule_query = text(
            """
            SELECT day_rule_id, rule_id, day_of_week, is_operational, minimum_staff
            FROM process_day_rules
            WHERE rule_id IN :rule_ids
            """
        ).bindparams(bindparam("rule_ids", expanding=True))
        for r in db.execute(day_rule_query, {"rule_ids": rule_ids}).mappings().all():
            row_dict = dict(r)
            day_rules_by_rule_day[
                (int(row_dict["rule_id"]), int(row_dict["day_of_week"]))
            ] = row_dict

    holiday_rows = (
        db.execute(
            text(
                """
                SELECT hcb.brand_id, ph.holiday_date, ph.holiday_name,
                       hcb.effective_from, hcb.effective_to
                FROM holiday_calendar_brands hcb
                INNER JOIN holiday_calendars hc
                    ON hc.calendar_id = hcb.calendar_id
                INNER JOIN public_holidays ph
                    ON ph.calendar_id = hc.calendar_id
                WHERE LOWER(TRIM(COALESCE(hc.status, 'Active'))) = 'active'
                  AND hcb.effective_from <= :month_end
                  AND (hcb.effective_to IS NULL OR hcb.effective_to >= :month_start)
                  AND ph.holiday_date >= :month_start
                  AND ph.holiday_date <= :month_end
                ORDER BY hcb.effective_from DESC, (hcb.effective_to IS NULL) ASC, hcb.id DESC
                """
            ),
            {"month_start": month_start, "month_end": month_end},
        )
        .mappings()
        .all()
    )
    holiday_rows_by_brand_date: dict[tuple[int, date], list[dict[str, Any]]] = {}
    for r in holiday_rows:
        row_dict = dict(r)
        holiday_rows_by_brand_date.setdefault(
            (int(row_dict["brand_id"]), row_dict["holiday_date"]), []
        ).append(row_dict)

    employees = [
        dict(r)
        for r in db.execute(
            text(
                """
                SELECT employee_id, employee_code, full_name, status
                FROM employees
                ORDER BY employee_id ASC
                """
            )
        )
        .mappings()
        .all()
    ]

    assignment_rows = (
        db.execute(
            text(
                """
                SELECT assignment_id, employee_id, brand_id, process_id,
                       start_date, end_date, status
                FROM employee_assignments
                ORDER BY start_date DESC, (end_date IS NULL) ASC, assignment_id DESC
                """
            )
        )
        .mappings()
        .all()
    )
    assignments_by_proc_brand_emp: dict[tuple[int, int], dict[int, list[dict[str, Any]]]] = {}
    for r in assignment_rows:
        row_dict = dict(r)
        proc_brand_key = (int(row_dict["process_id"]), int(row_dict["brand_id"]))
        emp_map = assignments_by_proc_brand_emp.setdefault(proc_brand_key, {})
        emp_map.setdefault(int(row_dict["employee_id"]), []).append(row_dict)

    availability_rows = (
        db.execute(
            text(
                """
                SELECT employee_id, day_of_week, availability_type,
                       effective_from, effective_to
                FROM employee_availability
                WHERE effective_from <= :month_end
                  AND (effective_to IS NULL OR effective_to >= :month_start)
                ORDER BY employee_id ASC,
                         effective_from DESC,
                         (effective_to IS NULL) ASC,
                         availability_id DESC
                """
            ),
            {"month_start": month_start, "month_end": month_end},
        )
        .mappings()
        .all()
    )
    availability_rows_by_dow: dict[int, list[dict[str, Any]]] = {}
    for r in availability_rows:
        row_dict = dict(r)
        availability_rows_by_dow.setdefault(int(row_dict["day_of_week"]), []).append(
            row_dict
        )

    approved_leaves = [
        (int(r["employee_id"]), r["start_date"], r["end_date"])
        for r in db.execute(
            text(
                """
                SELECT employee_id, start_date, end_date
                FROM leaves
                WHERE LOWER(TRIM(COALESCE(status, ''))) = 'approved'
                  AND start_date <= :month_end
                  AND end_date >= :month_start
                """
            ),
            {"month_start": month_start, "month_end": month_end},
        )
        .mappings()
        .all()
    ]

    approved_comp_offs_by_date: dict[date, set[int]] = {}
    for r in (
        db.execute(
            text(
                """
                SELECT employee_id, off_date
                FROM comp_offs
                WHERE LOWER(TRIM(COALESCE(status, ''))) = 'approved'
                  AND off_date IS NOT NULL
                  AND off_date >= :month_start
                  AND off_date <= :month_end
                """
            ),
            {"month_start": month_start, "month_end": month_end},
        )
        .mappings()
        .all()
    ):
        approved_comp_offs_by_date.setdefault(r["off_date"], set()).add(
            int(r["employee_id"])
        )

    prior_roster_rows = db.execute(
        text(
            """
            SELECT DISTINCT ON (year, month) roster_id
            FROM rosters
            WHERE (year < :target_year OR (year = :target_year AND month < :target_month))
              AND LOWER(TRIM(COALESCE(status, 'Draft'))) <> 'archived'
            ORDER BY year ASC,
                     month ASC,
                     CASE LOWER(TRIM(COALESCE(status, 'Draft')))
                         WHEN 'finalised' THEN 1
                         WHEN 'published' THEN 2
                         ELSE 3
                     END ASC,
                     version DESC,
                     roster_id DESC
            """
        ),
        {"target_year": year, "target_month": month},
    ).scalars()
    history_roster_ids = list(prior_roster_rows.all())
    if resolved_roster_id not in history_roster_ids:
        history_roster_ids.append(resolved_roster_id)

    prior_working_rows: list[dict[str, Any]] = []
    if history_roster_ids:
        prior_query = text(
            """
            SELECT DISTINCT re.employee_id, re.roster_date, re.roster_id
            FROM roster_entries re
            INNER JOIN rosters r ON r.roster_id = re.roster_id
            WHERE re.roster_id IN :roster_ids
              AND LOWER(TRIM(COALESCE(re.schedule_status, ''))) = 'working'
              AND LOWER(TRIM(COALESCE(r.status, 'Draft'))) <> 'archived'
              AND re.roster_date <= :month_end
            """
        ).bindparams(bindparam("roster_ids", expanding=True))
        prior_working_rows = [
            dict(r)
            for r in db.execute(
                prior_query,
                {"roster_ids": history_roster_ids, "month_end": month_end},
            )
            .mappings()
            .all()
        ]

    return {
        "month": month,
        "year": year,
        "resolved_roster_id": resolved_roster_id,
        "processes": processes,
        "process_by_id": process_by_id,
        "rules_by_process_id": rules_by_process_id,
        "day_rules_by_rule_day": day_rules_by_rule_day,
        "holiday_rows_by_brand_date": holiday_rows_by_brand_date,
        "employees": employees,
        "assignments_by_proc_brand_emp": assignments_by_proc_brand_emp,
        "availability_rows_by_dow": availability_rows_by_dow,
        "approved_leaves": approved_leaves,
        "approved_comp_offs_by_date": approved_comp_offs_by_date,
        "prior_working_rows": prior_working_rows,
    }


def _get_process(db: Session, process_id: int) -> dict[str, Any]:
    """Fetch the target process record or raise ProcessNotFoundError."""
    snapshot = _get_active_monthly_snapshot(db)
    if snapshot is not None:
        cached_proc = snapshot["process_by_id"].get(process_id)
        if cached_proc is None:
            raise ProcessNotFoundError(f"Process with ID {process_id} was not found.")
        return dict(cached_proc)
    row = (
        db.execute(
            text(
                """
                SELECT process_id, brand_id, process_code, process_name, status
                FROM processes
                WHERE process_id = :process_id
                """
            ),
            {"process_id": process_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise ProcessNotFoundError(f"Process with ID {process_id} was not found.")
    return dict(row)


def _resolve_target_roster_id(
    db: Session,
    roster_date: date,
    roster_id: int | None,
    check_mode: str,
) -> int | None:
    """
    Resolve which roster version should be inspected for existing working entries.

    - In 'allocation' mode:
      Only Draft rosters matching roster_date's month and year are permitted.
      Published, Finalised, and Archived rosters are rejected, and if no Draft
      roster exists for the target month/year, DraftRosterRequiredError is raised.
    - In 'validation' mode:
      Draft, Published, and Finalised rosters matching roster_date's month and year
      may be inspected. Archived rosters are not permitted.
    """
    snapshot = _get_active_monthly_snapshot(
        db,
        target_date=roster_date,
        roster_id=roster_id,
    )
    if (
        snapshot is not None
        and check_mode == "allocation"
        and (roster_id is None or roster_id == snapshot["resolved_roster_id"])
    ):
        return snapshot["resolved_roster_id"]

    if roster_id is not None:
        row = (
            db.execute(
                text(
                    """
                    SELECT roster_id, month, year, version, status
                    FROM rosters
                    WHERE roster_id = :roster_id
                    """
                ),
                {"roster_id": roster_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")

        roster_month = int(row["month"])
        roster_year = int(row["year"])
        if roster_month != roster_date.month or roster_year != roster_date.year:
            raise ValueError(
                f"Roster ID {roster_id} ({roster_year:04d}-{roster_month:02d}) does not "
                f"match requested roster_date ({roster_date.year:04d}-{roster_date.month:02d})."
            )

        raw_status = row.get("status")
        roster_status = _normalize_status(raw_status)

        if roster_status == "archived":
            raise ValueError(
                f"Roster ID {roster_id} is Archived and cannot be used in {check_mode} mode."
            )

        if check_mode == "allocation":
            if roster_status != "draft":
                raise DraftRosterRequiredError(
                    f"Roster ID {roster_id} has status '{raw_status}'. "
                    "Allocation is only allowed on Draft rosters; create a Draft roster first."
                )
        elif roster_status not in {
            "draft",
            "pending pod approval",
            "pending ops approval",
            "approved",
            "published",
            "finalised",
        }:
            raise ValueError(
                f"Roster ID {roster_id} has unsupported status '{raw_status}' for validation."
            )

        return int(row["roster_id"])

    if check_mode == "allocation":
        row = (
            db.execute(
                text(
                    """
                    SELECT roster_id
                    FROM rosters
                    WHERE month = :month
                      AND year = :year
                      AND LOWER(TRIM(COALESCE(status, ''))) = 'draft'
                    ORDER BY version DESC, roster_id DESC
                    LIMIT 1
                    """
                ),
                {
                    "month": roster_date.month,
                    "year": roster_date.year,
                },
            )
            .mappings()
            .first()
        )
        if row is None:
            raise DraftRosterRequiredError(
                f"No Draft roster exists for {roster_date.year:04d}-{roster_date.month:02d}. "
                "Please create a Draft roster before allocation."
            )
        return int(row["roster_id"])

    # Validation mode without an explicit roster_id inspects the active non-archived
    # roster for the requested month/year (preferring Finalised > Published > latest Draft).
    row = (
        db.execute(
            text(
                """
                SELECT roster_id
                FROM rosters
                WHERE month = :month
                  AND year = :year
                  AND LOWER(TRIM(COALESCE(status, 'Draft'))) IN (
                      'finalised', 'published', 'approved',
                      'pending ops approval', 'pending pod approval', 'draft'
                  )
                ORDER BY
                    CASE LOWER(TRIM(COALESCE(status, 'Draft')))
                        WHEN 'finalised' THEN 1
                        WHEN 'published' THEN 2
                        WHEN 'approved' THEN 3
                        WHEN 'pending ops approval' THEN 4
                        WHEN 'pending pod approval' THEN 5
                        ELSE 6
                    END ASC,
                    version DESC,
                    roster_id DESC
                LIMIT 1
                """
            ),
            {
                "month": roster_date.month,
                "year": roster_date.year,
            },
        )
        .mappings()
        .first()
    )
    return int(row["roster_id"]) if row is not None else None


def _get_process_operating_info(
    db: Session,
    process: dict[str, Any],
    roster_date: date,
    pg_weekday: int,
) -> dict[str, Any]:
    """
    Determine whether the process is operational on roster_date and its required_staff.

    Checks:
    1. The process record itself must have Active status.
    2. An effective process_rules record must cover roster_date (NULL effective_to = open-ended).
    3. A corresponding process_day_rules record must exist for pg_weekday (Sunday=0..Saturday=6)
       and have is_operational = True.
    """
    process_status = _normalize_status(process.get("status"))
    if process_status != "active":
        return {
            "rule_id": None,
            "day_rule_id": None,
            "process_operational": False,
            "required_staff": 0,
            "message": f"Process is closed on {roster_date.isoformat()} (process status is not Active).",
        }

    snapshot = _get_active_monthly_snapshot(db, target_date=roster_date)
    if snapshot is not None:
        rule_row = next(
            (
                r
                for r in snapshot["rules_by_process_id"].get(int(process["process_id"]), [])
                if r["effective_from"] <= roster_date
                and (r["effective_to"] is None or r["effective_to"] >= roster_date)
            ),
            None,
        )
    else:
        # Pick the most recent effective rule covering roster_date (preferring bounded overrides on tie).
        rule_row = (
            db.execute(
                text(
                    """
                    SELECT rule_id, operating_type, effective_from, effective_to
                    FROM process_rules
                    WHERE process_id = :process_id
                      AND effective_from <= :roster_date
                      AND (effective_to IS NULL OR effective_to >= :roster_date)
                    ORDER BY effective_from DESC, (effective_to IS NULL) ASC, rule_id DESC
                    LIMIT 1
                    """
                ),
                {
                    "process_id": process["process_id"],
                    "roster_date": roster_date,
                },
            )
            .mappings()
            .first()
        )

    if rule_row is None:
        return {
            "rule_id": None,
            "day_rule_id": None,
            "process_operational": False,
            "required_staff": 0,
            "message": f"Process is closed on {roster_date.isoformat()} (no active process rule found).",
        }

    rule_id = int(rule_row["rule_id"])
    if snapshot is not None:
        day_rule_row = snapshot["day_rules_by_rule_day"].get((rule_id, pg_weekday))
    else:
        day_rule_row = (
            db.execute(
                text(
                    """
                    SELECT day_rule_id, is_operational, minimum_staff
                    FROM process_day_rules
                    WHERE rule_id = :rule_id
                      AND day_of_week = :day_of_week
                    LIMIT 1
                    """
                ),
                {
                    "rule_id": rule_id,
                    "day_of_week": pg_weekday,
                },
            )
            .mappings()
            .first()
        )

    if day_rule_row is None:
        return {
            "rule_id": rule_id,
            "day_rule_id": None,
            "process_operational": False,
            "required_staff": 0,
            "message": (
                f"Process is closed on {roster_date.isoformat()} "
                f"(no day rule configured for weekday {pg_weekday})."
            ),
        }

    day_rule_id = int(day_rule_row["day_rule_id"])
    is_operational = bool(day_rule_row["is_operational"])
    minimum_staff = int(day_rule_row["minimum_staff"] or 0)

    if not is_operational:
        return {
            "rule_id": rule_id,
            "day_rule_id": day_rule_id,
            "process_operational": False,
            "required_staff": 0,
            "message": f"Process is closed on {roster_date.isoformat()}.",
        }

    return {
        "rule_id": rule_id,
        "day_rule_id": day_rule_id,
        "process_operational": True,
        "required_staff": minimum_staff,
        "message": f"Process is operational on {roster_date.isoformat()}.",
    }


def _get_public_holiday_info(
    db: Session,
    brand_id: int,
    roster_date: date,
) -> dict[str, Any]:
    """
    Check whether roster_date is a public holiday for the process's brand
    using holiday_calendars, holiday_calendar_brands, and public_holidays.

    Public holidays are reported for downstream modules and do not exclude
    employees from eligibility here.
    """
    snapshot = _get_active_monthly_snapshot(db, target_date=roster_date)
    if snapshot is not None:
        row = next(
            (
                r
                for r in snapshot["holiday_rows_by_brand_date"].get(
                    (int(brand_id), roster_date), []
                )
                if r["effective_from"] <= roster_date
                and (r["effective_to"] is None or r["effective_to"] >= roster_date)
            ),
            None,
        )
    else:
        row = (
            db.execute(
                text(
                    """
                    SELECT ph.holiday_name
                    FROM holiday_calendar_brands hcb
                    INNER JOIN holiday_calendars hc
                        ON hc.calendar_id = hcb.calendar_id
                    INNER JOIN public_holidays ph
                        ON ph.calendar_id = hc.calendar_id
                    WHERE hcb.brand_id = :brand_id
                      AND LOWER(TRIM(COALESCE(hc.status, 'Active'))) = 'active'
                      AND hcb.effective_from <= :roster_date
                      AND (hcb.effective_to IS NULL OR hcb.effective_to >= :roster_date)
                      AND ph.holiday_date = :roster_date
                    ORDER BY hcb.effective_from DESC, (hcb.effective_to IS NULL) ASC, hcb.id DESC
                    LIMIT 1
                    """
                ),
                {
                    "brand_id": brand_id,
                    "roster_date": roster_date,
                },
            )
            .mappings()
            .first()
        )

    if row is None:
        return {
            "is_public_holiday": False,
            "holiday_name": None,
        }

    return {
        "is_public_holiday": True,
        "holiday_name": row["holiday_name"],
    }


def _get_all_employees(db: Session) -> list[dict[str, Any]]:
    """Fetch all employees ordered deterministically by employee_id."""
    snapshot = _get_active_monthly_snapshot(db)
    if snapshot is not None:
        return [dict(row) for row in snapshot["employees"]]
    rows = (
        db.execute(
            text(
                """
                SELECT employee_id, employee_code, full_name, status
                FROM employees
                ORDER BY employee_id ASC
                """
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


def _get_assignments_by_employee(
    db: Session,
    process_id: int,
    brand_id: int,
) -> dict[int, list[dict[str, Any]]]:
    """
    Fetch assignments matching both process_id and its associated brand_id,
    grouped by employee_id.
    """
    snapshot = _get_active_monthly_snapshot(db)
    if snapshot is not None:
        cached_map = snapshot["assignments_by_proc_brand_emp"].get(
            (int(process_id), int(brand_id)), {}
        )
        return {
            emp_id: [dict(item) for item in emp_rows]
            for emp_id, emp_rows in cached_map.items()
        }

    rows = (
        db.execute(
            text(
                """
                SELECT assignment_id, employee_id, brand_id, process_id,
                       start_date, end_date, status
                FROM employee_assignments
                WHERE process_id = :process_id
                  AND brand_id = :brand_id
                ORDER BY start_date DESC, (end_date IS NULL) ASC, assignment_id DESC
                """
            ),
            {
                "process_id": process_id,
                "brand_id": brand_id,
            },
        )
        .mappings()
        .all()
    )

    assignments_by_emp: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        emp_id = row["employee_id"]
        assignments_by_emp.setdefault(emp_id, []).append(dict(row))
    return assignments_by_emp


def _select_valid_assignment(
    assignments: list[dict[str, Any]],
    roster_date: date,
    preferred_assignment_ids: set[int] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """
    Validate an employee's assignments for the requested process, brand, and date.

    When preferred_assignment_ids is provided, validation is restricted strictly to
    those exact assignment IDs and never silently falls back to another assignment.
    NULL end_date is treated as an ongoing/currently valid assignment.
    """
    if preferred_assignment_ids is not None:
        if not preferred_assignment_ids:
            return None, "Requested assignment is not assigned to this process"

        preferred_assignments = [
            assignment
            for assignment in assignments
            if assignment["assignment_id"] in preferred_assignment_ids
        ]
        if not preferred_assignments:
            return None, "Requested assignment is not assigned to this process"

        preferred_active = [
            assignment
            for assignment in preferred_assignments
            if _normalize_status(assignment.get("status")) == "active"
        ]
        if not preferred_active:
            return None, "Requested assignment is inactive"

        preferred_date_valid = [
            assignment
            for assignment in preferred_active
            if assignment["start_date"] <= roster_date
            and (assignment["end_date"] is None or assignment["end_date"] >= roster_date)
        ]
        if not preferred_date_valid:
            return None, "Requested assignment is not valid on this date"

        return preferred_date_valid[0], None

    active_assignments = [
        assignment
        for assignment in assignments
        if _normalize_status(assignment.get("status")) == "active"
    ]
    if not active_assignments:
        return None, "Employee is not assigned to this process"

    date_valid_assignments = [
        assignment
        for assignment in active_assignments
        if assignment["start_date"] <= roster_date
        and (assignment["end_date"] is None or assignment["end_date"] >= roster_date)
    ]
    if not date_valid_assignments:
        return None, "Assignment is not valid on this date"

    return date_valid_assignments[0], None


def _get_availability_by_employee(
    db: Session,
    day_of_week: int,
    roster_date: date,
) -> dict[int, str]:
    """
    Fetch effective availability_type per employee for the requested weekday and date.
    If multiple effective records exist, the most recently effective record wins.
    """
    snapshot = _get_active_monthly_snapshot(db, target_date=roster_date)
    if snapshot is not None:
        availability_map: dict[int, str] = {}
        for row in snapshot["availability_rows_by_dow"].get(int(day_of_week), []):
            if row["effective_from"] <= roster_date and (
                row["effective_to"] is None or row["effective_to"] >= roster_date
            ):
                emp_id = row["employee_id"]
                if emp_id not in availability_map:
                    availability_map[emp_id] = row["availability_type"]
        return availability_map

    rows = (
        db.execute(
            text(
                """
                SELECT employee_id, availability_type
                FROM employee_availability
                WHERE day_of_week = :day_of_week
                  AND effective_from <= :roster_date
                  AND (effective_to IS NULL OR effective_to >= :roster_date)
                ORDER BY employee_id ASC,
                         effective_from DESC,
                         (effective_to IS NULL) ASC,
                         availability_id DESC
                """
            ),
            {
                "day_of_week": day_of_week,
                "roster_date": roster_date,
            },
        )
        .mappings()
        .all()
    )

    availability_map: dict[int, str] = {}
    for row in rows:
        emp_id = row["employee_id"]
        if emp_id not in availability_map:
            availability_map[emp_id] = row["availability_type"]
    return availability_map


def _get_approved_leave_employee_ids(db: Session, roster_date: date) -> set[int]:
    """
    Return employee IDs with an Approved leave covering roster_date.
    Pending, Rejected, and Cancelled leaves do not block scheduling.
    """
    snapshot = _get_active_monthly_snapshot(db, target_date=roster_date)
    if snapshot is not None:
        return {
            emp_id
            for emp_id, start_date, end_date in snapshot["approved_leaves"]
            if start_date <= roster_date <= end_date
        }

    rows = db.execute(
        text(
            """
            SELECT DISTINCT employee_id
            FROM leaves
            WHERE LOWER(TRIM(COALESCE(status, ''))) = 'approved'
              AND start_date <= :roster_date
              AND end_date >= :roster_date
            """
        ),
        {"roster_date": roster_date},
    ).scalars()
    return set(rows.all())


def _get_approved_comp_off_employee_ids(db: Session, roster_date: date) -> set[int]:
    """
    Return employee IDs with an Approved comp-off scheduled on roster_date (off_date).
    Only off_date blocks scheduling; earned_date on other (or current) dates does not.
    """
    snapshot = _get_active_monthly_snapshot(db, target_date=roster_date)
    if snapshot is not None:
        return set(snapshot["approved_comp_offs_by_date"].get(roster_date, ()))

    rows = db.execute(
        text(
            """
            SELECT DISTINCT employee_id
            FROM comp_offs
            WHERE LOWER(TRIM(COALESCE(status, ''))) = 'approved'
              AND off_date IS NOT NULL
              AND off_date = :roster_date
            """
        ),
        {"roster_date": roster_date},
    ).scalars()
    return set(rows.all())


def _get_working_roster_entries_by_employee(
    db: Session,
    roster_date: date,
    target_roster_id: int | None,
    exclude_entry_id: int | None = None,
) -> dict[int, list[dict[str, Any]]]:
    """
    Return existing Working roster entries on roster_date scoped to target_roster_id.

    Note: Shift-overlap checking (comparing shift_start/shift_end windows) will be
    introduced later when multiple shifts per day are supported. For the initial
    implementation, we assume at most one working assignment per employee per day.
    """
    if target_roster_id is None:
        return {}

    snapshot = _get_active_monthly_snapshot(
        db,
        target_date=roster_date,
        roster_id=target_roster_id,
    )
    if (
        snapshot is not None
        and exclude_entry_id is None
        and target_roster_id == snapshot["resolved_roster_id"]
    ):
        return {}

    sql = """
        SELECT re.entry_id, re.employee_id, re.assignment_id
        FROM roster_entries re
        INNER JOIN rosters r ON r.roster_id = re.roster_id
        WHERE re.roster_id = :roster_id
          AND re.roster_date = :roster_date
          AND LOWER(TRIM(COALESCE(re.schedule_status, ''))) = 'working'
          AND LOWER(TRIM(COALESCE(r.status, 'Draft'))) <> 'archived'
    """
    params: dict[str, Any] = {
        "roster_id": target_roster_id,
        "roster_date": roster_date,
    }
    if exclude_entry_id is not None:
        sql += " AND re.entry_id <> :exclude_entry_id"
        params["exclude_entry_id"] = exclude_entry_id

    rows = db.execute(text(sql), params).mappings().all()

    working_map: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        working_map.setdefault(row["employee_id"], []).append(dict(row))
    return working_map


def _has_existing_working_conflict(
    existing_entries: list[dict[str, Any]],
    selected_assignment_id: int,
    check_mode: str,
    exclude_entry_id: int | None,
) -> bool:
    """
    Determine whether existing Working entries on roster_date block this employee.

    Under the initial one-working-assignment-per-employee-per-day rule, any
    remaining Working entry in existing_entries is a conflict:
    - In 'allocation' mode, any existing Working entry prevents duplicate selection.
    - In 'validation' mode with exclude_entry_id, the verified target entry has already
      been removed from existing_entries, so any remaining Working entry (including a
      duplicate sharing the same assignment_id) is a conflict.
    - In 'validation' mode without exclude_entry_id, no entry is exempted, preventing
      duplicate Working entries from being accepted just because they share the same
      assignment_id.
    """
    return bool(existing_entries)


def _build_excluded_entry(
    employee: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    """Build a standardized excluded employee payload."""
    return {
        "employee_id": employee["employee_id"],
        "employee_code": employee["employee_code"],
        "full_name": employee["full_name"],
        "exclusion_reason": reason,
    }


def _validate_excluded_entry_context(
    db: Session,
    exclude_entry_id: int,
    *,
    resolved_roster_id: int | None,
    parsed_date: date,
    process_id: int,
    preferred_assignment_id: int | None,
) -> dict[str, Any]:
    """
    Fetch and validate an entry referenced by exclude_entry_id before ignoring it
    in working-conflict checks so unrelated or mismatched entries are never skipped.
    """
    entry_row = _fetch_roster_entry_with_context(db, exclude_entry_id)

    if resolved_roster_id is None or int(entry_row["roster_id"]) != resolved_roster_id:
        raise ValueError(
            f"exclude_entry_id {exclude_entry_id} belongs to roster {entry_row['roster_id']}, "
            f"which does not match target roster {resolved_roster_id}."
        )

    if entry_row["roster_date"] != parsed_date:
        raise ValueError(
            f"exclude_entry_id {exclude_entry_id} is on date {entry_row['roster_date'].isoformat()}, "
            f"which does not match requested roster_date {parsed_date.isoformat()}."
        )

    consistency_error = _validate_entry_consistency(
        entry_row=entry_row,
        expected_roster_id=resolved_roster_id,
        parsed_expected_date=parsed_date,
        expected_process_id=process_id,
    )
    if consistency_error is not None:
        raise ValueError(consistency_error)

    if _normalize_status(entry_row.get("schedule_status")) != "working":
        raise ValueError(
            f"exclude_entry_id {exclude_entry_id} has non-working status "
            f"'{entry_row.get('schedule_status')}' and cannot be excluded as a Working entry."
        )

    if (
        preferred_assignment_id is not None
        and int(entry_row["assignment_id"]) != preferred_assignment_id
    ):
        raise ValueError(
            f"exclude_entry_id {exclude_entry_id} references assignment "
            f"{entry_row['assignment_id']}, which does not match preferred_assignment_id "
            f"{preferred_assignment_id}."
        )

    return entry_row


def get_eligible_employees(
    db: Session,
    process_id: int,
    roster_date: date | datetime | str,
    roster_id: int | None = None,
    check_mode: str = "allocation",
    exclude_entry_id: int | None = None,
    preferred_assignment_id: int | None = None,
    *,
    _ignore_existing_working_entries: bool = False,
) -> dict[str, Any]:
    """
    Determine which employees are eligible to work on a given process and date.

    Supports two distinct modes:
    - 'allocation' (default): checks eligibility before creating a new roster entry.
      Requires a Draft roster for roster_date's month and year; employees with any
      Working entry on roster_date in that Draft roster are excluded.
    - 'validation': rechecks eligibility for an existing roster entry (across Draft,
      Published, or Finalised rosters) without treating the validated entry itself
      as a conflict, while still blocking incompatible working assignments.

    Evaluates:
    1. Employee Active status
    2. Active employee assignment matching the process, brand, and date range
    3. Process operating calendar (effective process_rules & process_day_rules)
    4. Employee weekday availability (explicit 'Available' required)
    5. Approved leaves overlapping roster_date
    6. Approved comp-off scheduled on roster_date (off_date)
    7. Existing Working roster entries on roster_date in the target roster
    8. Brand public holiday metadata (informational only; does not exclude)
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(process_id, int) or isinstance(process_id, bool) or process_id <= 0:
        raise ValueError("process_id must be a positive integer.")
    if roster_id is not None and (
        not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0
    ):
        raise ValueError("roster_id must be a positive integer when provided.")
    if preferred_assignment_id is not None and (
        not isinstance(preferred_assignment_id, int)
        or isinstance(preferred_assignment_id, bool)
        or preferred_assignment_id <= 0
    ):
        raise ValueError("preferred_assignment_id must be a positive integer when provided.")

    normalized_mode = _normalize_status(check_mode)
    if normalized_mode not in VALID_CHECK_MODES:
        raise ValueError(
            f"Invalid check_mode '{check_mode}'. Expected one of: allocation, validation."
        )
    if exclude_entry_id is not None:
        if (
            not isinstance(exclude_entry_id, int)
            or isinstance(exclude_entry_id, bool)
            or exclude_entry_id <= 0
        ):
            raise ValueError("exclude_entry_id must be a positive integer when provided.")
        if normalized_mode not in VALID_CHECK_MODES:
            raise ValueError("exclude_entry_id can only be provided when check_mode is 'allocation' or 'validation'.")

    parsed_date = _parse_roster_date(roster_date)
    pg_weekday = _to_postgres_weekday(parsed_date)

    try:
        process = _get_process(db, process_id)
        resolved_roster_id = _resolve_target_roster_id(
            db, parsed_date, roster_id, normalized_mode
        )
        excluded_entry_row: dict[str, Any] | None = None
        if exclude_entry_id is not None:
            if normalized_mode == "validation":
                excluded_entry_row = _validate_excluded_entry_context(
                    db,
                    exclude_entry_id,
                    resolved_roster_id=resolved_roster_id,
                    parsed_date=parsed_date,
                    process_id=process["process_id"],
                    preferred_assignment_id=preferred_assignment_id,
                )
            else:
                excluded_entry_row = _fetch_roster_entry_with_context(
                    db, exclude_entry_id
                )
                if (
                    resolved_roster_id is None
                    or int(excluded_entry_row["roster_id"]) != resolved_roster_id
                ):
                    raise ValueError(
                        f"exclude_entry_id {exclude_entry_id} belongs to roster "
                        f"{excluded_entry_row['roster_id']}, which does not match target roster {resolved_roster_id}."
                    )
        operating_info = _get_process_operating_info(
            db, process, parsed_date, pg_weekday
        )
        holiday_info = _get_public_holiday_info(
            db, brand_id=process["brand_id"], roster_date=parsed_date
        )
        process_operational = operating_info["process_operational"]
        required_staff = operating_info["required_staff"]

        employees = _get_all_employees(db)
        assignments_by_emp = _get_assignments_by_employee(
            db, process_id=process["process_id"], brand_id=process["brand_id"]
        )
        working_entries_by_emp = (
            {}
            if _ignore_existing_working_entries
            else _get_working_roster_entries_by_employee(
                db,
                roster_date=parsed_date,
                target_roster_id=resolved_roster_id,
                exclude_entry_id=exclude_entry_id,
            )
        )

        # Fetch availability, leave, and comp-off lookups only when the process is operational.
        availability_by_emp: dict[int, str] = {}
        approved_leave_emp_ids: set[int] = set()
        approved_comp_off_emp_ids: set[int] = set()
        if process_operational:
            availability_by_emp = _get_availability_by_employee(
                db, day_of_week=pg_weekday, roster_date=parsed_date
            )
            approved_leave_emp_ids = _get_approved_leave_employee_ids(db, parsed_date)
            approved_comp_off_emp_ids = _get_approved_comp_off_employee_ids(
                db, parsed_date
            )

        eligible_employees: list[dict[str, Any]] = []
        excluded_employees: list[dict[str, Any]] = []
        seen_employee_ids: set[int] = set()

        for employee in employees:
            emp_id = employee["employee_id"]
            if emp_id in seen_employee_ids:
                continue
            seen_employee_ids.add(emp_id)

            # 1. Employee status check
            emp_status = _normalize_status(employee.get("status"))
            if emp_status != "active":
                excluded_employees.append(
                    _build_excluded_entry(employee, "Employee is inactive")
                )
                continue

            # 2. Employee assignment check (process, brand, and date window)
            emp_assignments = assignments_by_emp.get(emp_id, [])
            emp_working_entries = working_entries_by_emp.get(emp_id, [])
            preferred_assignment_ids: set[int] | None = None
            if preferred_assignment_id is not None:
                preferred_assignment_ids = {preferred_assignment_id}
            elif (
                normalized_mode == "validation"
                and excluded_entry_row is not None
                and emp_id == int(excluded_entry_row["employee_id"])
            ):
                preferred_assignment_ids = {int(excluded_entry_row["assignment_id"])}
            valid_assignment, assignment_error = _select_valid_assignment(
                emp_assignments,
                parsed_date,
                preferred_assignment_ids,
            )
            if valid_assignment is None:
                excluded_employees.append(
                    _build_excluded_entry(employee, assignment_error)
                )
                continue

            # 3. Process operating calendar check
            if not process_operational:
                excluded_employees.append(
                    _build_excluded_entry(employee, "Process is not operational")
                )
                continue

            # 4. Employee availability check (explicit 'Available' required)
            availability_type = availability_by_emp.get(emp_id)
            normalized_availability = _normalize_status(availability_type)
            if not normalized_availability:
                excluded_employees.append(
                    _build_excluded_entry(
                        employee, "Employee has no availability record"
                    )
                )
                continue
            if normalized_availability == "weekly off":
                excluded_employees.append(
                    _build_excluded_entry(employee, "Employee has a weekly off")
                )
                continue
            if normalized_availability != "available":
                excluded_employees.append(
                    _build_excluded_entry(
                        employee, "Employee has no availability record"
                    )
                )
                continue

            # 5. Approved leave check
            if emp_id in approved_leave_emp_ids:
                excluded_employees.append(
                    _build_excluded_entry(employee, "Employee is on approved leave")
                )
                continue

            # 6. Approved comp-off check (scheduled off_date matches roster_date)
            if emp_id in approved_comp_off_emp_ids:
                excluded_employees.append(
                    _build_excluded_entry(employee, "Employee has an approved comp-off")
                )
                continue

            # 7. Existing roster entries check.
            # Shift-overlap support (checking shift_start/shift_end intervals) will be
            # introduced later when multiple shifts per day are supported; for now we
            # enforce one working assignment per employee per day.
            selected_assignment_id = valid_assignment["assignment_id"]
            if _has_existing_working_conflict(
                existing_entries=emp_working_entries,
                selected_assignment_id=selected_assignment_id,
                check_mode=normalized_mode,
                exclude_entry_id=exclude_entry_id,
            ):
                excluded_employees.append(
                    _build_excluded_entry(
                        employee, "Employee is already scheduled on this date"
                    )
                )
                continue

            eligible_employees.append(
                {
                    "employee_id": emp_id,
                    "employee_code": employee["employee_code"],
                    "full_name": employee["full_name"],
                    "assignment_id": selected_assignment_id,
                }
            )

        return {
            "process_id": process["process_id"],
            "roster_id": resolved_roster_id,
            "roster_date": parsed_date.isoformat(),
            "check_mode": normalized_mode,
            "required_staff": required_staff,
            "eligible_count": len(eligible_employees),
            "eligible_employees": eligible_employees,
            "excluded_employees": excluded_employees,
            "process_operational": process_operational,
            "is_public_holiday": holiday_info["is_public_holiday"],
            "holiday_name": holiday_info["holiday_name"],
            "message": operating_info["message"],
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        ValueError,
    ):
        raise
    except SQLAlchemyError as exc:
        logger.exception(
            "Database error checking eligibility for process_id=%s roster_id=%s roster_date=%s",
            process_id,
            roster_id,
            parsed_date.isoformat(),
        )
        raise RuntimeError(
            "Failed to query employee eligibility from the database."
        ) from exc


def _fetch_roster_entry_with_context(db: Session, entry_id: int) -> dict[str, Any]:
    """Fetch a roster_entries record together with referenced roster, employee, assignment, process, and brand."""
    row = (
        db.execute(
            text(
                """
                SELECT re.entry_id,
                       re.roster_id,
                       re.employee_id,
                       re.assignment_id,
                       re.roster_date,
                       re.schedule_status,
                       e.employee_id        AS existing_employee_id,
                       ea.assignment_id     AS existing_assignment_id,
                       ea.employee_id       AS assignment_employee_id,
                       ea.brand_id          AS assignment_brand_id,
                       ea.process_id        AS assignment_process_id,
                       ea.start_date        AS assignment_start_date,
                       ea.end_date          AS assignment_end_date,
                       ea.status            AS assignment_status,
                       p.process_id         AS existing_process_id,
                       p.brand_id           AS process_brand_id,
                       p.process_code       AS process_code,
                       p.process_name       AS process_name,
                       p.status             AS process_status,
                       b.brand_id           AS existing_brand_id,
                       r.roster_id          AS existing_roster_id,
                       r.month              AS roster_month,
                       r.year               AS roster_year,
                       r.status             AS roster_status
                FROM roster_entries re
                LEFT JOIN employees e ON e.employee_id = re.employee_id
                LEFT JOIN employee_assignments ea ON ea.assignment_id = re.assignment_id
                LEFT JOIN processes p ON p.process_id = ea.process_id
                LEFT JOIN brands b ON b.brand_id = p.brand_id
                LEFT JOIN rosters r ON r.roster_id = re.roster_id
                WHERE re.entry_id = :entry_id
                """
            ),
            {"entry_id": entry_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise RosterEntryNotFoundError(
            f"Roster entry with ID {entry_id} was not found."
        )
    return dict(row)


def _validate_entry_consistency(
    entry_row: dict[str, Any],
    expected_roster_id: int | None,
    parsed_expected_date: date | None,
    expected_process_id: int | None,
) -> str | None:
    """
    Verify structural and relational consistency of a roster entry before eligibility checks.
    Returns an error string if inconsistent, or None when consistent.
    """
    entry_id = int(entry_row["entry_id"])
    entry_date: date = entry_row["roster_date"]

    if entry_row["existing_roster_id"] is None:
        return f"Invalid roster entry {entry_id}: referenced roster {entry_row['roster_id']} does not exist."

    roster_status = _normalize_status(entry_row.get("roster_status"))
    if roster_status == "archived":
        return f"Invalid roster entry {entry_id}: roster {entry_row['roster_id']} is Archived."
    if roster_status not in {"draft", "published", "finalised"}:
        return (
            f"Invalid roster entry {entry_id}: roster {entry_row['roster_id']} "
            f"has unsupported status '{entry_row.get('roster_status')}'."
        )

    roster_month = int(entry_row["roster_month"])
    roster_year = int(entry_row["roster_year"])
    if entry_date.month != roster_month or entry_date.year != roster_year:
        return (
            f"Invalid roster entry {entry_id}: entry date {entry_date.isoformat()} "
            f"does not match roster month/year ({roster_year:04d}-{roster_month:02d})."
        )

    if expected_roster_id is not None and int(entry_row["roster_id"]) != expected_roster_id:
        return (
            f"Invalid roster entry {entry_id}: belongs to roster {entry_row['roster_id']}, "
            f"expected roster {expected_roster_id}."
        )

    if parsed_expected_date is not None and entry_date != parsed_expected_date:
        return (
            f"Invalid roster entry {entry_id}: entry date {entry_date.isoformat()} "
            f"does not match requested date {parsed_expected_date.isoformat()}."
        )

    if entry_row["existing_employee_id"] is None:
        return f"Invalid roster entry {entry_id}: referenced employee {entry_row['employee_id']} does not exist."

    if entry_row["existing_assignment_id"] is None:
        return f"Invalid roster entry {entry_id}: referenced assignment {entry_row['assignment_id']} does not exist."

    if int(entry_row["assignment_employee_id"]) != int(entry_row["employee_id"]):
        return (
            f"Invalid roster entry {entry_id}: assignment {entry_row['assignment_id']} "
            f"belongs to employee {entry_row['assignment_employee_id']}, not employee {entry_row['employee_id']}."
        )

    if (
        entry_row["existing_process_id"] is None
        or entry_row["existing_brand_id"] is None
        or int(entry_row["assignment_brand_id"]) != int(entry_row["process_brand_id"])
    ):
        return (
            f"Invalid roster entry {entry_id}: assignment {entry_row['assignment_id']} "
            "does not belong to a valid process and matching brand."
        )

    if (
        expected_process_id is not None
        and int(entry_row["assignment_process_id"]) != expected_process_id
    ):
        return (
            f"Invalid roster entry {entry_id}: assignment belongs to process "
            f"{entry_row['assignment_process_id']}, expected process {expected_process_id}."
        )

    assign_start = entry_row.get("assignment_start_date")
    assign_end = entry_row.get("assignment_end_date")
    if assign_start is None or assign_start > entry_date or (
        assign_end is not None and assign_end < entry_date
    ):
        return (
            f"Invalid roster entry {entry_id}: assignment {entry_row['assignment_id']} "
            f"is not valid on date {entry_date.isoformat()}."
        )

    schedule_status = entry_row.get("schedule_status")
    if _normalize_status(schedule_status) not in VALID_SCHEDULE_STATUS_MAP:
        return (
            f"Invalid roster entry {entry_id}: unsupported schedule_status '{schedule_status}'."
        )

    return None


def _build_entry_validation_result(
    entry_row: dict[str, Any],
    *,
    process_id: int | None,
    roster_date_iso: str,
    schedule_status: str | None,
    is_working_entry: bool,
    is_valid: bool,
    is_eligible: bool,
    validation_status: str,
    exclusion_reason: str | None,
    process_operational: bool,
    is_public_holiday: bool,
    holiday_name: str | None,
    message: str,
) -> dict[str, Any]:
    """Build a consistent response payload for validate_roster_entry_eligibility."""
    return {
        "entry_id": int(entry_row["entry_id"]),
        "roster_id": int(entry_row["roster_id"]),
        "employee_id": int(entry_row["employee_id"]),
        "assignment_id": int(entry_row["assignment_id"]),
        "process_id": process_id,
        "roster_date": roster_date_iso,
        "schedule_status": schedule_status,
        "is_working_entry": is_working_entry,
        "is_valid": is_valid,
        "is_eligible": is_eligible,
        "validation_status": validation_status,
        "exclusion_reason": exclusion_reason,
        "process_operational": process_operational,
        "is_public_holiday": is_public_holiday,
        "holiday_name": holiday_name,
        "message": message,
    }


def _validate_non_working_entry(
    db: Session,
    entry_row: dict[str, Any],
    canonical_schedule_status: str,
    operating_info: dict[str, Any],
    holiday_info: dict[str, Any],
) -> dict[str, Any]:
    """
    Validate a non-working roster entry against its backing scheduling condition:
    - Weekly Off: effective 'Weekly Off' availability record on entry date
    - Leave: Approved leave covering entry date
    - Comp-Off: Approved comp-off with off_date equal to entry date
    - Public Holiday Off: process brand has a public holiday on entry date
    """
    entry_date: date = entry_row["roster_date"]
    emp_id = int(entry_row["employee_id"])
    process_id = int(entry_row["assignment_process_id"])
    pg_weekday = _to_postgres_weekday(entry_date)
    normalized_status = _normalize_status(canonical_schedule_status)

    invalid_reason: str | None = None
    if normalized_status == "weekly off":
        availability_by_emp = _get_availability_by_employee(
            db, day_of_week=pg_weekday, roster_date=entry_date
        )
        availability_type = availability_by_emp.get(emp_id)
        normalized_availability = _normalize_status(availability_type)
        if not normalized_availability:
            invalid_reason = (
                "Employee has no effective Weekly Off availability record for this date"
            )
        elif normalized_availability != "weekly off":
            invalid_reason = (
                f"Employee availability on this date is '{availability_type}', not Weekly Off"
            )
    elif normalized_status == "leave":
        approved_leave_emp_ids = _get_approved_leave_employee_ids(db, entry_date)
        if emp_id not in approved_leave_emp_ids:
            invalid_reason = (
                "Employee does not have an Approved leave covering this date"
            )
    elif normalized_status == "comp-off":
        approved_comp_off_emp_ids = _get_approved_comp_off_employee_ids(db, entry_date)
        if emp_id not in approved_comp_off_emp_ids:
            invalid_reason = (
                "Employee does not have an Approved comp-off scheduled on this date"
            )
    elif normalized_status == "public holiday off":
        if not holiday_info["is_public_holiday"]:
            invalid_reason = "Date is not a public holiday for this process brand"

    if invalid_reason is not None:
        return _build_entry_validation_result(
            entry_row,
            process_id=process_id,
            roster_date_iso=entry_date.isoformat(),
            schedule_status=canonical_schedule_status,
            is_working_entry=False,
            is_valid=False,
            is_eligible=False,
            validation_status="Invalid",
            exclusion_reason=invalid_reason,
            process_operational=operating_info["process_operational"],
            is_public_holiday=holiday_info["is_public_holiday"],
            holiday_name=holiday_info["holiday_name"],
            message=f"Invalid non-working entry ({canonical_schedule_status}): {invalid_reason}.",
        )

    return _build_entry_validation_result(
        entry_row,
        process_id=process_id,
        roster_date_iso=entry_date.isoformat(),
        schedule_status=canonical_schedule_status,
        is_working_entry=False,
        is_valid=True,
        is_eligible=False,
        validation_status="Non-Working",
        exclusion_reason=f"Entry is non-working ({canonical_schedule_status})",
        process_operational=operating_info["process_operational"],
        is_public_holiday=holiday_info["is_public_holiday"],
        holiday_name=holiday_info["holiday_name"],
        message=(
            f"Entry is a valid non-working '{canonical_schedule_status}' entry; "
            "working-assignment eligibility validation was not applied."
        ),
    )


def validate_roster_entry_eligibility(
    db: Session,
    entry_id: int,
    expected_roster_id: int | None = None,
    expected_roster_date: date | datetime | str | None = None,
    expected_process_id: int | None = None,
) -> dict[str, Any]:
    """
    Validate an existing roster_entries record.

    - Performs consistency checks (employee exists, assignment exists and belongs to the
      same employee, valid process/brand match, non-archived roster and date consistency).
    - Validates non-working statuses (Weekly Off, Leave, Comp-Off, Public Holiday Off)
      against their underlying scheduling conditions without running working-eligibility checks.
    - For Working entries, validates the exact (employee_id, assignment_id) pair without
      treating the entry itself as a self-conflict, while detecting incompatible working
      assignments on the same date.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(entry_id, int) or isinstance(entry_id, bool) or entry_id <= 0:
        raise ValueError("entry_id must be a positive integer.")
    if expected_roster_id is not None and (
        not isinstance(expected_roster_id, int)
        or isinstance(expected_roster_id, bool)
        or expected_roster_id <= 0
    ):
        raise ValueError("expected_roster_id must be a positive integer when provided.")
    if expected_process_id is not None and (
        not isinstance(expected_process_id, int)
        or isinstance(expected_process_id, bool)
        or expected_process_id <= 0
    ):
        raise ValueError("expected_process_id must be a positive integer when provided.")

    parsed_expected_date = (
        _parse_roster_date(expected_roster_date)
        if expected_roster_date is not None
        else None
    )

    try:
        entry_row = _fetch_roster_entry_with_context(db, entry_id)
        entry_date: date = entry_row["roster_date"]
        emp_id = int(entry_row["employee_id"])
        entry_assignment_id = int(entry_row["assignment_id"])
        roster_id = int(entry_row["roster_id"])
        process_id = (
            int(entry_row["assignment_process_id"])
            if entry_row["assignment_process_id"] is not None
            else None
        )
        raw_schedule_status = entry_row["schedule_status"]
        normalized_schedule_status = _normalize_status(raw_schedule_status)
        canonical_schedule_status = VALID_SCHEDULE_STATUS_MAP.get(
            normalized_schedule_status, raw_schedule_status
        )
        is_working_entry = normalized_schedule_status == "working"

        consistency_error = _validate_entry_consistency(
            entry_row=entry_row,
            expected_roster_id=expected_roster_id,
            parsed_expected_date=parsed_expected_date,
            expected_process_id=expected_process_id,
        )
        if consistency_error is not None:
            return _build_entry_validation_result(
                entry_row,
                process_id=process_id,
                roster_date_iso=entry_date.isoformat(),
                schedule_status=canonical_schedule_status,
                is_working_entry=is_working_entry,
                is_valid=False,
                is_eligible=False,
                validation_status="Invalid",
                exclusion_reason=consistency_error,
                process_operational=False,
                is_public_holiday=False,
                holiday_name=None,
                message=consistency_error,
            )

        assert process_id is not None
        brand_id = int(entry_row["process_brand_id"])
        pg_weekday = _to_postgres_weekday(entry_date)
        process_info = {
            "process_id": process_id,
            "brand_id": brand_id,
            "process_code": entry_row["process_code"],
            "process_name": entry_row["process_name"],
            "status": entry_row["process_status"],
        }
        operating_info = _get_process_operating_info(
            db, process_info, entry_date, pg_weekday
        )
        holiday_info = _get_public_holiday_info(
            db, brand_id=brand_id, roster_date=entry_date
        )

        # Non-working entries undergo status-specific validation and never run
        # working-assignment eligibility checks.
        if not is_working_entry:
            return _validate_non_working_entry(
                db=db,
                entry_row=entry_row,
                canonical_schedule_status=canonical_schedule_status,
                operating_info=operating_info,
                holiday_info=holiday_info,
            )

        # Verify the exact assignment referenced by the Working entry is Active
        # so eligibility cannot silently pass via a different assignment for the same employee.
        assignment_status = _normalize_status(entry_row.get("assignment_status"))
        if assignment_status != "active":
            reason = "Employee assignment is not active"
            return _build_entry_validation_result(
                entry_row,
                process_id=process_id,
                roster_date_iso=entry_date.isoformat(),
                schedule_status=canonical_schedule_status,
                is_working_entry=True,
                is_valid=False,
                is_eligible=False,
                validation_status="Ineligible",
                exclusion_reason=reason,
                process_operational=operating_info["process_operational"],
                is_public_holiday=holiday_info["is_public_holiday"],
                holiday_name=holiday_info["holiday_name"],
                message=f"Working entry failed eligibility validation: {reason}.",
            )

        eligibility_report = get_eligible_employees(
            db=db,
            process_id=process_id,
            roster_date=entry_date,
            roster_id=roster_id,
            check_mode="validation",
            exclude_entry_id=int(entry_row["entry_id"]),
            preferred_assignment_id=entry_assignment_id,
        )

        # Match BOTH employee_id AND the exact assignment_id used in the roster entry.
        exact_eligible_match = next(
            (
                item
                for item in eligibility_report["eligible_employees"]
                if item["employee_id"] == emp_id
                and item["assignment_id"] == entry_assignment_id
            ),
            None,
        )
        excluded_match = next(
            (
                item
                for item in eligibility_report["excluded_employees"]
                if item["employee_id"] == emp_id
            ),
            None,
        )

        if exact_eligible_match is not None:
            return _build_entry_validation_result(
                entry_row,
                process_id=process_id,
                roster_date_iso=eligibility_report["roster_date"],
                schedule_status=canonical_schedule_status,
                is_working_entry=True,
                is_valid=True,
                is_eligible=True,
                validation_status="Eligible",
                exclusion_reason=None,
                process_operational=eligibility_report["process_operational"],
                is_public_holiday=eligibility_report["is_public_holiday"],
                holiday_name=eligibility_report["holiday_name"],
                message="Working entry passed eligibility validation.",
            )

        exclusion_reason = (
            excluded_match["exclusion_reason"]
            if excluded_match is not None
            else "Roster entry assignment does not match an eligible assignment for this employee"
        )
        return _build_entry_validation_result(
            entry_row,
            process_id=process_id,
            roster_date_iso=eligibility_report["roster_date"],
            schedule_status=canonical_schedule_status,
            is_working_entry=True,
            is_valid=False,
            is_eligible=False,
            validation_status="Ineligible",
            exclusion_reason=exclusion_reason,
            process_operational=eligibility_report["process_operational"],
            is_public_holiday=eligibility_report["is_public_holiday"],
            holiday_name=eligibility_report["holiday_name"],
            message=f"Working entry failed eligibility validation: {exclusion_reason}.",
        )

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        ValueError,
    ):
        raise
    except SQLAlchemyError as exc:
        logger.exception(
            "Database error validating eligibility for entry_id=%s", entry_id
        )
        raise RuntimeError(
            "Failed to validate roster entry eligibility from the database."
        ) from exc


def get_required_staff(
    db: Session,
    process_id: int,
    roster_date: date | datetime | str,
) -> dict[str, Any]:
    """
    Calculate the required number of employees for a process on a given date.

    Uses PostgreSQL weekday mapping (Sunday=0 .. Saturday=6) against the
    most recently effective process_rules row and its corresponding
    process_day_rules record.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(process_id, int) or isinstance(process_id, bool) or process_id <= 0:
        raise ValueError("process_id must be a positive integer.")

    parsed_date = _parse_roster_date(roster_date)
    pg_weekday = _to_postgres_weekday(parsed_date)

    try:
        process = _get_process(db, process_id)
        operating_info = _get_process_operating_info(
            db, process, parsed_date, pg_weekday
        )
        return {
            "process_id": int(process["process_id"]),
            "roster_date": parsed_date.isoformat(),
            "rule_id": operating_info["rule_id"],
            "day_rule_id": operating_info["day_rule_id"],
            "process_operational": operating_info["process_operational"],
            "required_staff": operating_info["required_staff"],
            "message": operating_info["message"],
        }
    except (ProcessNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception(
            "Database error calculating required staff for process_id=%s roster_date=%s",
            process_id,
            parsed_date.isoformat(),
        )
        raise RuntimeError(
            "Failed to calculate required staff from the database."
        ) from exc


# =============================================================================
# Module 3: Global Employee Allocation and Fairness
# =============================================================================


def _get_operational_processes_for_date(
    db: Session,
    parsed_date: date,
) -> list[dict[str, Any]]:
    """
    Fetch all processes ordered by process_id and return those operational on
    parsed_date using Module 2 (get_required_staff).
    """
    snapshot = _get_active_monthly_snapshot(db, target_date=parsed_date)
    if snapshot is not None:
        process_rows = snapshot["processes"]
    else:
        process_rows = (
            db.execute(
                text(
                    """
                    SELECT process_id, brand_id, process_code, process_name, status
                    FROM processes
                    ORDER BY process_id ASC
                    """
                )
            )
            .mappings()
            .all()
        )

    operational_processes: list[dict[str, Any]] = []
    for row in process_rows:
        process_id = int(row["process_id"])
        staff_info = get_required_staff(
            db=db,
            process_id=process_id,
            roster_date=parsed_date,
        )
        if staff_info["process_operational"]:
            operational_processes.append(
                {
                    "process_id": process_id,
                    "process_name": row["process_name"],
                    "required_staff": int(staff_info["required_staff"]),
                }
            )
    return operational_processes


def _get_process_allocation_data(
    db: Session,
    operational_processes: list[dict[str, Any]],
    parsed_date: date,
    resolved_roster_id: int,
    *,
    ignore_existing_working: bool = False,
) -> list[dict[str, Any]]:
    """
    Gather Module 1 eligibility data for each operational process on parsed_date
    against the already-resolved roster_id.
    """
    process_data_list: list[dict[str, Any]] = []

    for proc in operational_processes:
        eligibility = get_eligible_employees(
            db=db,
            process_id=proc["process_id"],
            roster_date=parsed_date,
            roster_id=resolved_roster_id,
            check_mode="validation" if ignore_existing_working else "allocation",
            _ignore_existing_working_entries=ignore_existing_working,
        )

        eligible_employees = eligibility["eligible_employees"]
        assignment_by_emp: dict[int, int] = {}
        name_by_emp: dict[int, str] = {}
        for emp in eligible_employees:
            if emp.get("employee_id") is None or emp.get("assignment_id") is None:
                raise ValueError(
                    f"Inconsistent eligibility data for process {proc['process_id']} on {parsed_date.isoformat()}."
                )
            emp_id = int(emp["employee_id"])
            assignment_by_emp[emp_id] = int(emp["assignment_id"])
            name_by_emp[emp_id] = str(emp["full_name"])

        process_data_list.append(
            {
                "process_id": proc["process_id"],
                "process_name": proc["process_name"],
                "required_staff": int(proc["required_staff"]),
                "eligible_employees": eligible_employees,
                "assignment_by_emp": assignment_by_emp,
                "name_by_emp": name_by_emp,
            }
        )

    return process_data_list


def _extract_history_working_dates(
    allocation_history: dict[int, Any] | None,
) -> dict[int, set[date]]:
    """
    Normalize in-memory preview allocation_history into {employee_id: set[date]}.

    Supports either rich tracking dicts ({employee_id: {"working_dates": set[date], ...}})
    or direct date collections ({employee_id: set[date] | list[date] | tuple[date, ...]}).
    """
    if not allocation_history:
        return {}

    dates_by_emp: dict[int, set[date]] = {}
    for raw_emp_id, value in allocation_history.items():
        if isinstance(raw_emp_id, bool) or not isinstance(raw_emp_id, int) or raw_emp_id <= 0:
            raise ValueError(
                "allocation_history keys must be positive integer employee IDs."
            )

        if isinstance(value, dict):
            raw_dates = value.get("working_dates", set())
        elif isinstance(value, (set, list, tuple)):
            raw_dates = value
        else:
            raise ValueError(
                "allocation_history values must be a dict containing 'working_dates' "
                "or a collection of dates."
            )

        emp_dates = dates_by_emp.setdefault(raw_emp_id, set())
        for item in raw_dates:
            emp_dates.add(_parse_roster_date(item))
    return dates_by_emp


def _get_employee_workload_metrics(
    db: Session,
    parsed_date: date,
    target_roster_id: int | None,
    allocation_history: dict[int, Any] | None = None,
) -> dict[int, dict[str, Any]]:
    """
    Compute per-employee workload history strictly before parsed_date without modifying DB state.

    Roster version selection rule for workload history:
    - Target month (parsed_date.year, parsed_date.month): uses strictly target_roster_id
      (the active Draft roster being allocated) so abandoned/older versions of the same
      month are never mixed in.
    - Earlier months: selects at most one non-Archived roster per (year, month),
      preferring Finalised > Published > latest Draft version.
    - Only entries with schedule_status = 'Working' strictly before parsed_date
      (re.roster_date < :roster_date) are counted, deduplicated per
      (employee_id, roster_date), and merged with optional in-memory preview
      allocation_history (also filtered to < parsed_date and deduplicated by date).
    """
    snapshot = _get_active_monthly_snapshot(
        db,
        target_date=parsed_date,
        roster_id=target_roster_id,
    )
    if snapshot is not None:
        rows = [
            r
            for r in snapshot["prior_working_rows"]
            if r["roster_date"] < parsed_date
        ]
    else:
        prior_roster_rows = db.execute(
            text(
                """
                SELECT DISTINCT ON (year, month) roster_id
                FROM rosters
                WHERE (year < :target_year OR (year = :target_year AND month < :target_month))
                  AND LOWER(TRIM(COALESCE(status, 'Draft'))) <> 'archived'
                ORDER BY year ASC,
                         month ASC,
                         CASE LOWER(TRIM(COALESCE(status, 'Draft')))
                             WHEN 'finalised' THEN 1
                             WHEN 'published' THEN 2
                             ELSE 3
                         END ASC,
                         version DESC,
                         roster_id DESC
                """
            ),
            {
                "target_year": parsed_date.year,
                "target_month": parsed_date.month,
            },
        ).scalars()

        history_roster_ids = list(prior_roster_rows.all())
        if target_roster_id is not None and target_roster_id not in history_roster_ids:
            history_roster_ids.append(target_roster_id)

        rows = []
        if history_roster_ids:
            query = text(
                """
                SELECT DISTINCT re.employee_id, re.roster_date, re.roster_id
                FROM roster_entries re
                INNER JOIN rosters r ON r.roster_id = re.roster_id
                WHERE re.roster_id IN :roster_ids
                  AND LOWER(TRIM(COALESCE(re.schedule_status, ''))) = 'working'
                  AND LOWER(TRIM(COALESCE(r.status, 'Draft'))) <> 'archived'
                  AND re.roster_date < :roster_date
                """
            ).bindparams(bindparam("roster_ids", expanding=True))

            rows = db.execute(
                query,
                {
                    "roster_ids": history_roster_ids,
                    "roster_date": parsed_date,
                },
            ).mappings().all()

    monthly_dates_by_emp: dict[int, set[date]] = {}
    prior_dates_by_emp: dict[int, set[date]] = {}
    for row in rows:
        emp_id = int(row["employee_id"])
        entry_date: date = row["roster_date"]
        entry_roster_id = int(row["roster_id"])

        if (
            target_roster_id is not None
            and entry_roster_id == target_roster_id
            and entry_date.year == parsed_date.year
            and entry_date.month == parsed_date.month
        ):
            monthly_dates_by_emp.setdefault(emp_id, set()).add(entry_date)

        if entry_date < parsed_date:
            prior_dates_by_emp.setdefault(emp_id, set()).add(entry_date)

    preview_dates_by_emp = _extract_history_working_dates(allocation_history)
    for emp_id, preview_dates in preview_dates_by_emp.items():
        for preview_date in preview_dates:
            if preview_date >= parsed_date:
                continue
            prior_dates_by_emp.setdefault(emp_id, set()).add(preview_date)
            if (
                preview_date.year == parsed_date.year
                and preview_date.month == parsed_date.month
            ):
                monthly_dates_by_emp.setdefault(emp_id, set()).add(preview_date)

    if not monthly_dates_by_emp and not prior_dates_by_emp:
        return {}

    metrics_by_emp: dict[int, dict[str, Any]] = {}
    all_emp_ids = set(monthly_dates_by_emp.keys()) | set(prior_dates_by_emp.keys())
    for emp_id in all_emp_ids:
        monthly_days = len(monthly_dates_by_emp.get(emp_id, set()))
        prior_dates = prior_dates_by_emp.get(emp_id, set())

        consecutive_days = 0
        cursor = parsed_date - timedelta(days=1)
        while cursor in prior_dates:
            consecutive_days += 1
            cursor -= timedelta(days=1)

        last_working_date = max(prior_dates) if prior_dates else None
        metrics_by_emp[emp_id] = {
            "monthly_working_days": monthly_days,
            "consecutive_working_days": consecutive_days,
            "last_working_date": last_working_date,
        }

    return metrics_by_emp


def _calculate_process_priority(
    process_data: dict[str, Any],
) -> tuple[int, int, int]:
    """
    Order processes with the least staffing flexibility first:
    1. Lowest staffing flexibility gap (eligible_count - required_staff)
    2. Lowest eligible employee count
    3. Lowest process_id as the final deterministic tie-breaker
    """
    eligible_count = len(process_data["eligible_employees"])
    required_staff = int(process_data["required_staff"])
    flexibility_gap = eligible_count - required_staff
    return (
        flexibility_gap,
        eligible_count,
        int(process_data["process_id"]),
    )


def _calculate_employee_fairness(
    employee_id: int,
    workload_metrics: dict[int, dict[str, Any]],
) -> tuple[int, int, date, int]:
    """
    Compute lexicographical fairness key for an employee:
    1. Fewer monthly Working days
    2. Fewer consecutive Working days immediately before roster_date
    3. Earlier last Working date (employees with no history sort first via date.min)
    4. Lower employee_id
    """
    metrics = workload_metrics.get(employee_id)
    if metrics is None:
        return (0, 0, date.min, employee_id)

    last_date = metrics["last_working_date"]
    return (
        int(metrics["monthly_working_days"]),
        int(metrics["consecutive_working_days"]),
        last_date if last_date is not None else date.min,
        employee_id,
    )


def _select_employees_for_process(
    process_data_list: list[dict[str, Any]],
    workload_metrics: dict[int, dict[str, Any]],
) -> dict[int, list[dict[str, Any]]]:
    """
    Compute a global maximum-cardinality matching between process staffing slots
    and eligible employees using BFS augmenting paths.

    Slots are processed in constrained-process priority order, and candidate
    employees are explored and selected in lexicographical fairness order so
    each step matches the fairest reachable unmatched employee while allowing
    reassignment through augmenting paths to prevent avoidable shortages.
    """
    prioritized_processes = sorted(
        process_data_list,
        key=_calculate_process_priority,
    )

    slots: list[dict[str, Any]] = []
    employee_fairness: dict[int, tuple[int, int, date, int]] = {}
    slot_candidates: list[list[int]] = []

    for proc in prioritized_processes:
        req = int(proc["required_staff"])
        if req <= 0:
            continue

        proc_emp_ids: list[int] = []
        for emp in proc["eligible_employees"]:
            emp_id = int(emp["employee_id"])
            if emp_id not in employee_fairness:
                employee_fairness[emp_id] = _calculate_employee_fairness(
                    emp_id, workload_metrics
                )
            proc_emp_ids.append(emp_id)

        proc_emp_ids.sort(key=lambda eid: employee_fairness[eid])
        for _ in range(req):
            slots.append(proc)
            slot_candidates.append(proc_emp_ids)

    matched_slot_to_emp: dict[int, int] = {}
    matched_emp_to_slot: dict[int, int] = {}

    # Find an augmenting path for each slot via BFS, picking the reachable unmatched
    # employee with the best (lowest) fairness rank so max cardinality, process
    # priority, and fairness are all respected deterministically.
    for start_slot in range(len(slots)):
        queue: deque[int] = deque([start_slot])
        parent_slot: dict[int, int | None] = {start_slot: None}
        via_emp: dict[int, int] = {}
        best_terminal: tuple[tuple[int, int, date, int], int, int] | None = None

        while queue:
            curr_slot = queue.popleft()
            for emp_id in slot_candidates[curr_slot]:
                if emp_id not in matched_emp_to_slot:
                    fairness_key = employee_fairness[emp_id]
                    if best_terminal is None or fairness_key < best_terminal[0]:
                        best_terminal = (fairness_key, emp_id, curr_slot)
                else:
                    next_slot = matched_emp_to_slot[emp_id]
                    if next_slot not in parent_slot:
                        parent_slot[next_slot] = curr_slot
                        via_emp[next_slot] = emp_id
                        queue.append(next_slot)

        if best_terminal is not None:
            _, target_emp, curr = best_terminal
            while curr is not None:
                matched_slot_to_emp[curr] = target_emp
                matched_emp_to_slot[target_emp] = curr
                if curr == start_slot:
                    break
                target_emp = via_emp[curr]
                curr = parent_slot[curr]

    assigned_by_process: dict[int, list[dict[str, Any]]] = {
        proc["process_id"]: [] for proc in process_data_list
    }
    for slot_idx, emp_id in matched_slot_to_emp.items():
        proc = slots[slot_idx]
        proc_id = proc["process_id"]
        assigned_by_process[proc_id].append(
            {
                "employee_id": emp_id,
                "employee_name": proc["name_by_emp"][emp_id],
                "assignment_id": proc["assignment_by_emp"][emp_id],
            }
        )

    for proc_id, emp_list in assigned_by_process.items():
        emp_list.sort(key=lambda item: employee_fairness[item["employee_id"]])

    return assigned_by_process


def _build_allocation_response(
    parsed_date: date,
    resolved_roster_id: int,
    process_data_list: list[dict[str, Any]],
    assigned_by_process: dict[int, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Assemble the final structured allocation response, summary, and shortages."""
    allocations: list[dict[str, Any]] = []
    shortages: list[dict[str, Any]] = []
    assigned_employee_ids: set[int] = set()

    total_required = 0
    total_assigned = 0

    for proc in sorted(process_data_list, key=lambda item: item["process_id"]):
        proc_id = int(proc["process_id"])
        req = int(proc["required_staff"])
        assigned_employees = assigned_by_process.get(proc_id, [])
        assigned_count = len(assigned_employees)
        shortage = max(0, req - assigned_count)

        total_required += req
        total_assigned += assigned_count
        for emp in assigned_employees:
            assigned_employee_ids.add(int(emp["employee_id"]))

        allocations.append(
            {
                "process_id": proc_id,
                "process_name": proc["process_name"],
                "required_staff": req,
                "assigned_staff": assigned_count,
                "shortage": shortage,
                "assigned_employees": assigned_employees,
            }
        )

        if shortage > 0:
            shortages.append(
                {
                    "process_id": proc_id,
                    "process_name": proc["process_name"],
                    "required_staff": req,
                    "assigned_staff": assigned_count,
                    "shortage": shortage,
                }
            )

    total_shortage = max(0, total_required - total_assigned)
    if not allocations:
        message = f"No operational processes found for {parsed_date.isoformat()}."
    elif total_shortage > 0:
        message = (
            f"Allocation completed with a total staffing shortage of {total_shortage}."
        )
    else:
        message = "Allocation completed successfully."

    return {
        "roster_id": resolved_roster_id,
        "roster_date": parsed_date.isoformat(),
        "summary": {
            "total_processes": len(allocations),
            "total_required_staff": total_required,
            "total_assigned_staff": total_assigned,
            "total_shortage": total_shortage,
            "unique_employees_assigned": len(assigned_employee_ids),
        },
        "allocations": allocations,
        "shortages": shortages,
        "message": message,
    }


def allocate_employees_for_date(
    db: Session,
    roster_date: date | datetime | str,
    roster_id: int | None = None,
    allocation_history: dict[int, Any] | None = None,
) -> dict[str, Any]:
    """
    Globally allocate eligible employees across all operational processes for a
    single roster_date without modifying database records.

    Combines Module 2 (required staffing), Module 1 (employee eligibility),
    workload fairness ranking (combining database history and optional in-memory
    preview allocation_history), and maximum-cardinality bipartite matching with
    augmenting paths.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if roster_id is not None and (
        not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0
    ):
        raise ValueError("roster_id must be a positive integer when provided.")
    if allocation_history is not None and not isinstance(allocation_history, dict):
        raise ValueError("allocation_history must be a dictionary keyed by employee_id.")

    parsed_date = _parse_roster_date(roster_date)

    try:
        # Resolve and validate the target Draft roster upfront (even when no
        # processes are operational) so allocation never runs without a valid Draft.
        resolved_roster_id = _resolve_target_roster_id(
            db, parsed_date, roster_id, "allocation"
        )
        assert resolved_roster_id is not None

        operational_processes = _get_operational_processes_for_date(db, parsed_date)
        if not operational_processes:
            return _build_allocation_response(parsed_date, resolved_roster_id, [], {})

        process_data_list = _get_process_allocation_data(
            db,
            operational_processes,
            parsed_date,
            resolved_roster_id=resolved_roster_id,
        )
        workload_metrics = _get_employee_workload_metrics(
            db,
            parsed_date,
            target_roster_id=resolved_roster_id,
            allocation_history=allocation_history,
        )
        assigned_by_process = _select_employees_for_process(
            process_data_list,
            workload_metrics,
        )
        return _build_allocation_response(
            parsed_date,
            resolved_roster_id,
            process_data_list,
            assigned_by_process,
        )

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        ValueError,
    ):
        raise
    except SQLAlchemyError as exc:
        logger.exception(
            "Database error allocating employees for roster_date=%s roster_id=%s",
            parsed_date.isoformat(),
            roster_id,
        )
        raise RuntimeError(
            "Failed to allocate employees for date from the database."
        ) from exc


# =============================================================================
# Module 4: Monthly Roster Generation
# =============================================================================


def _ensure_roster_has_no_entries(db: Session, roster_id: int) -> None:
    """
    Ensure the target Draft roster has zero existing records in roster_entries
    (across all schedule statuses) before monthly preview generation runs.
    """
    existing_entry_id = (
        db.execute(
            text(
                """
                SELECT entry_id
                FROM roster_entries
                WHERE roster_id = :roster_id
                LIMIT 1
                """
            ),
            {"roster_id": roster_id},
        )
        .scalars()
        .first()
    )
    if existing_entry_id is not None:
        raise RosterAlreadyPopulatedError(
            f"Roster ID {roster_id} already contains existing roster entries. "
            "Monthly roster generation is only allowed on an empty Draft roster."
        )


def _update_allocation_history(
    allocation_history: dict[int, dict[str, Any]],
    allocated_date: date,
    day_allocation: dict[str, Any],
) -> None:
    """
    Update in-memory preview allocation_history after a day's allocation succeeds.

    Tracks deduplicated Working dates per employee along with monthly Working days,
    consecutive Working days ending on last_working_date, and last_working_date.
    """
    assigned_emp_ids: set[int] = set()
    for proc in day_allocation.get("allocations", []):
        for emp in proc.get("assigned_employees", []):
            assigned_emp_ids.add(int(emp["employee_id"]))

    for emp_id in assigned_emp_ids:
        record = allocation_history.get(emp_id)
        if record is None:
            record = {
                "working_dates": set(),
                "monthly_working_days": 0,
                "consecutive_working_days": 0,
                "last_working_date": None,
            }
            allocation_history[emp_id] = record

        working_dates: set[date] = record["working_dates"]
        if allocated_date in working_dates:
            continue
        working_dates.add(allocated_date)

        last_date = max(working_dates)
        streak = 0
        cursor = last_date
        while cursor in working_dates:
            streak += 1
            cursor -= timedelta(days=1)

        record["monthly_working_days"] = sum(
            1
            for d in working_dates
            if d.year == allocated_date.year and d.month == allocated_date.month
        )
        record["consecutive_working_days"] = streak
        record["last_working_date"] = last_date


def _fetch_employee_preferences_map(db: Session) -> dict[int, dict[str, Any]]:
    """Load optional soft scheduling preferences keyed by employee_id."""
    try:
        rows = (
            db.execute(
                text(
                    """
                    SELECT
                        employee_id,
                        preferred_process_id,
                        preferred_off_days,
                        avoid_days,
                        max_consecutive_days
                    FROM employee_preferences
                    """
                )
            )
            .mappings()
            .all()
        )
    except SQLAlchemyError:
        return {}

    def _to_int_set(raw: Any) -> set[int]:
        if raw is None:
            return set()
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                return set()
        if not isinstance(raw, list):
            return set()
        return {int(v) for v in raw if isinstance(v, (int, str)) and str(v).isdigit()}

    prefs: dict[int, dict[str, Any]] = {}
    for row in rows:
        eid = int(row["employee_id"])
        prefs[eid] = {
            "preferred_process_id": (
                int(row["preferred_process_id"])
                if row["preferred_process_id"] is not None
                else None
            ),
            "preferred_off_days": _to_int_set(row.get("preferred_off_days")),
            "avoid_days": _to_int_set(row.get("avoid_days")),
            "max_consecutive_days": int(row.get("max_consecutive_days") or 5),
        }
    return prefs


def _allocate_day_with_policies(
    db: Session,
    *,
    current_date: date,
    resolved_roster_id: int,
    allocation_history: dict[int, dict[str, Any]],
    weekly_off_mode: str,
    weekly_offs_per_week: int,
    use_preferences: bool,
    prefs_map: dict[int, dict[str, Any]],
    weekend_worked_counts: dict[int, int],
    iso_week_worked_counts: dict[tuple[int, tuple[int, int]], int],
) -> tuple[dict[str, Any], list[int], int, int]:
    """
    Execute one calendar day of allocation supporting optional fair_rotating weekly offs
    and soft employee preference ranking while respecting all hard eligibility constraints.
    Returns (day_allocation_dict, rotating_rest_employee_ids, pref_hits, pref_checks).
    """
    operational_processes = _get_operational_processes_for_date(db, current_date)
    if not operational_processes:
        return _build_allocation_response(current_date, resolved_roster_id, [], {}), [], 0, 0

    process_data_list = _get_process_allocation_data(
        db,
        operational_processes,
        current_date,
        resolved_roster_id=resolved_roster_id,
    )
    workload_metrics = _get_employee_workload_metrics(
        db,
        current_date,
        target_roster_id=resolved_roster_id,
        allocation_history=allocation_history,
    )

    pg_dow = _to_postgres_weekday(current_date)
    iso_year, iso_week, _ = current_date.isocalendar()
    is_weekend = pg_dow in (0, 6)
    resting_emp_ids: list[int] = []

    if weekly_off_mode == "fair_rotating":
        all_candidates: set[int] = set()
        for proc in process_data_list:
            for emp in proc["eligible_employees"]:
                all_candidates.add(int(emp["employee_id"]))

        if all_candidates:
            min_weekend_worked = min(weekend_worked_counts.get(eid, 0) for eid in all_candidates)
            max_shifts_per_week = max(1, 7 - weekly_offs_per_week)

            def _rest_need_sort_key(eid: int) -> tuple:
                streak = int((workload_metrics.get(eid) or {}).get("consecutive_working_days", 0))
                week_worked = iso_week_worked_counts.get((eid, (iso_year, iso_week)), 0)
                pref = prefs_map.get(eid) if use_preferences else None
                wants_rest_today = bool(
                    pref is not None
                    and (pg_dow in pref["preferred_off_days"] or pg_dow in pref["avoid_days"])
                )
                return (
                    -(1 if streak >= max_shifts_per_week else 0),
                    -(1 if week_worked >= max_shifts_per_week else 0),
                    -(1 if (is_weekend and weekend_worked_counts.get(eid, 0) > min_weekend_worked) else 0),
                    -(1 if wants_rest_today else 0),
                    -(1 if ((eid + iso_week) % 7 == pg_dow) else 0),
                    -week_worked,
                    eid,
                )

            ordered_for_rest = sorted(all_candidates, key=_rest_need_sort_key)
            resting_set: set[int] = set()
            for eid in ordered_for_rest:
                streak = int((workload_metrics.get(eid) or {}).get("consecutive_working_days", 0))
                week_worked = iso_week_worked_counts.get((eid, (iso_year, iso_week)), 0)
                pref = prefs_map.get(eid) if use_preferences else None
                wants_rest_today = bool(
                    pref is not None
                    and (pg_dow in pref["preferred_off_days"] or pg_dow in pref["avoid_days"])
                )
                needs_rest = (
                    streak >= max_shifts_per_week
                    or week_worked >= max_shifts_per_week
                    or (is_weekend and weekend_worked_counts.get(eid, 0) > min_weekend_worked)
                    or wants_rest_today
                    or ((eid + iso_week) % 7 == pg_dow)
                )
                if not needs_rest:
                    continue

                # Ensure letting eid rest does not starve required headcount on any process
                safe_to_rest = True
                for proc in process_data_list:
                    proc_emp_ids = {int(e["employee_id"]) for e in proc["eligible_employees"]}
                    if eid not in proc_emp_ids:
                        continue
                    remaining = [x for x in proc_emp_ids if x not in resting_set and x != eid]
                    if len(remaining) < int(proc["required_staff"]):
                        safe_to_rest = False
                        break
                if safe_to_rest:
                    resting_set.add(eid)
                    resting_emp_ids.append(eid)

            if resting_set:
                process_data_list = [
                    {
                        **proc,
                        "eligible_employees": [
                            emp
                            for emp in proc["eligible_employees"]
                            if int(emp["employee_id"]) not in resting_set
                        ],
                    }
                    for proc in process_data_list
                ]

    effective_metrics = dict(workload_metrics)
    if use_preferences and prefs_map:
        for proc in process_data_list:
            pid = int(proc["process_id"])
            for emp in proc["eligible_employees"]:
                eid = int(emp["employee_id"])
                pref = prefs_map.get(eid)
                if pref is None:
                    continue
                base_m = effective_metrics.get(
                    eid,
                    {
                        "monthly_working_days": 0,
                        "consecutive_working_days": 0,
                        "last_working_date": None,
                    },
                )
                penalty = 0
                if pg_dow in pref["avoid_days"] or pg_dow in pref["preferred_off_days"]:
                    penalty += 3
                if int(base_m["consecutive_working_days"]) >= int(pref["max_consecutive_days"]):
                    penalty += 2
                if pref["preferred_process_id"] is not None and pref["preferred_process_id"] != pid:
                    penalty += 1
                effective_metrics[eid] = {
                    **base_m,
                    "monthly_working_days": int(base_m["monthly_working_days"]) + penalty,
                }

    assigned_by_process = _select_employees_for_process(
        process_data_list,
        effective_metrics,
    )
    response = _build_allocation_response(
        current_date,
        resolved_roster_id,
        process_data_list,
        assigned_by_process,
    )

    pref_hits = 0
    pref_checks = 0
    for proc_alloc in response.get("allocations", []):
        pid = int(proc_alloc["process_id"])
        for emp in proc_alloc.get("assigned_employees", []):
            eid = int(emp["employee_id"])
            iso_week_worked_counts[(eid, (iso_year, iso_week))] = (
                iso_week_worked_counts.get((eid, (iso_year, iso_week)), 0) + 1
            )
            if is_weekend:
                weekend_worked_counts[eid] = weekend_worked_counts.get(eid, 0) + 1
            if use_preferences and eid in prefs_map:
                pref_checks += 1
                p = prefs_map[eid]
                if p["preferred_process_id"] in (None, pid) and pg_dow not in p["avoid_days"]:
                    pref_hits += 1

    return response, resting_emp_ids, pref_hits, pref_checks


def generate_monthly_roster(
    db: Session,
    month: int,
    year: int,
    roster_id: int | None = None,
    *,
    weekly_off_mode: str = "strict_rules",
    weekly_offs_per_week: int = 1,
    use_preferences: bool = False,
) -> dict[str, Any]:
    """
    Generate a complete read-only monthly roster preview by resolving the target
    Draft roster, confirming it has no existing entries, and allocating every
    calendar day in the month while maintaining fairness, optional rotating
    weekly offs, and optional soft preference weights.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(month, int) or isinstance(month, bool) or month < 1 or month > 12:
        raise ValueError("month must be an integer between 1 and 12.")
    if not isinstance(year, int) or isinstance(year, bool) or year < 2000 or year > 2100:
        raise ValueError("year must be an integer between 2000 and 2100.")
    if roster_id is not None and (
        not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0
    ):
        raise ValueError("roster_id must be a positive integer when provided.")

    normalized_wo_mode = str(weekly_off_mode or "strict_rules").strip().lower()
    if normalized_wo_mode not in {"strict_rules", "fair_rotating"}:
        raise ValueError("weekly_off_mode must be 'strict_rules' or 'fair_rotating'.")
    if (
        not isinstance(weekly_offs_per_week, int)
        or isinstance(weekly_offs_per_week, bool)
        or weekly_offs_per_week not in {1, 2}
    ):
        raise ValueError("weekly_offs_per_week must be 1 or 2.")

    _, total_days = calendar.monthrange(year, month)

    try:
        resolved_roster_id = _resolve_target_roster_id(
            db, date(year, month, 1), roster_id, "allocation"
        )
        assert resolved_roster_id is not None

        _ensure_roster_has_no_entries(db, resolved_roster_id)

        prefs_map = _fetch_employee_preferences_map(db) if use_preferences else {}
        weekend_worked_counts: dict[int, int] = {}
        iso_week_worked_counts: dict[tuple[int, tuple[int, int]], int] = {}
        total_rotating_rest_days = 0
        total_pref_hits = 0
        total_pref_checks = 0

        daily_rosters: list[dict[str, Any]] = []
        distinct_operational_process_ids: set[int] = set()
        allocation_history: dict[int, dict[str, Any]] = {}
        total_operational_days = 0
        total_process_days = 0
        total_required_staff = 0
        total_assigned_staff = 0
        total_shortage = 0

        session_info = getattr(db, "info", None)
        has_session_info = isinstance(session_info, dict)
        prev_snapshot = (
            session_info.get("_roster_monthly_snapshot") if has_session_info else None
        )
        if has_session_info:
            session_info["_roster_monthly_snapshot"] = _build_monthly_snapshot(
                db,
                month=month,
                year=year,
                resolved_roster_id=resolved_roster_id,
            )

        try:
            for day in range(1, total_days + 1):
                current_date = date(year, month, day)
                if normalized_wo_mode == "strict_rules" and not use_preferences:
                    day_allocation = allocate_employees_for_date(
                        db,
                        current_date,
                        roster_id=resolved_roster_id,
                        allocation_history=allocation_history,
                    )
                    resting_ids = []
                    d_hits, d_checks = 0, 0
                else:
                    day_allocation, resting_ids, d_hits, d_checks = _allocate_day_with_policies(
                        db,
                        current_date=current_date,
                        resolved_roster_id=resolved_roster_id,
                        allocation_history=allocation_history,
                        weekly_off_mode=normalized_wo_mode,
                        weekly_offs_per_week=weekly_offs_per_week,
                        use_preferences=bool(use_preferences),
                        prefs_map=prefs_map,
                        weekend_worked_counts=weekend_worked_counts,
                        iso_week_worked_counts=iso_week_worked_counts,
                    )
                total_rotating_rest_days += len(resting_ids)
                total_pref_hits += d_hits
                total_pref_checks += d_checks

                raw_allocations = day_allocation.get("allocations", [])
                day_summary = day_allocation.get("summary", {})
                is_operational_day = len(raw_allocations) > 0

                processes: list[dict[str, Any]] = []
                for proc in raw_allocations:
                    proc_id = int(proc["process_id"])
                    distinct_operational_process_ids.add(proc_id)
                    processes.append(
                        {
                            "process_id": proc_id,
                            "process_name": proc.get("process_name"),
                            "required_staff": int(proc["required_staff"]),
                            "assigned_staff": int(proc["assigned_staff"]),
                            "shortage": int(proc["shortage"]),
                            "assigned_employees": list(proc.get("assigned_employees", [])),
                        }
                    )

                if is_operational_day:
                    total_operational_days += 1
                    total_process_days += len(processes)
                    day_required = int(day_summary.get("total_required_staff", 0))
                    day_assigned = int(day_summary.get("total_assigned_staff", 0))
                    day_shortage = int(day_summary.get("total_shortage", 0))
                else:
                    day_required = 0
                    day_assigned = 0
                    day_shortage = 0

                total_required_staff += day_required
                total_assigned_staff += day_assigned
                total_shortage += day_shortage

                daily_rosters.append(
                    {
                        "date": current_date.isoformat(),
                        "is_operational_day": is_operational_day,
                        "total_required_staff": day_required,
                        "total_assigned_staff": day_assigned,
                        "total_shortage": day_shortage,
                        "rotating_rest_employee_ids": resting_ids,
                        "processes": processes,
                    }
                )

                _update_allocation_history(
                    allocation_history,
                    current_date,
                    day_allocation,
                )
        finally:
            if has_session_info:
                if prev_snapshot is None:
                    session_info.pop("_roster_monthly_snapshot", None)
                else:
                    session_info["_roster_monthly_snapshot"] = prev_snapshot

        emp_shift_totals = [
            sum(
                1
                for dt in rec.get("working_dates", set())
                if dt.year == year and dt.month == month
            )
            for rec in allocation_history.values()
        ]
        min_shifts = min(emp_shift_totals) if emp_shift_totals else 0
        max_shifts = max(emp_shift_totals) if emp_shift_totals else 0
        weekend_vals = list(weekend_worked_counts.values())
        weekend_spread = (
            (max(weekend_vals) - min(weekend_vals)) if weekend_vals else 0
        )
        pref_fit_pct = (
            round((total_pref_hits / total_pref_checks) * 100.0, 1)
            if total_pref_checks > 0
            else (100.0 if use_preferences else None)
        )

        return {
            "roster_id": resolved_roster_id,
            "month": month,
            "year": year,
            "total_days": total_days,
            "total_operational_days": total_operational_days,
            "total_processes": len(distinct_operational_process_ids),
            "total_process_days": total_process_days,
            "total_required_staff": total_required_staff,
            "total_assigned_staff": total_assigned_staff,
            "total_shortage": total_shortage,
            "is_fully_staffed": total_shortage == 0,
            "weekly_off_mode": normalized_wo_mode,
            "use_preferences": bool(use_preferences),
            "preference_fit_pct": pref_fit_pct,
            "weekly_off_equity": {
                "weekly_off_mode": normalized_wo_mode,
                "weekly_offs_per_week": weekly_offs_per_week,
                "total_rotating_rest_days": total_rotating_rest_days,
                "min_working_days": min_shifts,
                "max_working_days": max_shifts,
                "workload_spread": max_shifts - min_shifts,
                "weekend_shift_spread": weekend_spread,
            },
            "daily_rosters": daily_rosters,
            "message": "Monthly roster preview generated successfully.",
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        RosterAlreadyPopulatedError,
        ValueError,
        RuntimeError,
    ):
        raise
    except SQLAlchemyError as exc:
        logger.exception(
            "Database error generating monthly roster for month=%s year=%s roster_id=%s",
            month,
            year,
            roster_id,
        )
        raise RuntimeError(
            "Failed to generate monthly roster preview from the database."
        ) from exc


def commit_generated_monthly_roster(
    db: Session,
    *,
    roster_id: int,
    shift_start: time | str | None = None,
    shift_end: time | str | None = None,
    changed_by: str | None = None,
    weekly_off_mode: str = "strict_rules",
    weekly_offs_per_week: int = 1,
    use_preferences: bool = False,
) -> dict[str, Any]:
    """
    Generate the complete monthly roster allocation for an empty Draft roster
    and atomically persist all generated Working assignments into roster_entries
    (with is_manual_change = FALSE), record CREATE snapshots in roster_entry_audit,
    and update rosters.generated_at.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    parsed_shift_start = _parse_optional_shift_time(shift_start, "shift_start")
    parsed_shift_end = _parse_optional_shift_time(shift_end, "shift_end")
    if (
        parsed_shift_start is not None
        and parsed_shift_end is not None
        and parsed_shift_end <= parsed_shift_start
    ):
        raise ValueError("shift_end must be greater than shift_start.")

    normalized_changed_by = _normalize_changed_by(changed_by)

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None

    try:
        try:
            savepoint = db.begin_nested()

            roster_row = (
                db.execute(
                    text(
                        """
                        SELECT roster_id, month, year, version, status, generated_at, created_by
                        FROM rosters
                        WHERE roster_id = :roster_id
                        FOR UPDATE
                        """
                    ),
                    {"roster_id": roster_id},
                )
                .mappings()
                .first()
            )
            if roster_row is None:
                raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")

            raw_status = roster_row.get("status")
            if _normalize_status(raw_status) != "draft":
                raise DraftRosterRequiredError(
                    f"Roster ID {roster_id} has status '{raw_status}'. "
                    "Auto-generation can only save entries into a Draft roster."
                )

            _ensure_roster_has_no_entries(db, roster_id)

            roster_month = int(roster_row["month"])
            roster_year = int(roster_row["year"])

            preview = generate_monthly_roster(
                db=db,
                month=roster_month,
                year=roster_year,
                roster_id=roster_id,
                weekly_off_mode=weekly_off_mode,
                weekly_offs_per_week=weekly_offs_per_week,
                use_preferences=use_preferences,
            )

            allocations_to_insert: list[dict[str, Any]] = []
            shortages: list[dict[str, Any]] = []
            for day in preview["daily_rosters"]:
                day_date = date.fromisoformat(day["date"])
                for proc in day["processes"]:
                    if int(proc["shortage"]) > 0:
                        shortages.append(
                            {
                                "date": day["date"],
                                "process_id": int(proc["process_id"]),
                                "process_name": proc.get("process_name"),
                                "required_staff": int(proc["required_staff"]),
                                "assigned_staff": int(proc["assigned_staff"]),
                                "shortage": int(proc["shortage"]),
                            }
                        )
                    for emp in proc["assigned_employees"]:
                        allocations_to_insert.append(
                            {
                                "roster_id": roster_id,
                                "employee_id": int(emp["employee_id"]),
                                "assignment_id": int(emp["assignment_id"]),
                                "roster_date": day_date,
                            }
                        )

            allocations_to_insert.sort(
                key=lambda item: (
                    item["roster_date"],
                    item["assignment_id"],
                    item["employee_id"],
                )
            )

            inserted_rows: list[dict[str, Any]] = []
            if allocations_to_insert:
                _acquire_working_entry_advisory_locks(
                    db,
                    [
                        (roster_id, item["employee_id"], item["roster_date"])
                        for item in allocations_to_insert
                    ],
                )
                _ensure_roster_has_no_entries(db, roster_id)

                shift_start_str = (
                    parsed_shift_start.isoformat()
                    if parsed_shift_start is not None
                    else None
                )
                shift_end_str = (
                    parsed_shift_end.isoformat()
                    if parsed_shift_end is not None
                    else None
                )

                entry_rows_payload = [
                    {
                        "roster_id": item["roster_id"],
                        "employee_id": item["employee_id"],
                        "assignment_id": item["assignment_id"],
                        "roster_date": item["roster_date"].isoformat(),
                        "schedule_status": "Working",
                        "shift_start": shift_start_str,
                        "shift_end": shift_end_str,
                        "is_manual_change": False,
                    }
                    for item in allocations_to_insert
                ]

                inserted_rows = [
                    dict(r)
                    for r in db.execute(
                        text(
                            """
                            INSERT INTO roster_entries (
                                roster_id,
                                employee_id,
                                assignment_id,
                                roster_date,
                                schedule_status,
                                shift_start,
                                shift_end,
                                is_manual_change
                            )
                            SELECT
                                x.roster_id,
                                x.employee_id,
                                x.assignment_id,
                                x.roster_date,
                                x.schedule_status,
                                x.shift_start,
                                x.shift_end,
                                x.is_manual_change
                            FROM jsonb_to_recordset(CAST(:rows_json AS jsonb)) AS x(
                                roster_id integer,
                                employee_id integer,
                                assignment_id integer,
                                roster_date date,
                                schedule_status varchar,
                                shift_start time,
                                shift_end time,
                                is_manual_change boolean
                            )
                            ORDER BY x.roster_date ASC, x.assignment_id ASC
                            RETURNING entry_id,
                                      roster_id,
                                      employee_id,
                                      assignment_id,
                                      roster_date,
                                      schedule_status,
                                      shift_start,
                                      shift_end,
                                      is_manual_change,
                                      created_at
                            """
                        ),
                        {"rows_json": json.dumps(entry_rows_payload)},
                    )
                    .mappings()
                    .all()
                ]

                audit_rows_payload = [
                    {
                        "roster_id": int(created["roster_id"]),
                        "entry_id": int(created["entry_id"]),
                        "change_action": "CREATE",
                        "new_values": _serialize_roster_entry_snapshot(created),
                        "changed_by": normalized_changed_by,
                    }
                    for created in inserted_rows
                ]

                db.execute(
                    text(
                        """
                        INSERT INTO roster_entry_audit (
                            roster_id,
                            entry_id,
                            change_action,
                            old_values,
                            new_values,
                            changed_by
                        )
                        SELECT
                            x.roster_id,
                            x.entry_id,
                            x.change_action,
                            NULL,
                            x.new_values,
                            x.changed_by
                        FROM jsonb_to_recordset(CAST(:audit_rows_json AS jsonb)) AS x(
                            roster_id integer,
                            entry_id integer,
                            change_action varchar,
                            new_values jsonb,
                            changed_by varchar
                        )
                        """
                    ),
                    {"audit_rows_json": json.dumps(audit_rows_payload)},
                )

            updated_roster_row = (
                db.execute(
                    text(
                        """
                        UPDATE rosters
                        SET generated_at = CURRENT_TIMESTAMP
                        WHERE roster_id = :roster_id
                        RETURNING roster_id, month, year, version, status, generated_at, created_by
                        """
                    ),
                    {"roster_id": roster_id},
                )
                .mappings()
                .one()
            )

            savepoint.commit()

        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            if _is_duplicate_roster_assignment_integrity_error(exc):
                raise DuplicateRosterEntryError(
                    f"Roster {roster_id} already has an entry conflicting with the generated schedule."
                ) from exc
            raise
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_transaction:
            db.commit()

        created_count = len(inserted_rows)
        serialized_meta = _serialize_roster_metadata_row(
            {**dict(updated_roster_row), "entry_count": created_count}
        )

        if created_count == 0:
            message = (
                f"Generated 0 roster entries for Roster #{roster_id} "
                f"(no assignable operational staffing found)."
            )
        elif int(preview["total_shortage"]) > 0:
            message = (
                f"Generated and saved {created_count} roster entries for Roster #{roster_id} "
                f"with {preview['total_shortage']} unfilled staffing slot(s)."
            )
        else:
            message = f"Generated and saved {created_count} roster entries for Roster #{roster_id}."

        return {
            **serialized_meta,
            "created_entries_count": created_count,
            "shift_start": (
                parsed_shift_start.isoformat()
                if parsed_shift_start is not None
                else None
            ),
            "shift_end": (
                parsed_shift_end.isoformat()
                if parsed_shift_end is not None
                else None
            ),
            "changed_by": normalized_changed_by,
            "total_days": int(preview["total_days"]),
            "total_operational_days": int(preview["total_operational_days"]),
            "total_processes": int(preview["total_processes"]),
            "total_process_days": int(preview["total_process_days"]),
            "total_required_staff": int(preview["total_required_staff"]),
            "total_assigned_staff": int(preview["total_assigned_staff"]),
            "total_shortage": int(preview["total_shortage"]),
            "is_fully_staffed": bool(preview["is_fully_staffed"]),
            "weekly_off_mode": preview.get("weekly_off_mode", "strict_rules"),
            "use_preferences": bool(preview.get("use_preferences", False)),
            "preference_fit_pct": preview.get("preference_fit_pct"),
            "weekly_off_equity": preview.get("weekly_off_equity"),
            "shortages": shortages,
            "message": message,
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        RosterAlreadyPopulatedError,
        DuplicateRosterEntryError,
        ValueError,
        RuntimeError,
    ):
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        logger.exception(
            "Database error committing generated monthly roster for roster_id=%s",
            roster_id,
        )
        raise RuntimeError(
            "Failed to generate and save monthly roster entries in the database."
        ) from exc
    except Exception:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise


# =============================================================================
# Module 5: Daily Roster Validation
# =============================================================================


_FIXED_EXCLUSION_CONFLICT_MAP: dict[str, str] = {
    "Requested assignment is not assigned to this process": "INVALID_ASSIGNMENT",
    "Employee is not assigned to this process": "INVALID_ASSIGNMENT",
    "Employee assignment is not active": "INACTIVE_ASSIGNMENT",
    "Requested assignment is inactive": "INACTIVE_ASSIGNMENT",
    "Requested assignment is not valid on this date": "ASSIGNMENT_OUTSIDE_DATE_RANGE",
    "Assignment is not valid on this date": "ASSIGNMENT_OUTSIDE_DATE_RANGE",
    "Employee is inactive": "INACTIVE_EMPLOYEE",
    "Employee has a weekly off": "WEEKLY_OFF_VIOLATION",
    "Employee has no availability record": "UNAVAILABLE_ON_DATE",
    "Employee is on approved leave": "APPROVED_LEAVE_VIOLATION",
    "Employee has an approved comp-off": "APPROVED_COMPOFF_VIOLATION",
    "Employee is already scheduled on this date": "DUPLICATE_WORKING_ASSIGNMENT",
}


def _map_exclusion_to_conflict_type(
    entry_row: dict[str, Any],
    entry_validation: dict[str, Any],
) -> tuple[str, str]:
    """
    Map a failed Module 1 validate_roster_entry_eligibility() result and entry context
    to a structured PostgreSQL-safe conflict_type (<= 50 chars) and human-readable
    conflict description.

    Uses exact-string lookup for Module 1's canonical exclusion reasons first and
    anchored checks for dynamic consistency messages to avoid substring collisions.
    """
    reason = str(
        entry_validation.get("exclusion_reason")
        or entry_validation.get("message")
        or "Roster entry failed validation."
    ).strip()
    lowered = reason.lower()
    schedule_status = _normalize_status(entry_validation.get("schedule_status"))
    proc_name = entry_row.get("process_name") or f"Process #{entry_validation.get('process_id')}"
    emp_name = entry_row.get("employee_name") or f"Employee #{entry_row.get('employee_id')}"
    roster_date_iso = str(entry_validation.get("roster_date") or "")

    if not entry_validation.get("is_working_entry", True):
        if schedule_status == "weekly off":
            return "INVALID_WEEKLY_OFF_ENTRY", f"{emp_name}: {reason}."
        if schedule_status == "leave":
            return "INVALID_LEAVE_ENTRY", f"{emp_name}: {reason}."
        if schedule_status == "comp-off":
            return "INVALID_COMPOFF_ENTRY", f"{emp_name}: {reason}."
        if schedule_status == "public holiday off":
            return "INVALID_PUBLIC_HOLIDAY_ENTRY", f"{emp_name}: {reason}."
        return "INVALID_NON_WORKING_ENTRY", f"{emp_name}: {reason}."

    if reason == "Process is not operational":
        if _normalize_status(entry_row.get("process_status")) != "active":
            return (
                "INACTIVE_PROCESS",
                f"{emp_name} is scheduled on inactive process '{proc_name}' on {roster_date_iso}.",
            )
        return (
            "PROCESS_NOT_OPERATIONAL",
            f"{emp_name} is scheduled on closed/non-operational process '{proc_name}' on {roster_date_iso}.",
        )

    exact_code = _FIXED_EXCLUSION_CONFLICT_MAP.get(reason)
    if exact_code is not None:
        custom_descriptions = {
            "INACTIVE_EMPLOYEE": f"{emp_name} is inactive on {roster_date_iso}.",
            "WEEKLY_OFF_VIOLATION": f"{emp_name} is scheduled to work on their Weekly Off ({roster_date_iso}).",
            "UNAVAILABLE_ON_DATE": f"{emp_name} has no Available availability record for {roster_date_iso}.",
            "APPROVED_LEAVE_VIOLATION": f"{emp_name} is on Approved leave on {roster_date_iso}.",
            "APPROVED_COMPOFF_VIOLATION": f"{emp_name} has an Approved comp-off on {roster_date_iso}.",
            "DUPLICATE_WORKING_ASSIGNMENT": f"{emp_name} has multiple Working assignments on {roster_date_iso}.",
        }
        return exact_code, custom_descriptions.get(exact_code, f"{emp_name}: {reason}.")

    if lowered.startswith("invalid roster entry"):
        if "belongs to employee" in lowered:
            return "ASSIGNMENT_EMPLOYEE_MISMATCH", reason
        if "is not valid on date" in lowered:
            return "ASSIGNMENT_OUTSIDE_DATE_RANGE", f"{emp_name}: {reason}."
        if "does not belong to a valid process and matching brand" in lowered:
            return "INVALID_PROCESS_OR_BRAND", reason
        if "unsupported schedule_status" in lowered:
            return "INVALID_SCHEDULE_STATUS", reason
        return "ROSTER_ENTRY_INCONSISTENT", reason

    return "ELIGIBILITY_VALIDATION_FAILED", f"{emp_name}: {reason}."


def _validate_single_roster_day_engine(
    db: Session,
    roster_id: int,
    parsed_date: date,
) -> dict[str, Any]:
    """
    Common daily validation engine (read-only, shared across daily and monthly
    validation workflows).

    Behavior:
    - Validates every roster_entries row for (roster_id, parsed_date) using Module 1
      (validate_roster_entry_eligibility). When an employee has multiple Working
      entries on parsed_date, Module 1 fails every conflicting row and none of them
      count toward process coverage.
    - Evaluates every operational process on parsed_date using Module 2
      (get_required_staff), counting only distinct valid Working employees.
    - Empty-roster behavior: if operational processes require staff on parsed_date and
      the Draft roster has zero entries (total_entries == 0), Warning conflicts
      (INSUFFICIENT_STAFFING) are emitted and validation_status is 'Passed with Warnings'
      (or 'Passed' if no operational processes require staff).
    - Conflict brand_id resolves to the process brand (matching assignment.brand_id via
      PostgreSQL's composite fk_assignment_process_brand FK), falling back to assignment
      brand if the process lookup is missing.
    """
    entry_rows = (
        db.execute(
            text(
                """
                SELECT re.entry_id,
                       re.roster_id,
                       re.employee_id,
                       re.assignment_id,
                       re.roster_date,
                       re.schedule_status,
                       e.employee_id        AS existing_employee_id,
                       e.full_name          AS employee_name,
                       e.status             AS employee_status,
                       ea.assignment_id     AS existing_assignment_id,
                       ea.employee_id       AS assignment_employee_id,
                       ea.brand_id          AS assignment_brand_id,
                       ea.process_id        AS assignment_process_id,
                       ea.status            AS assignment_status,
                       p.process_id         AS existing_process_id,
                       p.brand_id           AS process_brand_id,
                       p.process_name       AS process_name,
                       p.status             AS process_status,
                       b.brand_id           AS existing_brand_id
                FROM roster_entries re
                LEFT JOIN employees e ON e.employee_id = re.employee_id
                LEFT JOIN employee_assignments ea ON ea.assignment_id = re.assignment_id
                LEFT JOIN processes p ON p.process_id = ea.process_id
                LEFT JOIN brands b ON b.brand_id = COALESCE(p.brand_id, ea.brand_id)
                WHERE re.roster_id = :roster_id
                  AND re.roster_date = :roster_date
                ORDER BY re.entry_id ASC
                """
            ),
            {
                "roster_id": roster_id,
                "roster_date": parsed_date,
            },
        )
        .mappings()
        .all()
    )

    total_entries = len(entry_rows)
    valid_entries = 0
    conflicts: list[dict[str, Any]] = []
    valid_working_emp_ids_by_process: dict[int, set[int]] = {}

    for row in entry_rows:
        entry_dict = dict(row)
        entry_id = int(entry_dict["entry_id"])
        entry_validation = validate_roster_entry_eligibility(
            db,
            entry_id=entry_id,
            expected_roster_id=roster_id,
            expected_roster_date=parsed_date,
        )

        if entry_validation["is_valid"]:
            valid_entries += 1
            if entry_validation["is_working_entry"]:
                proc_id = entry_validation.get("process_id")
                emp_id = entry_validation.get("employee_id")
                if proc_id is not None and emp_id is not None:
                    valid_working_emp_ids_by_process.setdefault(
                        int(proc_id), set()
                    ).add(int(emp_id))
            continue

        conflict_type, description = _map_exclusion_to_conflict_type(
            entry_dict, entry_validation
        )
        safe_employee_id = (
            int(entry_dict["existing_employee_id"])
            if entry_dict["existing_employee_id"] is not None
            else None
        )
        safe_process_id = (
            int(entry_dict["existing_process_id"])
            if entry_dict["existing_process_id"] is not None
            else None
        )
        safe_brand_id = (
            int(entry_dict["existing_brand_id"])
            if entry_dict["existing_brand_id"] is not None
            else None
        )
        conflicts.append(
            {
                "employee_id": safe_employee_id,
                "brand_id": safe_brand_id,
                "process_id": safe_process_id,
                "conflict_date": parsed_date,
                "conflict_type": conflict_type[:50],
                "severity": "Error",
                "description": description,
                "resolution_status": "Open",
                "roster_entry_id": entry_id,
            }
        )

    process_rows = (
        db.execute(
            text(
                """
                SELECT process_id, brand_id, process_name, status
                FROM processes
                ORDER BY process_id ASC
                """
            )
        )
        .mappings()
        .all()
    )

    process_staffing: list[dict[str, Any]] = []
    for proc_row in process_rows:
        process_id = int(proc_row["process_id"])
        brand_id = int(proc_row["brand_id"])
        process_name = str(proc_row["process_name"])
        staff_info = get_required_staff(
            db=db,
            process_id=process_id,
            roster_date=parsed_date,
        )
        if not staff_info["process_operational"]:
            continue

        required_staff = int(staff_info["required_staff"])
        assigned_valid_staff = len(
            valid_working_emp_ids_by_process.get(process_id, set())
        )
        shortage = max(0, required_staff - assigned_valid_staff)
        is_sufficient = shortage == 0

        process_staffing.append(
            {
                "process_id": process_id,
                "process_name": process_name,
                "brand_id": brand_id,
                "required_staff": required_staff,
                "assigned_valid_staff": assigned_valid_staff,
                "shortage": shortage,
                "is_sufficient": is_sufficient,
            }
        )

        if shortage > 0:
            conflicts.append(
                {
                    "employee_id": None,
                    "brand_id": brand_id,
                    "process_id": process_id,
                    "conflict_date": parsed_date,
                    "conflict_type": "INSUFFICIENT_STAFFING",
                    "severity": "Warning",
                    "description": (
                        f"Process '{process_name}' requires {required_staff} staff on "
                        f"{parsed_date.isoformat()}, but only {assigned_valid_staff} valid "
                        f"Working employee(s) are scheduled (shortage: {shortage})."
                    ),
                    "resolution_status": "Open",
                    "roster_entry_id": None,
                }
            )

    error_count = sum(1 for item in conflicts if item["severity"] == "Error")
    warning_count = sum(1 for item in conflicts if item["severity"] == "Warning")
    total_conflicts = error_count + warning_count

    if error_count > 0:
        validation_status = "Failed"
        message = (
            f"Daily roster validation failed with {error_count} error(s) "
            f"and {warning_count} warning(s)."
        )
    elif warning_count > 0:
        validation_status = "Passed with Warnings"
        message = (
            f"Daily roster validation passed with {warning_count} warning(s)."
        )
    else:
        validation_status = "Passed"
        message = "Daily roster validation passed with 0 errors and 0 warnings."

    return {
        "roster_id": roster_id,
        "validation_date": parsed_date,
        "validation_status": validation_status,
        "total_entries": total_entries,
        "valid_entries": valid_entries,
        "invalid_entries": total_entries - valid_entries,
        "error_count": error_count,
        "warning_count": warning_count,
        "total_conflicts": total_conflicts,
        "process_staffing": process_staffing,
        "conflicts": conflicts,
        "message": message,
    }


def validate_daily_roster(
    db: Session,
    roster_id: int,
    roster_date: date | datetime | str,
    validated_by: str | None = None,
) -> dict[str, Any]:
    """
    Validate a single Draft roster date using the common daily validation engine
    and persist a new DAILY roster_validation_runs record together with all
    discovered roster_conflicts in a single database transaction.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    normalized_validated_by: str | None = None
    if validated_by is not None:
        if not isinstance(validated_by, str):
            raise ValueError("validated_by must be a string when provided.")
        stripped_actor = validated_by.strip()
        if len(stripped_actor) > 100:
            raise ValueError("validated_by must not exceed 100 characters.")
        normalized_validated_by = stripped_actor or None

    parsed_date = _parse_roster_date(roster_date)
    caller_had_transaction = db.in_transaction()
    nested_entered = False
    nested_rolled_back = False

    try:
        try:
            with db.begin_nested():
                nested_entered = True
                resolved_roster_id = _resolve_target_roster_id(
                    db, parsed_date, roster_id, "allocation"
                )
                assert resolved_roster_id is not None

                daily_result = _validate_single_roster_day_engine(
                    db=db,
                    roster_id=resolved_roster_id,
                    parsed_date=parsed_date,
                )

                run_row = (
                    db.execute(
                        text(
                            """
                            INSERT INTO roster_validation_runs (
                                roster_id,
                                validation_status,
                                total_conflicts,
                                validated_by,
                                validation_scope,
                                validation_date,
                                total_entries,
                                valid_entries,
                                error_count,
                                warning_count
                            )
                            VALUES (
                                :roster_id,
                                :validation_status,
                                :total_conflicts,
                                :validated_by,
                                'DAILY',
                                :validation_date,
                                :total_entries,
                                :valid_entries,
                                :error_count,
                                :warning_count
                            )
                            RETURNING validation_id, validated_at
                            """
                        ),
                        {
                            "roster_id": resolved_roster_id,
                            "validation_status": daily_result["validation_status"],
                            "total_conflicts": daily_result["total_conflicts"],
                            "validated_by": normalized_validated_by,
                            "validation_date": parsed_date,
                            "total_entries": daily_result["total_entries"],
                            "valid_entries": daily_result["valid_entries"],
                            "error_count": daily_result["error_count"],
                            "warning_count": daily_result["warning_count"],
                        },
                    )
                    .mappings()
                    .one()
                )
                validation_id = int(run_row["validation_id"])
                validated_at = run_row["validated_at"]

                persisted_conflicts: list[dict[str, Any]] = []
                conflict_insert_sql = text(
                    """
                    INSERT INTO roster_conflicts (
                        validation_id,
                        employee_id,
                        brand_id,
                        process_id,
                        conflict_date,
                        conflict_type,
                        severity,
                        description,
                        resolution_status,
                        roster_entry_id
                    )
                    VALUES (
                        :validation_id,
                        :employee_id,
                        :brand_id,
                        :process_id,
                        :conflict_date,
                        :conflict_type,
                        :severity,
                        :description,
                        :resolution_status,
                        :roster_entry_id
                    )
                    RETURNING conflict_id
                    """
                )
                for conflict in daily_result["conflicts"]:
                    conflict_id = int(
                        db.execute(
                            conflict_insert_sql,
                            {
                                "validation_id": validation_id,
                                "employee_id": conflict["employee_id"],
                                "brand_id": conflict["brand_id"],
                                "process_id": conflict["process_id"],
                                "conflict_date": conflict["conflict_date"],
                                "conflict_type": conflict["conflict_type"],
                                "severity": conflict["severity"],
                                "description": conflict["description"],
                                "resolution_status": conflict["resolution_status"],
                                "roster_entry_id": conflict["roster_entry_id"],
                            },
                        ).scalar_one()
                    )
                    persisted_conflicts.append(
                        {
                            "conflict_id": conflict_id,
                            "validation_id": validation_id,
                            "roster_entry_id": conflict["roster_entry_id"],
                            "employee_id": conflict["employee_id"],
                            "brand_id": conflict["brand_id"],
                            "process_id": conflict["process_id"],
                            "conflict_date": conflict["conflict_date"].isoformat(),
                            "conflict_type": conflict["conflict_type"],
                            "severity": conflict["severity"],
                            "description": conflict["description"],
                            "resolution_status": conflict["resolution_status"],
                        }
                    )
        except Exception:
            if nested_entered:
                nested_rolled_back = True
            raise

        if not caller_had_transaction:
            db.commit()

        return {
            "validation_id": validation_id,
            "roster_id": resolved_roster_id,
            "validation_scope": "DAILY",
            "validation_date": parsed_date.isoformat(),
            "validation_status": daily_result["validation_status"],
            "validated_by": normalized_validated_by,
            "validated_at": (
                validated_at.isoformat() if validated_at is not None else None
            ),
            "total_entries": daily_result["total_entries"],
            "valid_entries": daily_result["valid_entries"],
            "invalid_entries": daily_result["invalid_entries"],
            "error_count": daily_result["error_count"],
            "warning_count": daily_result["warning_count"],
            "total_conflicts": daily_result["total_conflicts"],
            "process_staffing": daily_result["process_staffing"],
            "conflicts": persisted_conflicts,
            "message": daily_result["message"],
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        ValueError,
    ):
        if not caller_had_transaction:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        logger.exception(
            "Database error validating daily roster roster_id=%s roster_date=%s",
            roster_id,
            parsed_date.isoformat(),
        )
        raise RuntimeError(
            "Failed to validate daily roster in the database."
        ) from exc
    except Exception:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise


def validate_monthly_roster(
    db: Session,
    roster_id: int,
    validated_by: str | None = None,
) -> dict[str, Any]:
    """
    Validate all calendar days of a Draft roster's month using the common
    _validate_single_roster_day_engine() and persist a single MONTHLY
    roster_validation_runs record (validation_date=NULL) together with all
    daily conflicts in one nested SAVEPOINT-protected transaction.

    Transaction ownership policy:
    - If the caller already had an active transaction (db.in_transaction() was True),
      that outer transaction ownership is preserved: validation writes are protected
      by an inner SAVEPOINT and are not committed prematurely.
    - If no transaction was open beforehand, this function commits on success and
      rolls back on failure.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    normalized_validated_by: str | None = None
    if validated_by is not None:
        if not isinstance(validated_by, str):
            raise ValueError("validated_by must be a string when provided.")
        stripped_actor = validated_by.strip()
        if len(stripped_actor) > 100:
            raise ValueError("validated_by must not exceed 100 characters.")
        normalized_validated_by = stripped_actor or None

    caller_had_transaction = db.in_transaction()
    nested_entered = False
    nested_rolled_back = False

    try:
        try:
            # Wrap both read validation checks and persistence writes in a SAVEPOINT.
            # Note: db.begin_nested() flushes pending caller ORM state into the outer
            # transaction before starting the SAVEPOINT so caller state stays preserved
            # if this SAVEPOINT later rolls back.
            with db.begin_nested():
                nested_entered = True
                roster_row = (
                    db.execute(
                        text(
                            """
                            SELECT roster_id, month, year, status
                            FROM rosters
                            WHERE roster_id = :roster_id
                            """
                        ),
                        {"roster_id": roster_id},
                    )
                    .mappings()
                    .first()
                )
                if roster_row is None:
                    raise RosterNotFoundError(
                        f"Roster with ID {roster_id} was not found."
                    )

                raw_status = roster_row.get("status")
                roster_status = _normalize_status(raw_status)
                if roster_status == "archived":
                    raise ValueError(
                        f"Roster ID {roster_id} is Archived and cannot be validated."
                    )
                if roster_status != "draft":
                    raise DraftRosterRequiredError(
                        f"Roster ID {roster_id} has status '{raw_status}'. "
                        "Only Draft rosters can be validated."
                    )

                month = int(roster_row["month"])
                year = int(roster_row["year"])
                if month < 1 or month > 12 or year < 2000 or year > 2100:
                    raise ValueError(
                        f"Roster ID {roster_id} has unsupported month/year ({year:04d}-{month:02d})."
                    )

                _, total_days = calendar.monthrange(year, month)

                daily_summary: list[dict[str, Any]] = []
                aggregated_conflicts: list[dict[str, Any]] = []
                total_entries = 0
                valid_entries = 0
                invalid_entries = 0
                error_count = 0
                warning_count = 0
                total_conflicts = 0

                for day in range(1, total_days + 1):
                    current_date = date(year, month, day)
                    day_res = _validate_single_roster_day_engine(
                        db=db,
                        roster_id=roster_id,
                        parsed_date=current_date,
                    )

                    total_entries += int(day_res["total_entries"])
                    valid_entries += int(day_res["valid_entries"])
                    invalid_entries += int(day_res["invalid_entries"])
                    error_count += int(day_res["error_count"])
                    warning_count += int(day_res["warning_count"])
                    total_conflicts += int(day_res["total_conflicts"])

                    daily_summary.append(
                        {
                            "validation_date": current_date.isoformat(),
                            "validation_status": day_res["validation_status"],
                            "total_entries": int(day_res["total_entries"]),
                            "valid_entries": int(day_res["valid_entries"]),
                            "invalid_entries": int(day_res["invalid_entries"]),
                            "error_count": int(day_res["error_count"]),
                            "warning_count": int(day_res["warning_count"]),
                            "total_conflicts": int(day_res["total_conflicts"]),
                            "process_staffing": list(day_res["process_staffing"]),
                        }
                    )
                    aggregated_conflicts.extend(day_res["conflicts"])

                if error_count > 0:
                    validation_status = "Failed"
                    message = (
                        f"Monthly roster validation failed with {error_count} error(s) "
                        f"and {warning_count} warning(s)."
                    )
                elif warning_count > 0:
                    validation_status = "Passed with Warnings"
                    message = (
                        f"Monthly roster validation passed with {warning_count} warning(s)."
                    )
                else:
                    validation_status = "Passed"
                    message = "Monthly roster validation passed with 0 errors and 0 warnings."

                run_row = (
                    db.execute(
                        text(
                            """
                            INSERT INTO roster_validation_runs (
                                roster_id,
                                validation_status,
                                total_conflicts,
                                validated_by,
                                validation_scope,
                                validation_date,
                                total_entries,
                                valid_entries,
                                error_count,
                                warning_count
                            )
                            VALUES (
                                :roster_id,
                                :validation_status,
                                :total_conflicts,
                                :validated_by,
                                'MONTHLY',
                                NULL,
                                :total_entries,
                                :valid_entries,
                                :error_count,
                                :warning_count
                            )
                            RETURNING validation_id, validated_at
                            """
                        ),
                        {
                            "roster_id": roster_id,
                            "validation_status": validation_status,
                            "total_conflicts": total_conflicts,
                            "validated_by": normalized_validated_by,
                            "total_entries": total_entries,
                            "valid_entries": valid_entries,
                            "error_count": error_count,
                            "warning_count": warning_count,
                        },
                    )
                    .mappings()
                    .one()
                )
                validation_id = int(run_row["validation_id"])
                validated_at = run_row["validated_at"]

                persisted_conflicts: list[dict[str, Any]] = []
                conflict_insert_sql = text(
                    """
                    INSERT INTO roster_conflicts (
                        validation_id,
                        employee_id,
                        brand_id,
                        process_id,
                        conflict_date,
                        conflict_type,
                        severity,
                        description,
                        resolution_status,
                        roster_entry_id
                    )
                    VALUES (
                        :validation_id,
                        :employee_id,
                        :brand_id,
                        :process_id,
                        :conflict_date,
                        :conflict_type,
                        :severity,
                        :description,
                        :resolution_status,
                        :roster_entry_id
                    )
                    RETURNING conflict_id
                    """
                )
                for conflict in aggregated_conflicts:
                    conflict_id = int(
                        db.execute(
                            conflict_insert_sql,
                            {
                                "validation_id": validation_id,
                                "employee_id": conflict["employee_id"],
                                "brand_id": conflict["brand_id"],
                                "process_id": conflict["process_id"],
                                "conflict_date": conflict["conflict_date"],
                                "conflict_type": conflict["conflict_type"],
                                "severity": conflict["severity"],
                                "description": conflict["description"],
                                "resolution_status": conflict["resolution_status"],
                                "roster_entry_id": conflict["roster_entry_id"],
                            },
                        ).scalar_one()
                    )
                    persisted_conflicts.append(
                        {
                            "conflict_id": conflict_id,
                            "validation_id": validation_id,
                            "roster_entry_id": conflict["roster_entry_id"],
                            "employee_id": conflict["employee_id"],
                            "brand_id": conflict["brand_id"],
                            "process_id": conflict["process_id"],
                            "conflict_date": conflict["conflict_date"].isoformat(),
                            "conflict_type": conflict["conflict_type"],
                            "severity": conflict["severity"],
                            "description": conflict["description"],
                            "resolution_status": conflict["resolution_status"],
                        }
                    )
        except Exception:
            if nested_entered:
                nested_rolled_back = True
            raise

        if not caller_had_transaction:
            db.commit()

        return {
            "validation_id": validation_id,
            "roster_id": roster_id,
            "validation_scope": "MONTHLY",
            "validation_date": None,
            "month": month,
            "year": year,
            "validation_status": validation_status,
            "validated_by": normalized_validated_by,
            "validated_at": (
                validated_at.isoformat() if validated_at is not None else None
            ),
            "total_days": total_days,
            "total_entries": total_entries,
            "valid_entries": valid_entries,
            "invalid_entries": invalid_entries,
            "error_count": error_count,
            "warning_count": warning_count,
            "total_conflicts": total_conflicts,
            "daily_summary": daily_summary,
            "conflicts": persisted_conflicts,
            "message": message,
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        ValueError,
    ):
        if not caller_had_transaction:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        logger.exception(
            "Database error validating monthly roster roster_id=%s",
            roster_id,
        )
        raise RuntimeError(
            "Failed to validate monthly roster in the database."
        ) from exc
    except Exception:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise


# =============================================================================
# Module 6: Manual Roster Management
# =============================================================================


def _parse_optional_shift_time(
    value: time | str | None,
    field_name: str,
) -> time | None:
    """Validate and normalize an optional shift_start/shift_end value into naive datetime.time."""
    if value is None:
        return None
    if isinstance(value, datetime):
        raise ValueError(f"{field_name} must be a time or HH:MM[:SS] string, not datetime.")
    if isinstance(value, time):
        if value.tzinfo is not None:
            raise ValueError(f"{field_name} must not include timezone information.")
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            parsed = time.fromisoformat(stripped)
        except ValueError as exc:
            raise ValueError(
                f"Invalid {field_name} '{value}'. Expected HH:MM or HH:MM:SS format."
            ) from exc
        if parsed.tzinfo is not None:
            raise ValueError(f"{field_name} must not include timezone information.")
        return parsed
    raise ValueError(f"{field_name} must be a time object or ISO HH:MM[:SS] string.")


def _validate_preinsert_non_working_status(
    db: Session,
    *,
    employee_id: int,
    brand_id: int,
    parsed_date: date,
    normalized_status: str,
) -> None:
    """
    Validate backing conditions for a Non-Working roster entry before insertion,
    reusing Module 1/5 lookup helpers without modifying existing modules.
    """
    pg_weekday = _to_postgres_weekday(parsed_date)

    if normalized_status == "weekly off":
        availability_by_emp = _get_availability_by_employee(
            db, day_of_week=pg_weekday, roster_date=parsed_date
        )
        availability_type = availability_by_emp.get(employee_id)
        normalized_availability = _normalize_status(availability_type)
        if not normalized_availability:
            raise ValueError(
                "Employee has no effective Weekly Off availability record for this date."
            )
        if normalized_availability != "weekly off":
            raise ValueError(
                f"Employee availability on this date is '{availability_type}', not Weekly Off."
            )
        return

    if normalized_status == "leave":
        approved_leave_emp_ids = _get_approved_leave_employee_ids(db, parsed_date)
        if employee_id not in approved_leave_emp_ids:
            raise ValueError(
                "Employee does not have an Approved leave covering this date."
            )
        return

    if normalized_status == "comp-off":
        approved_comp_off_emp_ids = _get_approved_comp_off_employee_ids(db, parsed_date)
        if employee_id not in approved_comp_off_emp_ids:
            raise ValueError(
                "Employee does not have an Approved comp-off scheduled on this date."
            )
        return

    if normalized_status == "public holiday off":
        holiday_info = _get_public_holiday_info(
            db, brand_id=brand_id, roster_date=parsed_date
        )
        if not holiday_info["is_public_holiday"]:
            raise ValueError(
                "Date is not a public holiday for this assignment's brand."
            )
        return

    raise ValueError(f"Unsupported non-working schedule_status '{normalized_status}'.")


_ALLOWED_ROSTER_ENTRY_UPDATE_FIELDS = frozenset(
    {
        "employee_id",
        "assignment_id",
        "roster_date",
        "schedule_status",
        "shift_start",
        "shift_end",
        "changed_by",
    }
)
_ACTUAL_ROSTER_ENTRY_UPDATABLE_FIELDS = frozenset(
    {
        "employee_id",
        "assignment_id",
        "roster_date",
        "schedule_status",
        "shift_start",
        "shift_end",
    }
)
_NON_NULLABLE_ROSTER_ENTRY_UPDATE_FIELDS = frozenset(
    {
        "employee_id",
        "assignment_id",
        "roster_date",
        "schedule_status",
    }
)


def _normalize_changed_by(changed_by: str | None) -> str | None:
    """Validate optional changed_by actor string up to 100 characters."""
    if changed_by is None:
        return None
    if not isinstance(changed_by, str):
        raise ValueError("changed_by must be a string when provided.")
    stripped_actor = changed_by.strip()
    if len(stripped_actor) > 100:
        raise ValueError("changed_by must not exceed 100 characters.")
    return stripped_actor or None


def _get_roster_entry(
    db: Session,
    entry_id: int,
    for_update: bool = False,
) -> dict[str, Any]:
    """Fetch a single roster_entries record together with parent roster metadata."""
    sql = """
        SELECT re.entry_id,
               re.roster_id,
               re.employee_id,
               re.assignment_id,
               re.roster_date,
               re.schedule_status,
               re.shift_start,
               re.shift_end,
               re.is_manual_change,
               re.created_at,
               r.month  AS roster_month,
               r.year   AS roster_year,
               r.status AS roster_status
        FROM roster_entries re
        INNER JOIN rosters r ON r.roster_id = re.roster_id
        WHERE re.entry_id = :entry_id
    """
    if for_update:
        sql += " FOR UPDATE OF re"

    row = (
        db.execute(
            text(sql),
            {"entry_id": entry_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise RosterEntryNotFoundError(
            f"Roster entry with ID {entry_id} was not found."
        )
    return dict(row)


def _serialize_roster_entry_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    """Build a JSON-compatible snapshot dictionary for roster_entries / audit logs."""
    return {
        "entry_id": int(row["entry_id"]),
        "roster_id": int(row["roster_id"]),
        "employee_id": int(row["employee_id"]),
        "assignment_id": int(row["assignment_id"]),
        "roster_date": row["roster_date"].isoformat(),
        "schedule_status": row["schedule_status"],
        "shift_start": (
            row["shift_start"].isoformat()
            if row["shift_start"] is not None
            else None
        ),
        "shift_end": (
            row["shift_end"].isoformat()
            if row["shift_end"] is not None
            else None
        ),
        "is_manual_change": bool(row["is_manual_change"]),
        "created_at": (
            row["created_at"].isoformat()
            if row["created_at"] is not None
            else None
        ),
    }


def _validate_employee_and_assignment_target(
    db: Session,
    *,
    employee_id: int,
    assignment_id: int,
    parsed_date: date,
) -> dict[str, Any]:
    """Verify employee is Active, assignment belongs to employee and is valid on date, and process exists."""
    emp_row = (
        db.execute(
            text(
                """
                SELECT employee_id, employee_code, full_name, status
                FROM employees
                WHERE employee_id = :employee_id
                """
            ),
            {"employee_id": employee_id},
        )
        .mappings()
        .first()
    )
    if emp_row is None:
        raise LookupError(f"Employee with ID {employee_id} was not found.")
    if _normalize_status(emp_row.get("status")) != "active":
        raise ValueError(
            f"Employee {employee_id} ({emp_row['full_name']}) is not Active."
        )

    assign_row = (
        db.execute(
            text(
                """
                SELECT assignment_id, employee_id, brand_id, process_id,
                       start_date, end_date, status
                FROM employee_assignments
                WHERE assignment_id = :assignment_id
                """
            ),
            {"assignment_id": assignment_id},
        )
        .mappings()
        .first()
    )
    if assign_row is None:
        raise LookupError(f"Assignment with ID {assignment_id} was not found.")
    if int(assign_row["employee_id"]) != employee_id:
        raise ValueError(
            f"Assignment {assignment_id} belongs to employee "
            f"{assign_row['employee_id']}, not employee {employee_id}."
        )

    process_id = int(assign_row["process_id"])
    brand_id = int(assign_row["brand_id"])
    process = _get_process(db, process_id)

    assignments_by_emp = _get_assignments_by_employee(
        db, process_id=process_id, brand_id=brand_id
    )
    valid_assignment, assignment_error = _select_valid_assignment(
        assignments_by_emp.get(employee_id, []),
        parsed_date,
        preferred_assignment_ids={assignment_id},
    )
    if valid_assignment is None:
        raise ValueError(assignment_error or "Invalid employee assignment.")

    return process


def _ensure_unique_roster_assignment_date(
    db: Session,
    *,
    roster_id: int,
    assignment_id: int,
    parsed_date: date,
    exclude_entry_id: int | None = None,
) -> None:
    """Enforce unique (roster_id, assignment_id, roster_date) across all schedule statuses."""
    sql = """
        SELECT entry_id
        FROM roster_entries
        WHERE roster_id = :roster_id
          AND assignment_id = :assignment_id
          AND roster_date = :roster_date
    """
    params: dict[str, Any] = {
        "roster_id": roster_id,
        "assignment_id": assignment_id,
        "roster_date": parsed_date,
    }
    if exclude_entry_id is not None:
        sql += " AND entry_id <> :exclude_entry_id"
        params["exclude_entry_id"] = exclude_entry_id
    sql += " LIMIT 1"

    duplicate_entry_id = db.execute(text(sql), params).scalars().first()
    if duplicate_entry_id is not None:
        raise ValueError(
            f"Roster {roster_id} already has an entry (entry_id={duplicate_entry_id}) "
            f"for assignment {assignment_id} on {parsed_date.isoformat()}."
        )


def _validate_target_entry_rules(
    db: Session,
    *,
    roster_id: int,
    employee_id: int,
    assignment_id: int,
    process: dict[str, Any],
    parsed_date: date,
    normalized_schedule_status: str,
    exclude_entry_id: int | None = None,
) -> None:
    """Validate operational/eligibility rules for Working or backing conditions for Non-Working."""
    if normalized_schedule_status == "working":
        process_id = int(process["process_id"])
        staff_info = get_required_staff(
            db=db,
            process_id=process_id,
            roster_date=parsed_date,
        )
        if not staff_info["process_operational"]:
            raise ValueError(staff_info["message"])

        eligibility = get_eligible_employees(
            db=db,
            process_id=process_id,
            roster_date=parsed_date,
            roster_id=roster_id,
            check_mode="allocation",
            exclude_entry_id=exclude_entry_id,
            preferred_assignment_id=assignment_id,
        )
        is_eligible = any(
            int(item["employee_id"]) == employee_id
            and int(item["assignment_id"]) == assignment_id
            for item in eligibility["eligible_employees"]
        )
        if not is_eligible:
            excl_reason = next(
                (
                    item["exclusion_reason"]
                    for item in eligibility["excluded_employees"]
                    if int(item["employee_id"]) == employee_id
                ),
                "Employee is not eligible for this Working assignment on this date.",
            )
            raise ValueError(excl_reason)
    else:
        _validate_preinsert_non_working_status(
            db,
            employee_id=employee_id,
            brand_id=int(process["brand_id"]),
            parsed_date=parsed_date,
            normalized_status=normalized_schedule_status,
        )


def _insert_roster_entry_audit(
    db: Session,
    *,
    roster_id: int,
    entry_id: int,
    change_action: str,
    old_values: dict[str, Any] | None,
    new_values: dict[str, Any] | None,
    changed_by: str | None,
) -> tuple[int, Any]:
    """Insert an audit row into roster_entry_audit and return (audit_id, changed_at)."""
    audit_row = (
        db.execute(
            text(
                """
                INSERT INTO roster_entry_audit (
                    roster_id,
                    entry_id,
                    change_action,
                    old_values,
                    new_values,
                    changed_by
                )
                VALUES (
                    :roster_id,
                    :entry_id,
                    :change_action,
                    CAST(:old_values AS jsonb),
                    CAST(:new_values AS jsonb),
                    :changed_by
                )
                RETURNING audit_id, changed_at
                """
            ),
            {
                "roster_id": roster_id,
                "entry_id": entry_id,
                "change_action": change_action,
                "old_values": json.dumps(old_values) if old_values is not None else None,
                "new_values": json.dumps(new_values) if new_values is not None else None,
                "changed_by": changed_by,
            },
        )
        .mappings()
        .one()
    )
    return int(audit_row["audit_id"]), audit_row["changed_at"]


def _build_working_entry_lock_key(
    roster_id: int,
    employee_id: int,
    roster_date: date,
) -> tuple[int, int]:
    """
    Derive a deterministic, cross-process stable two-part signed 32-bit key
    for PostgreSQL pg_advisory_xact_lock(integer, integer) from SHA-256.
    """
    canonical = (
        f"smart_roster:m6:working_entry:v1:{roster_id}:{employee_id}:{roster_date.isoformat()}"
    ).encode("utf-8")
    digest = hashlib.sha256(canonical).digest()
    return struct.unpack(">ii", digest[:8])


def _acquire_working_entry_advisory_locks(
    db: Session,
    targets: list[tuple[int, int, date]],
) -> list[tuple[int, int]]:
    """
    Acquire PostgreSQL transaction-level advisory locks for one or more
    (roster_id, employee_id, roster_date) Working keys in sorted deterministic order.
    """
    lock_keys = sorted(
        {
            _build_working_entry_lock_key(roster_id, employee_id, target_date)
            for roster_id, employee_id, target_date in targets
        }
    )
    for lock_key_1, lock_key_2 in lock_keys:
        db.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "CAST(:lock_key_1 AS integer), "
                "CAST(:lock_key_2 AS integer))"
            ),
            {"lock_key_1": lock_key_1, "lock_key_2": lock_key_2},
        )
    return lock_keys


def _is_duplicate_roster_assignment_integrity_error(exc: IntegrityError) -> bool:
    """Return True only for PostgreSQL unique_roster_assignment_date (23505) violations."""
    orig = getattr(exc, "orig", None)
    pgcode = getattr(orig, "pgcode", None)
    diag = getattr(orig, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    return pgcode == "23505" and constraint_name == "unique_roster_assignment_date"


def create_roster_entry(
    db: Session,
    roster_id: int,
    employee_id: int,
    assignment_id: int,
    roster_date: date | datetime | str,
    schedule_status: str,
    shift_start: time | str | None = None,
    shift_end: time | str | None = None,
    changed_by: str | None = None,
) -> dict[str, Any]:
    """
    Manually create a single roster entry on a Draft roster and record a CREATE
    audit snapshot in roster_entry_audit within one atomic transaction/savepoint.

    Does not invoke automatic validation or allocation modules.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")
    if not isinstance(employee_id, int) or isinstance(employee_id, bool) or employee_id <= 0:
        raise ValueError("employee_id must be a positive integer.")
    if not isinstance(assignment_id, int) or isinstance(assignment_id, bool) or assignment_id <= 0:
        raise ValueError("assignment_id must be a positive integer.")

    parsed_date = _parse_roster_date(roster_date)

    if not isinstance(schedule_status, str):
        raise ValueError("schedule_status must be a non-empty string.")
    normalized_schedule_status = _normalize_status(schedule_status)
    canonical_schedule_status = VALID_SCHEDULE_STATUS_MAP.get(normalized_schedule_status)
    if canonical_schedule_status is None:
        allowed_statuses = ", ".join(VALID_SCHEDULE_STATUS_MAP.values())
        raise ValueError(
            f"Invalid schedule_status '{schedule_status}'. Allowed values: {allowed_statuses}."
        )

    parsed_shift_start = _parse_optional_shift_time(shift_start, "shift_start")
    parsed_shift_end = _parse_optional_shift_time(shift_end, "shift_end")
    if (
        parsed_shift_start is not None
        and parsed_shift_end is not None
        and parsed_shift_end <= parsed_shift_start
    ):
        raise ValueError("shift_end must be greater than shift_start.")

    normalized_changed_by = _normalize_changed_by(changed_by)

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    resolved_roster_id: int | None = None

    try:
        try:
            savepoint = db.begin_nested()

            # 1. Confirm roster exists, is Draft, and matches roster_date month/year
            resolved_roster_id = _resolve_target_roster_id(
                db, parsed_date, roster_id, "allocation"
            )
            assert resolved_roster_id is not None

            # 2-3. Confirm active employee and matching active assignment valid on date
            process = _validate_employee_and_assignment_target(
                db,
                employee_id=employee_id,
                assignment_id=assignment_id,
                parsed_date=parsed_date,
            )

            # Serialize concurrent Working assignments on the same (roster, employee, date)
            if normalized_schedule_status == "working":
                _acquire_working_entry_advisory_locks(
                    db,
                    [(resolved_roster_id, employee_id, parsed_date)],
                )

            # 4. Reject duplicate (roster_id, assignment_id, roster_date) across all statuses
            _ensure_unique_roster_assignment_date(
                db,
                roster_id=resolved_roster_id,
                assignment_id=assignment_id,
                parsed_date=parsed_date,
            )

            # 5. Status-specific checks
            _validate_target_entry_rules(
                db,
                roster_id=resolved_roster_id,
                employee_id=employee_id,
                assignment_id=assignment_id,
                process=process,
                parsed_date=parsed_date,
                normalized_schedule_status=normalized_schedule_status,
            )

            # 6. Insert roster entry with is_manual_change = TRUE
            created_row = (
                db.execute(
                    text(
                        """
                        INSERT INTO roster_entries (
                            roster_id,
                            employee_id,
                            assignment_id,
                            roster_date,
                            schedule_status,
                            shift_start,
                            shift_end,
                            is_manual_change
                        )
                        VALUES (
                            :roster_id,
                            :employee_id,
                            :assignment_id,
                            :roster_date,
                            :schedule_status,
                            :shift_start,
                            :shift_end,
                            TRUE
                        )
                        RETURNING entry_id,
                                  roster_id,
                                  employee_id,
                                  assignment_id,
                                  roster_date,
                                  schedule_status,
                                  shift_start,
                                  shift_end,
                                  is_manual_change,
                                  created_at
                        """
                    ),
                    {
                        "roster_id": resolved_roster_id,
                        "employee_id": employee_id,
                        "assignment_id": assignment_id,
                        "roster_date": parsed_date,
                        "schedule_status": canonical_schedule_status,
                        "shift_start": parsed_shift_start,
                        "shift_end": parsed_shift_end,
                    },
                )
                .mappings()
                .one()
            )
            entry_id = int(created_row["entry_id"])
            new_values = _serialize_roster_entry_snapshot(dict(created_row))

            # 7. Insert CREATE audit record in the same savepoint/transaction
            audit_id, changed_at = _insert_roster_entry_audit(
                db,
                roster_id=resolved_roster_id,
                entry_id=entry_id,
                change_action="CREATE",
                old_values=None,
                new_values=new_values,
                changed_by=normalized_changed_by,
            )

            savepoint.commit()

        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            if _is_duplicate_roster_assignment_integrity_error(exc):
                target_roster_id = (
                    resolved_roster_id if resolved_roster_id is not None else roster_id
                )
                raise DuplicateRosterEntryError(
                    f"Roster {target_roster_id} already has an entry for "
                    f"assignment {assignment_id} on {parsed_date.isoformat()}."
                ) from exc
            raise
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_transaction:
            db.commit()

        return {
            **new_values,
            "audit_id": audit_id,
            "change_action": "CREATE",
            "changed_by": normalized_changed_by,
            "changed_at": changed_at.isoformat() if changed_at is not None else None,
            "message": "Roster entry created successfully.",
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        DuplicateRosterEntryError,
        LookupError,
        ValueError,
    ):
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        logger.exception(
            "Database error creating roster entry roster_id=%s employee_id=%s assignment_id=%s roster_date=%s",
            roster_id,
            employee_id,
            assignment_id,
            parsed_date.isoformat(),
        )
        raise RuntimeError(
            "Failed to create roster entry in the database."
        ) from exc
    except Exception:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise


def update_roster_entry(
    db: Session,
    entry_id: int,
    **updates: Any,
) -> dict[str, Any]:
    """
    Partially update an existing Draft roster entry and record an UPDATE
    audit snapshot in roster_entry_audit within one atomic transaction/savepoint.

    Does not invoke automatic validation or allocation modules.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(entry_id, int) or isinstance(entry_id, bool) or entry_id <= 0:
        raise ValueError("entry_id must be a positive integer.")

    unknown_fields = sorted(set(updates.keys()) - _ALLOWED_ROSTER_ENTRY_UPDATE_FIELDS)
    if unknown_fields:
        raise ValueError(
            f"Unsupported update field(s): {', '.join(unknown_fields)}."
        )

    if not (set(updates.keys()) & _ACTUAL_ROSTER_ENTRY_UPDATABLE_FIELDS):
        raise ValueError(
            "At least one roster entry field must be provided to update."
        )

    for non_null_field in sorted(_NON_NULLABLE_ROSTER_ENTRY_UPDATE_FIELDS):
        if non_null_field in updates and updates[non_null_field] is None:
            raise ValueError(f"{non_null_field} cannot be null.")

    parsed_employee_id: int | None = None
    if "employee_id" in updates:
        raw_employee_id = updates["employee_id"]
        if (
            not isinstance(raw_employee_id, int)
            or isinstance(raw_employee_id, bool)
            or raw_employee_id <= 0
        ):
            raise ValueError("employee_id must be a positive integer.")
        parsed_employee_id = raw_employee_id

    parsed_assignment_id: int | None = None
    if "assignment_id" in updates:
        raw_assignment_id = updates["assignment_id"]
        if (
            not isinstance(raw_assignment_id, int)
            or isinstance(raw_assignment_id, bool)
            or raw_assignment_id <= 0
        ):
            raise ValueError("assignment_id must be a positive integer.")
        parsed_assignment_id = raw_assignment_id

    parsed_update_date: date | None = None
    if "roster_date" in updates:
        parsed_update_date = _parse_roster_date(updates["roster_date"])

    normalized_update_status: str | None = None
    canonical_update_status: str | None = None
    if "schedule_status" in updates:
        raw_status = updates["schedule_status"]
        if not isinstance(raw_status, str):
            raise ValueError("schedule_status must be a non-empty string.")
        normalized_update_status = _normalize_status(raw_status)
        canonical_update_status = VALID_SCHEDULE_STATUS_MAP.get(
            normalized_update_status
        )
        if canonical_update_status is None:
            allowed_statuses = ", ".join(VALID_SCHEDULE_STATUS_MAP.values())
            raise ValueError(
                f"Invalid schedule_status '{raw_status}'. Allowed values: {allowed_statuses}."
            )

    parsed_update_shift_start = (
        _parse_optional_shift_time(updates["shift_start"], "shift_start")
        if "shift_start" in updates
        else None
    )
    parsed_update_shift_end = (
        _parse_optional_shift_time(updates["shift_end"], "shift_end")
        if "shift_end" in updates
        else None
    )
    normalized_changed_by = _normalize_changed_by(updates.get("changed_by"))

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    existing_roster_id: int | None = None
    final_assignment_id: int | None = None
    final_date: date | None = None

    try:
        try:
            savepoint = db.begin_nested()

            # Step B: Fetch and lock existing entry + roster metadata
            existing_entry = _get_roster_entry(db, entry_id, for_update=True)
            existing_roster_id = int(existing_entry["roster_id"])

            # Step C: Only Draft rosters may be edited
            raw_roster_status = existing_entry.get("roster_status")
            normalized_roster_status = _normalize_status(raw_roster_status)
            if normalized_roster_status == "archived":
                raise ValueError(
                    f"Roster ID {existing_roster_id} is Archived and cannot be edited in allocation mode."
                )
            if normalized_roster_status != "draft":
                raise DraftRosterRequiredError(
                    f"Roster ID {existing_roster_id} has status '{raw_roster_status}'. "
                    "Allocation is only allowed on Draft rosters; create a Draft roster first."
                )

            # Step D: Merge updated values while retaining omitted fields
            final_employee_id = (
                parsed_employee_id
                if parsed_employee_id is not None
                else int(existing_entry["employee_id"])
            )
            final_assignment_id = (
                parsed_assignment_id
                if parsed_assignment_id is not None
                else int(existing_entry["assignment_id"])
            )
            final_date = (
                parsed_update_date
                if parsed_update_date is not None
                else existing_entry["roster_date"]
            )

            if canonical_update_status is not None and normalized_update_status is not None:
                final_canonical_status = canonical_update_status
                final_normalized_status = normalized_update_status
            else:
                raw_existing_status = existing_entry.get("schedule_status")
                final_normalized_status = _normalize_status(raw_existing_status)
                mapped_status = VALID_SCHEDULE_STATUS_MAP.get(final_normalized_status)
                if mapped_status is None:
                    allowed_statuses = ", ".join(VALID_SCHEDULE_STATUS_MAP.values())
                    raise ValueError(
                        f"Invalid schedule_status '{raw_existing_status}'. Allowed values: {allowed_statuses}."
                    )
                final_canonical_status = mapped_status

            final_shift_start = (
                parsed_update_shift_start
                if "shift_start" in updates
                else existing_entry["shift_start"]
            )
            final_shift_end = (
                parsed_update_shift_end
                if "shift_end" in updates
                else existing_entry["shift_end"]
            )
            if (
                final_shift_start is not None
                and final_shift_end is not None
                and final_shift_end <= final_shift_start
            ):
                raise ValueError("shift_end must be greater than shift_start.")

            # Step C (month/year check against final_date)
            resolved_roster_id = _resolve_target_roster_id(
                db, final_date, existing_roster_id, "allocation"
            )
            assert resolved_roster_id == existing_roster_id

            # Step E & F: Validate complete final entry and acquire sorted Working advisory locks
            process = _validate_employee_and_assignment_target(
                db,
                employee_id=final_employee_id,
                assignment_id=final_assignment_id,
                parsed_date=final_date,
            )

            old_is_working = (
                _normalize_status(existing_entry.get("schedule_status")) == "working"
            )
            new_is_working = final_normalized_status == "working"
            lock_targets: list[tuple[int, int, date]] = []
            if old_is_working:
                lock_targets.append(
                    (
                        existing_roster_id,
                        int(existing_entry["employee_id"]),
                        existing_entry["roster_date"],
                    )
                )
            if new_is_working:
                lock_targets.append(
                    (
                        existing_roster_id,
                        final_employee_id,
                        final_date,
                    )
                )
            if lock_targets:
                _acquire_working_entry_advisory_locks(db, lock_targets)

            _ensure_unique_roster_assignment_date(
                db,
                roster_id=existing_roster_id,
                assignment_id=final_assignment_id,
                parsed_date=final_date,
                exclude_entry_id=entry_id,
            )
            _validate_target_entry_rules(
                db,
                roster_id=existing_roster_id,
                employee_id=final_employee_id,
                assignment_id=final_assignment_id,
                process=process,
                parsed_date=final_date,
                normalized_schedule_status=final_normalized_status,
                exclude_entry_id=entry_id,
            )

            # Step G: Capture old snapshot prior to UPDATE
            old_values = _serialize_roster_entry_snapshot(existing_entry)

            # Step H: Update existing roster_entries row (is_manual_change = TRUE)
            updated_row = (
                db.execute(
                    text(
                        """
                        UPDATE roster_entries
                        SET employee_id = :employee_id,
                            assignment_id = :assignment_id,
                            roster_date = :roster_date,
                            schedule_status = :schedule_status,
                            shift_start = :shift_start,
                            shift_end = :shift_end,
                            is_manual_change = TRUE
                        WHERE entry_id = :entry_id
                        RETURNING entry_id,
                                  roster_id,
                                  employee_id,
                                  assignment_id,
                                  roster_date,
                                  schedule_status,
                                  shift_start,
                                  shift_end,
                                  is_manual_change,
                                  created_at
                        """
                    ),
                    {
                        "entry_id": entry_id,
                        "employee_id": final_employee_id,
                        "assignment_id": final_assignment_id,
                        "roster_date": final_date,
                        "schedule_status": final_canonical_status,
                        "shift_start": final_shift_start,
                        "shift_end": final_shift_end,
                    },
                )
                .mappings()
                .first()
            )
            if updated_row is None:
                raise RosterEntryNotFoundError(
                    f"Roster entry with ID {entry_id} was not found."
                )
            new_values = _serialize_roster_entry_snapshot(dict(updated_row))

            # Step I: Insert UPDATE audit record in the same savepoint/transaction
            audit_id, changed_at = _insert_roster_entry_audit(
                db,
                roster_id=existing_roster_id,
                entry_id=entry_id,
                change_action="UPDATE",
                old_values=old_values,
                new_values=new_values,
                changed_by=normalized_changed_by,
            )

            savepoint.commit()

        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            if _is_duplicate_roster_assignment_integrity_error(exc):
                date_str = (
                    final_date.isoformat() if final_date is not None else "requested date"
                )
                raise DuplicateRosterEntryError(
                    f"Roster {existing_roster_id} already has an entry for "
                    f"assignment {final_assignment_id} on {date_str}."
                ) from exc
            raise
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_transaction:
            db.commit()

        return {
            **new_values,
            "audit_id": audit_id,
            "change_action": "UPDATE",
            "changed_by": normalized_changed_by,
            "changed_at": changed_at.isoformat() if changed_at is not None else None,
            "message": "Roster entry updated successfully.",
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        DuplicateRosterEntryError,
        LookupError,
        ValueError,
    ):
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        logger.exception(
            "Database error updating roster entry entry_id=%s",
            entry_id,
        )
        raise RuntimeError(
            "Failed to update roster entry in the database."
        ) from exc
    except Exception:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise


def delete_roster_entry(
    db: Session,
    entry_id: int,
    changed_by: str | None = None,
) -> dict[str, Any]:
    """
    Delete a single entry from a Draft roster and record a DELETE audit snapshot
    in roster_entry_audit within one atomic savepoint/transaction.

    Locks the target roster_entries row with FOR UPDATE OF re, rejects deletion
    if the parent roster is not Draft or if any roster_conflicts row references
    the entry, and lets fk_audit_roster_entry (ON DELETE SET NULL) preserve the
    audit record with entry_id = NULL after the row is deleted.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(entry_id, int) or isinstance(entry_id, bool) or entry_id <= 0:
        raise ValueError("entry_id must be a positive integer.")

    normalized_changed_by = _normalize_changed_by(changed_by)

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None

    try:
        try:
            savepoint = db.begin_nested()

            # 1. Fetch and lock the target entry with parent roster metadata
            existing_entry = _get_roster_entry(db, entry_id, for_update=True)
            existing_roster_id = int(existing_entry["roster_id"])

            # 2. Only Draft rosters may have entries deleted
            raw_roster_status = existing_entry.get("roster_status")
            normalized_roster_status = _normalize_status(raw_roster_status)
            if normalized_roster_status == "archived":
                raise ValueError(
                    f"Roster ID {existing_roster_id} is Archived and cannot have entries deleted."
                )
            if normalized_roster_status != "draft":
                raise DraftRosterRequiredError(
                    f"Roster ID {existing_roster_id} has status '{raw_roster_status}'. "
                    "Deletion is only allowed on Draft rosters."
                )

            # 3. Check for existing validation conflicts referencing this entry
            referencing_conflicts = int(
                db.execute(
                    text(
                        """
                        SELECT COUNT(*)
                        FROM roster_conflicts
                        WHERE roster_entry_id = :entry_id
                        """
                    ),
                    {"entry_id": entry_id},
                ).scalar_one()
            )
            if referencing_conflicts > 0:
                raise RosterEntryReferencedByConflictError(
                    f"Roster entry {entry_id} cannot be deleted because "
                    f"{referencing_conflicts} existing validation conflict record(s) reference it."
                )

            # 4. Capture complete pre-deletion snapshot
            old_values = _serialize_roster_entry_snapshot(existing_entry)

            # 5. Insert DELETE audit record while entry_id still exists so
            # fk_audit_roster_entry (ON DELETE SET NULL) preserves it with entry_id = NULL
            audit_id, changed_at = _insert_roster_entry_audit(
                db,
                roster_id=existing_roster_id,
                entry_id=entry_id,
                change_action="DELETE",
                old_values=old_values,
                new_values=None,
                changed_by=normalized_changed_by,
            )

            # 6. Delete only the selected roster entry
            deleted_row = (
                db.execute(
                    text(
                        """
                        DELETE FROM roster_entries
                        WHERE entry_id = :entry_id
                        RETURNING entry_id
                        """
                    ),
                    {"entry_id": entry_id},
                )
                .mappings()
                .first()
            )
            if deleted_row is None:
                raise RosterEntryNotFoundError(
                    f"Roster entry with ID {entry_id} was not found."
                )
            deleted_entry_id = int(deleted_row["entry_id"])

            # 7. Commit savepoint
            savepoint.commit()

        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_transaction:
            db.commit()

        return {
            "entry_id": deleted_entry_id,
            "roster_id": existing_roster_id,
            "audit_id": audit_id,
            "change_action": "DELETE",
            "changed_by": normalized_changed_by,
            "changed_at": changed_at.isoformat() if changed_at is not None else None,
            "message": "Roster entry deleted successfully.",
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        RosterEntryReferencedByConflictError,
        LookupError,
        ValueError,
    ):
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        logger.exception(
            "Database error deleting roster entry entry_id=%s",
            entry_id,
        )
        raise RuntimeError(
            "Failed to delete roster entry from the database."
        ) from exc
    except Exception:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise


def _validate_optional_positive_int(
    value: int | None,
    field_name: str,
) -> int | None:
    """Validate an optional positive integer filter (rejecting booleans and <= 0)."""
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")
    return value


def _build_roster_entries_filter_clause(
    *,
    roster_id: int,
    parsed_roster_date: date | None,
    parsed_start_date: date | None,
    parsed_end_date: date | None,
    employee_id: int | None,
    process_id: int | None,
    brand_id: int | None,
    canonical_schedule_status: str | None,
) -> tuple[str, dict[str, Any]]:
    """Build shared SQL WHERE predicates and parameters for count and page queries."""
    conditions = ["re.roster_id = :roster_id"]
    params: dict[str, Any] = {"roster_id": roster_id}

    if parsed_roster_date is not None:
        conditions.append("re.roster_date = :roster_date")
        params["roster_date"] = parsed_roster_date
    if parsed_start_date is not None:
        conditions.append("re.roster_date >= :start_date")
        params["start_date"] = parsed_start_date
    if parsed_end_date is not None:
        conditions.append("re.roster_date <= :end_date")
        params["end_date"] = parsed_end_date
    if employee_id is not None:
        conditions.append("re.employee_id = :employee_id")
        params["employee_id"] = employee_id
    if process_id is not None:
        conditions.append("ea.process_id = :process_id")
        params["process_id"] = process_id
    if brand_id is not None:
        conditions.append("ea.brand_id = :brand_id")
        params["brand_id"] = brand_id
    if canonical_schedule_status is not None:
        conditions.append("re.schedule_status = :schedule_status")
        params["schedule_status"] = canonical_schedule_status

    return " AND ".join(conditions), params


def _serialize_roster_entry_detail_row(row: dict[str, Any]) -> dict[str, Any]:
    """Map a single joined roster_entries row into nested API-compatible dictionaries."""
    return {
        "entry_id": int(row["entry_id"]),
        "roster_id": int(row["roster_id"]),
        "roster_date": row["roster_date"].isoformat(),
        "schedule_status": row["schedule_status"],
        "shift_start": (
            row["shift_start"].isoformat()
            if row["shift_start"] is not None
            else None
        ),
        "shift_end": (
            row["shift_end"].isoformat()
            if row["shift_end"] is not None
            else None
        ),
        "is_manual_change": bool(row["is_manual_change"]),
        "created_at": (
            row["created_at"].isoformat()
            if row["created_at"] is not None
            else None
        ),
        "employee": {
            "employee_id": int(row["employee_id"]),
            "employee_code": row["employee_code"],
            "full_name": row["employee_full_name"],
            "status": row["employee_status"],
        },
        "assignment": {
            "assignment_id": int(row["assignment_id"]),
            "start_date": row["assignment_start_date"].isoformat(),
            "end_date": (
                row["assignment_end_date"].isoformat()
                if row["assignment_end_date"] is not None
                else None
            ),
            "status": row["assignment_status"],
        },
        "process": {
            "process_id": int(row["process_id"]),
            "process_code": row["process_code"],
            "process_name": row["process_name"],
            "status": row["process_status"],
        },
        "brand": {
            "brand_id": int(row["brand_id"]),
            "brand_code": row["brand_code"],
            "brand_name": row["brand_name"],
            "status": row["brand_status"],
        },
    }


def get_roster_entries(
    db: Session,
    roster_id: int,
    roster_date: date | datetime | str | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    employee_id: int | None = None,
    process_id: int | None = None,
    brand_id: int | None = None,
    schedule_status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """
    Read-only paginated retrieval of roster entries for a roster (Draft, Published,
    Finalised, or Archived), with database-level filtering and joined employee,
    assignment, process, and brand metadata.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    validated_employee_id = _validate_optional_positive_int(employee_id, "employee_id")
    validated_process_id = _validate_optional_positive_int(process_id, "process_id")
    validated_brand_id = _validate_optional_positive_int(brand_id, "brand_id")

    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise ValueError("page must be an integer >= 1.")
    if (
        not isinstance(page_size, int)
        or isinstance(page_size, bool)
        or page_size < 1
        or page_size > 200
    ):
        raise ValueError("page_size must be an integer between 1 and 200.")

    parsed_roster_date = (
        _parse_roster_date(roster_date) if roster_date is not None else None
    )
    parsed_start_date = (
        _parse_roster_date(start_date) if start_date is not None else None
    )
    parsed_end_date = (
        _parse_roster_date(end_date) if end_date is not None else None
    )

    if parsed_roster_date is not None and (
        parsed_start_date is not None or parsed_end_date is not None
    ):
        raise ValueError("roster_date cannot be combined with start_date or end_date.")
    if (
        parsed_start_date is not None
        and parsed_end_date is not None
        and parsed_end_date < parsed_start_date
    ):
        raise ValueError("end_date cannot be earlier than start_date.")

    canonical_schedule_status: str | None = None
    if schedule_status is not None:
        if not isinstance(schedule_status, str):
            raise ValueError("schedule_status must be a non-empty string.")
        normalized_status = _normalize_status(schedule_status)
        canonical_schedule_status = VALID_SCHEDULE_STATUS_MAP.get(normalized_status)
        if canonical_schedule_status is None:
            allowed_statuses = ", ".join(VALID_SCHEDULE_STATUS_MAP.values())
            raise ValueError(
                f"Invalid schedule_status '{schedule_status}'. Allowed values: {allowed_statuses}."
            )

    caller_had_transaction = db.in_transaction()

    try:
        # 1. Fetch parent roster metadata (all statuses permitted)
        roster_row = (
            db.execute(
                text(
                    """
                    SELECT roster_id, month, year, version, status
                    FROM rosters
                    WHERE roster_id = :roster_id
                    """
                ),
                {"roster_id": roster_id},
            )
            .mappings()
            .first()
        )
        if roster_row is None:
            raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")

        roster_month = int(roster_row["month"])
        roster_year = int(roster_row["year"])
        roster_version = int(roster_row["version"])
        roster_status = roster_row.get("status")

        # Validate every supplied date belongs to the target roster's month and year
        for field_label, dt_val in (
            ("roster_date", parsed_roster_date),
            ("start_date", parsed_start_date),
            ("end_date", parsed_end_date),
        ):
            if dt_val is not None and (
                dt_val.month != roster_month or dt_val.year != roster_year
            ):
                raise ValueError(
                    f"Roster ID {roster_id} ({roster_year:04d}-{roster_month:02d}) does not "
                    f"match requested {field_label} ({dt_val.year:04d}-{dt_val.month:02d})."
                )

        from_joins_sql = """
            FROM roster_entries re
            INNER JOIN employees e ON e.employee_id = re.employee_id
            INNER JOIN employee_assignments ea ON ea.assignment_id = re.assignment_id
            INNER JOIN processes p ON p.process_id = ea.process_id
            INNER JOIN brands b ON b.brand_id = ea.brand_id
        """
        where_sql, base_params = _build_roster_entries_filter_clause(
            roster_id=roster_id,
            parsed_roster_date=parsed_roster_date,
            parsed_start_date=parsed_start_date,
            parsed_end_date=parsed_end_date,
            employee_id=validated_employee_id,
            process_id=validated_process_id,
            brand_id=validated_brand_id,
            canonical_schedule_status=canonical_schedule_status,
        )

        # 2. Separate COUNT(*) query so out-of-range pages still preserve accurate totals
        total_count = int(
            db.execute(
                text(f"SELECT COUNT(*) {from_joins_sql} WHERE {where_sql}"),
                base_params,
            ).scalar_one()
        )

        offset = (page - 1) * page_size
        page_params = {
            **base_params,
            "limit": page_size,
            "offset": offset,
        }

        # 3. Single joined paginated query with deterministic tie-breaking ordering
        entry_rows = (
            db.execute(
                text(
                    f"""
                    SELECT
                        re.entry_id,
                        re.roster_id,
                        re.roster_date,
                        re.schedule_status,
                        re.shift_start,
                        re.shift_end,
                        re.is_manual_change,
                        re.created_at,
                        e.employee_id,
                        e.employee_code,
                        e.full_name   AS employee_full_name,
                        e.status      AS employee_status,
                        ea.assignment_id,
                        ea.start_date AS assignment_start_date,
                        ea.end_date   AS assignment_end_date,
                        ea.status     AS assignment_status,
                        p.process_id,
                        p.process_code,
                        p.process_name,
                        p.status      AS process_status,
                        b.brand_id,
                        b.brand_code,
                        b.brand_name,
                        b.status      AS brand_status
                    {from_joins_sql}
                    WHERE {where_sql}
                    ORDER BY re.roster_date ASC, e.full_name ASC, re.entry_id ASC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                page_params,
            )
            .mappings()
            .all()
        )

        entries = [
            _serialize_roster_entry_detail_row(dict(row)) for row in entry_rows
        ]
        total_pages = (total_count + page_size - 1) // page_size if total_count > 0 else 0
        has_next = page < total_pages
        has_previous = total_count > 0 and page > 1

        return {
            "roster_id": roster_id,
            "month": roster_month,
            "year": roster_year,
            "version": roster_version,
            "roster_status": roster_status,
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": has_next,
            "has_previous": has_previous,
            "entries": entries,
            "message": (
                f"Retrieved {len(entries)} roster "
                f"{'entry' if len(entries) == 1 else 'entries'}."
                if entries
                else "No roster entries matched the specified criteria."
            ),
        }

    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        DraftRosterRequiredError,
        LookupError,
        ValueError,
    ):
        raise
    except SQLAlchemyError as exc:
        logger.exception(
            "Database error retrieving roster entries roster_id=%s",
            roster_id,
        )
        raise RuntimeError(
            "Failed to retrieve roster entries from the database."
        ) from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


# =============================================================================
# Phase 5: Roster Lifecycle Management & Dashboard Summary
# =============================================================================


def _validate_required_month_year(month: int, year: int) -> tuple[int, int]:
    """Validate calendar month (1-12) and year (2000-2100) rejecting booleans."""
    if not isinstance(month, int) or isinstance(month, bool) or month < 1 or month > 12:
        raise ValueError("month must be an integer between 1 and 12.")
    if not isinstance(year, int) or isinstance(year, bool) or year < 2000 or year > 2100:
        raise ValueError("year must be an integer between 2000 and 2100.")
    return month, year


def _serialize_roster_metadata_row(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize a rosters row into API metadata (using generated_at as created_at)."""
    generated_at = row.get("generated_at")
    generated_iso = generated_at.isoformat() if generated_at is not None else None
    return {
        "roster_id": int(row["roster_id"]),
        "month": int(row["month"]),
        "year": int(row["year"]),
        "version": int(row["version"]),
        "roster_status": row["status"],
        "created_at": generated_iso,
        "updated_at": None,
        "generated_at": generated_iso,
        "created_by": row.get("created_by"),
        "entry_count": int(row.get("entry_count") or 0),
    }


def _acquire_roster_period_lock(db: Session, month: int, year: int) -> None:
    """Serialize concurrent roster creations for the same (month, year) period."""
    canonical = f"smart_roster:p5:create_roster:v1:{year:04d}:{month:02d}".encode("utf-8")
    digest = hashlib.sha256(canonical).digest()
    lock_key_1, lock_key_2 = struct.unpack(">ii", digest[:8])
    db.execute(
        text(
            "SELECT pg_advisory_xact_lock("
            "CAST(:lock_key_1 AS integer), "
            "CAST(:lock_key_2 AS integer))"
        ),
        {"lock_key_1": lock_key_1, "lock_key_2": lock_key_2},
    )


def list_rosters(
    db: Session,
    month: int | None = None,
    year: int | None = None,
    roster_status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """
    List existing rosters with optional month, year, and status filters plus pagination.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if month is not None and (
        not isinstance(month, int) or isinstance(month, bool) or month < 1 or month > 12
    ):
        raise ValueError("month must be an integer between 1 and 12.")
    if year is not None and (
        not isinstance(year, int) or isinstance(year, bool) or year < 2000 or year > 2100
    ):
        raise ValueError("year must be an integer between 2000 and 2100.")
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise ValueError("page must be an integer >= 1.")
    if (
        not isinstance(page_size, int)
        or isinstance(page_size, bool)
        or page_size < 1
        or page_size > 200
    ):
        raise ValueError("page_size must be an integer between 1 and 200.")

    canonical_status: str | None = None
    if roster_status is not None:
        if not isinstance(roster_status, str) or not roster_status.strip():
            raise ValueError("roster_status must be a non-empty string when provided.")
        canonical_status = VALID_ROSTER_STATUS_MAP.get(_normalize_status(roster_status))
        if canonical_status is None:
            allowed = ", ".join(VALID_ROSTER_STATUS_MAP.values())
            raise ValueError(
                f"Invalid roster_status '{roster_status}'. Allowed values: {allowed}."
            )

    conditions: list[str] = []
    params: dict[str, Any] = {}
    if month is not None:
        conditions.append("r.month = :month")
        params["month"] = month
    if year is not None:
        conditions.append("r.year = :year")
        params["year"] = year
    if canonical_status is not None:
        conditions.append("LOWER(TRIM(COALESCE(r.status, ''))) = :roster_status_norm")
        params["roster_status_norm"] = _normalize_status(canonical_status)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    caller_had_transaction = db.in_transaction()

    try:
        total_count = int(
            db.execute(
                text(f"SELECT COUNT(*) FROM rosters r {where_sql}"),
                params,
            ).scalar_one()
        )
        offset = (page - 1) * page_size
        rows = (
            db.execute(
                text(
                    f"""
                    SELECT r.roster_id,
                           r.month,
                           r.year,
                           r.version,
                           r.status,
                           r.generated_at,
                           r.created_by,
                           COALESCE(ec.entry_count, 0) AS entry_count
                    FROM rosters r
                    LEFT JOIN (
                        SELECT roster_id, COUNT(*) AS entry_count
                        FROM roster_entries
                        GROUP BY roster_id
                    ) ec ON ec.roster_id = r.roster_id
                    {where_sql}
                    ORDER BY r.year DESC, r.month DESC, r.version DESC, r.roster_id DESC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {**params, "limit": page_size, "offset": offset},
            )
            .mappings()
            .all()
        )
        rosters = [_serialize_roster_metadata_row(dict(row)) for row in rows]
        total_pages = (total_count + page_size - 1) // page_size if total_count > 0 else 0
        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": total_count > 0 and page > 1,
            "rosters": rosters,
            "message": (
                f"Retrieved {len(rosters)} {'roster' if len(rosters) == 1 else 'rosters'}."
                if rosters
                else "No rosters matched the specified criteria."
            ),
        }
    except ValueError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error listing rosters")
        raise RuntimeError("Failed to list rosters from the database.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def create_roster(
    db: Session,
    month: int,
    year: int,
    created_by: str | None = None,
) -> dict[str, Any]:
    """
    Create a new Draft roster for (month, year) inside an atomic transaction.

    Prevents duplicate active Draft rosters for the same period and increments
    version cleanly when only non-Draft historical versions exist.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_required_month_year(month, year)
    normalized_created_by = _normalize_changed_by(created_by)

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None

    try:
        try:
            savepoint = db.begin_nested()
            _acquire_roster_period_lock(db, month, year)

            existing_rows = (
                db.execute(
                    text(
                        """
                        SELECT roster_id, version, status
                        FROM rosters
                        WHERE month = :month
                          AND year = :year
                        ORDER BY version DESC
                        FOR UPDATE
                        """
                    ),
                    {"month": month, "year": year},
                )
                .mappings()
                .all()
            )

            for row in existing_rows:
                if _normalize_status(row.get("status")) == "draft":
                    raise DuplicateDraftRosterError(
                        f"A Draft roster already exists for {year:04d}-{month:02d} "
                        f"(roster_id={row['roster_id']}, version={row['version']})."
                    )

            next_version = (
                max(int(row["version"]) for row in existing_rows) + 1
                if existing_rows
                else 1
            )

            created_row = (
                db.execute(
                    text(
                        """
                        INSERT INTO rosters (month, year, version, status, created_by)
                        VALUES (:month, :year, :version, 'Draft', :created_by)
                        RETURNING roster_id, month, year, version, status, generated_at, created_by
                        """
                    ),
                    {
                        "month": month,
                        "year": year,
                        "version": next_version,
                        "created_by": normalized_created_by,
                    },
                )
                .mappings()
                .one()
            )
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise DuplicateDraftRosterError(
                f"Roster creation conflicted with an existing version for {year:04d}-{month:02d}."
            ) from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_transaction:
            db.commit()

        serialized = _serialize_roster_metadata_row({**dict(created_row), "entry_count": 0})
        return {
            **serialized,
            "message": "Draft roster created successfully.",
        }
    except (DuplicateDraftRosterError, ValueError):
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        logger.exception("Database error creating roster month=%s year=%s", month, year)
        raise RuntimeError("Failed to create roster in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise


def _transition_roster_status(
    db: Session,
    roster_id: int,
    target_status: str,
) -> dict[str, Any]:
    """
    Transition an existing roster along strictly supported lifecycle edges:
    Draft -> Published, Published -> Finalised.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    normalized_target = _normalize_status(target_status)
    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None

    try:
        try:
            savepoint = db.begin_nested()
            row = (
                db.execute(
                    text(
                        """
                        SELECT roster_id, month, year, version, status, generated_at, created_by
                        FROM rosters
                        WHERE roster_id = :roster_id
                        FOR UPDATE
                        """
                    ),
                    {"roster_id": roster_id},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")

            current_raw_status = str(row["status"])
            transition_pair = _VALID_ROSTER_STATUS_TRANSITIONS.get(
                (_normalize_status(current_raw_status), normalized_target)
            )
            if transition_pair is None:
                required_source = "Draft" if normalized_target == "published" else "Published"
                raise InvalidRosterStatusTransitionError(
                    f"Cannot transition roster {roster_id} from '{current_raw_status}' "
                    f"to '{target_status}'. Only '{required_source}' rosters can transition to '{target_status}'."
                )

            previous_canonical, target_canonical = transition_pair
            updated_row = (
                db.execute(
                    text(
                        """
                        UPDATE rosters
                        SET status = :new_status
                        WHERE roster_id = :roster_id
                        RETURNING roster_id, month, year, version, status, generated_at, created_by
                        """
                    ),
                    {"new_status": target_canonical, "roster_id": roster_id},
                )
                .mappings()
                .one()
            )
            entry_count = int(
                db.execute(
                    text("SELECT COUNT(*) FROM roster_entries WHERE roster_id = :roster_id"),
                    {"roster_id": roster_id},
                ).scalar_one()
            )
            try:
                from app.services.roster_enhancements_service import emit_roster_notification

                emit_roster_notification(
                    db,
                    roster_id=roster_id,
                    severity="info",
                    event_type=(
                        "ROSTER_PUBLISHED"
                        if target_canonical == "Published"
                        else "ROSTER_FINALISED"
                    ),
                    title=f"Roster #{roster_id} {target_canonical}",
                    message=(
                        f"Roster #{roster_id} ({int(updated_row['year']):04d}-{int(updated_row['month']):02d} "
                        f"v{int(updated_row['version'])}) moved from {previous_canonical} to "
                        f"{target_canonical} with {entry_count} scheduled entry/entries."
                    ),
                )
            except SQLAlchemyError:
                pass
            savepoint.commit()
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_transaction:
            db.commit()

        serialized = _serialize_roster_metadata_row(
            {**dict(updated_row), "entry_count": entry_count}
        )
        return {
            **serialized,
            "previous_status": previous_canonical,
            "message": f"Roster {roster_id} transitioned from {previous_canonical} to {target_canonical}.",
        }
    except (RosterNotFoundError, InvalidRosterStatusTransitionError, ValueError):
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        logger.exception(
            "Database error transitioning roster_id=%s target_status=%s",
            roster_id,
            target_status,
        )
        raise RuntimeError("Failed to update roster status in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_transaction:
            db.rollback()
        raise


def publish_roster(db: Session, roster_id: int) -> dict[str, Any]:
    """Transition an existing Draft roster to Published status."""
    return _transition_roster_status(db, roster_id, "Published")


def finalise_roster(db: Session, roster_id: int) -> dict[str, Any]:
    """Transition an existing Published roster to Finalised status."""
    return _transition_roster_status(db, roster_id, "Finalised")


def get_roster_summary(db: Session, roster_id: int) -> dict[str, Any]:
    """
    Compute read-only staffing summary, daily breakdown, and process-level breakdown
    for any existing roster (populated or empty) using constant batched queries.

    Respects Modules 1-3 operating-day, required-staff, and Working-entry rules
    without modifying entries or running automated validation.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    caller_had_transaction = db.in_transaction()

    try:
        # Query 1: Fetch roster metadata
        roster_row = (
            db.execute(
                text(
                    """
                    SELECT roster_id, month, year, version, status, generated_at, created_by
                    FROM rosters
                    WHERE roster_id = :roster_id
                    """
                ),
                {"roster_id": roster_id},
            )
            .mappings()
            .first()
        )
        if roster_row is None:
            raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")

        month = int(roster_row["month"])
        year = int(roster_row["year"])
        _, total_days = calendar.monthrange(year, month)
        month_start = date(year, month, 1)
        month_end = date(year, month, total_days)

        # Query 2: Batch-fetch all processes
        process_rows = (
            db.execute(
                text(
                    """
                    SELECT process_id, brand_id, process_code, process_name, status
                    FROM processes
                    ORDER BY process_id ASC
                    """
                )
            )
            .mappings()
            .all()
        )
        active_processes = [
            dict(p) for p in process_rows if _normalize_status(p.get("status")) == "active"
        ]

        # Query 3: Batch-fetch candidate process_rules overlapping this month in exact precedence order
        rules_by_process: dict[int, list[dict[str, Any]]] = {}
        all_rule_ids: list[int] = []
        if active_processes:
            rule_rows = (
                db.execute(
                    text(
                        """
                        SELECT rule_id, process_id, operating_type, effective_from, effective_to
                        FROM process_rules
                        WHERE effective_from <= :month_end
                          AND (effective_to IS NULL OR effective_to >= :month_start)
                        ORDER BY process_id ASC,
                                 effective_from DESC,
                                 (effective_to IS NULL) ASC,
                                 rule_id DESC
                        """
                    ),
                    {"month_start": month_start, "month_end": month_end},
                )
                .mappings()
                .all()
            )
            for rr in rule_rows:
                pid = int(rr["process_id"])
                rules_by_process.setdefault(pid, []).append(dict(rr))
                all_rule_ids.append(int(rr["rule_id"]))

        # Query 4: Batch-fetch all process_day_rules for candidate rules
        day_rules_lookup: dict[tuple[int, int], dict[str, Any]] = {}
        if all_rule_ids:
            day_rule_rows = (
                db.execute(
                    text(
                        """
                        SELECT day_rule_id, rule_id, day_of_week, is_operational, minimum_staff
                        FROM process_day_rules
                        WHERE rule_id IN :rule_ids
                        """
                    ).bindparams(bindparam("rule_ids", expanding=True)),
                    {"rule_ids": all_rule_ids},
                )
                .mappings()
                .all()
            )
            for dr in day_rule_rows:
                day_rules_lookup[(int(dr["rule_id"]), int(dr["day_of_week"]))] = dict(dr)

        # Query 5: Batch-fetch all saved roster_entries for this roster month
        entry_rows = (
            db.execute(
                text(
                    """
                    SELECT re.entry_id,
                           re.roster_date,
                           re.employee_id,
                           re.assignment_id,
                           re.schedule_status,
                           e.full_name     AS employee_name,
                           e.employee_code AS employee_code,
                           ea.process_id   AS process_id
                    FROM roster_entries re
                    LEFT JOIN employees e ON e.employee_id = re.employee_id
                    LEFT JOIN employee_assignments ea ON ea.assignment_id = re.assignment_id
                    WHERE re.roster_id = :roster_id
                      AND re.roster_date >= :month_start
                      AND re.roster_date <= :month_end
                    ORDER BY re.roster_date ASC, e.full_name ASC, re.entry_id ASC
                    """
                ),
                {
                    "roster_id": roster_id,
                    "month_start": month_start,
                    "month_end": month_end,
                },
            )
            .mappings()
            .all()
        )

        total_entries = len(entry_rows)
        total_working_entries = 0
        entries_count_by_date: dict[date, int] = {}
        working_by_date_proc: dict[tuple[date, int], dict[int, dict[str, Any]]] = {}

        for er in entry_rows:
            r_date = er["roster_date"]
            entries_count_by_date[r_date] = entries_count_by_date.get(r_date, 0) + 1
            if _normalize_status(er.get("schedule_status")) != "working":
                continue
            total_working_entries += 1
            if er.get("process_id") is None or er.get("employee_id") is None:
                continue
            key = (r_date, int(er["process_id"]))
            emp_id = int(er["employee_id"])
            bucket = working_by_date_proc.setdefault(key, {})
            if emp_id not in bucket:
                bucket[emp_id] = {
                    "employee_id": emp_id,
                    "employee_code": er.get("employee_code") or "",
                    "employee_name": er.get("employee_name") or f"Employee #{emp_id}",
                    "assignment_id": int(er["assignment_id"]),
                }

        daily_rosters: list[dict[str, Any]] = []
        process_agg: dict[int, dict[str, Any]] = {}
        distinct_operational_process_ids: set[int] = set()
        total_operational_days = 0
        total_process_days = 0
        fully_staffed_process_days = 0
        total_required_staff = 0
        total_assigned_staff = 0
        total_shortage = 0

        for day in range(1, total_days + 1):
            current_date = date(year, month, day)
            pg_weekday = _to_postgres_weekday(current_date)

            day_processes: list[dict[str, Any]] = []
            day_required = 0
            day_assigned = 0
            day_shortage = 0

            for proc in active_processes:
                proc_id = int(proc["process_id"])
                effective_rule = None
                for candidate_rule in rules_by_process.get(proc_id, []):
                    eff_from = candidate_rule["effective_from"]
                    eff_to = candidate_rule["effective_to"]
                    if eff_from <= current_date and (eff_to is None or eff_to >= current_date):
                        effective_rule = candidate_rule
                        break

                if effective_rule is None:
                    continue

                day_rule = day_rules_lookup.get((int(effective_rule["rule_id"]), pg_weekday))
                if day_rule is None or not bool(day_rule["is_operational"]):
                    continue

                req_staff = max(0, int(day_rule["minimum_staff"] or 0))
                assigned_employees = list(
                    working_by_date_proc.get((current_date, proc_id), {}).values()
                )
                assigned_count = len(assigned_employees)
                shortage = max(0, req_staff - assigned_count)

                distinct_operational_process_ids.add(proc_id)
                total_process_days += 1
                if shortage == 0:
                    fully_staffed_process_days += 1

                day_required += req_staff
                day_assigned += assigned_count
                day_shortage += shortage

                day_processes.append(
                    {
                        "process_id": proc_id,
                        "process_name": proc["process_name"],
                        "required_staff": req_staff,
                        "assigned_staff": assigned_count,
                        "shortage": shortage,
                        "assigned_employees": assigned_employees,
                    }
                )

                agg = process_agg.get(proc_id)
                if agg is None:
                    agg = {
                        "process_id": proc_id,
                        "process_code": proc.get("process_code") or "",
                        "process_name": proc["process_name"],
                        "brand_id": int(proc["brand_id"]),
                        "operational_days": 0,
                        "fully_staffed_days": 0,
                        "required_staff": 0,
                        "assigned_staff": 0,
                        "shortage": 0,
                    }
                    process_agg[proc_id] = agg

                agg["operational_days"] += 1
                if shortage == 0:
                    agg["fully_staffed_days"] += 1
                agg["required_staff"] += req_staff
                agg["assigned_staff"] += assigned_count
                agg["shortage"] += shortage

            is_operational_day = len(day_processes) > 0
            if is_operational_day:
                total_operational_days += 1

            total_required_staff += day_required
            total_assigned_staff += day_assigned
            total_shortage += day_shortage

            daily_rosters.append(
                {
                    "date": current_date.isoformat(),
                    "is_operational_day": is_operational_day,
                    "total_required_staff": day_required,
                    "total_assigned_staff": day_assigned,
                    "total_shortage": day_shortage,
                    "total_entries": entries_count_by_date.get(current_date, 0),
                    "processes": day_processes,
                }
            )

        process_breakdown = [
            {
                **agg,
                "is_fully_staffed": agg["shortage"] == 0,
            }
            for agg in sorted(process_agg.values(), key=lambda item: item["process_id"])
        ]

        roster_meta = _serialize_roster_metadata_row(
            {**dict(roster_row), "entry_count": total_entries}
        )
        return {
            **roster_meta,
            "total_days": total_days,
            "total_operational_days": total_operational_days,
            "total_processes": len(distinct_operational_process_ids),
            "total_process_days": total_process_days,
            "total_entries": total_entries,
            "total_working_entries": total_working_entries,
            "total_required_staff": total_required_staff,
            "total_assigned_staff": total_assigned_staff,
            "total_shortage": total_shortage,
            "fully_staffed_process_days": fully_staffed_process_days,
            "is_fully_staffed": total_shortage == 0,
            "daily_rosters": daily_rosters,
            "process_breakdown": process_breakdown,
            "message": f"Retrieved dashboard staffing summary for roster {roster_id}.",
        }
    except (RosterNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception(
            "Database error building roster summary for roster_id=%s", roster_id
        )
        raise RuntimeError("Failed to compute roster summary from the database.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


_VALID_AUDIT_ACTIONS = {
    "create": "CREATE",
    "update": "UPDATE",
    "delete": "DELETE",
}


def _decode_jsonb_snapshot(raw_val: Any) -> dict[str, Any] | None:
    if raw_val is None:
        return None
    if isinstance(raw_val, dict):
        return raw_val
    if isinstance(raw_val, str):
        return json.loads(raw_val)
    return dict(raw_val)


def list_roster_audit_history(
    db: Session,
    *,
    roster_id: int | None = None,
    entry_id: int | None = None,
    change_action: str | None = None,
    changed_by: str | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """
    Read-only paginated retrieval of persisted roster_entry_audit records with
    parent roster period/status metadata and pre/post JSON snapshots.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise ValueError("page must be an integer >= 1.")
    if (
        not isinstance(page_size, int)
        or isinstance(page_size, bool)
        or page_size < 1
        or page_size > 200
    ):
        raise ValueError("page_size must be an integer between 1 and 200.")

    if roster_id is not None:
        _validate_optional_positive_int(roster_id, "roster_id")
    if entry_id is not None:
        _validate_optional_positive_int(entry_id, "entry_id")

    canonical_action: str | None = None
    if change_action is not None:
        trimmed_action = str(change_action).strip()
        if trimmed_action:
            canonical_action = _VALID_AUDIT_ACTIONS.get(trimmed_action.lower())
            if canonical_action is None:
                raise ValueError(
                    "Invalid change_action. Expected one of: CREATE, UPDATE, DELETE."
                )

    parsed_start = _parse_roster_date(start_date) if start_date is not None else None
    parsed_end = _parse_roster_date(end_date) if end_date is not None else None
    if parsed_start is not None and parsed_end is not None and parsed_end < parsed_start:
        raise ValueError("end_date must be on or after start_date.")

    caller_had_transaction = db.in_transaction()
    try:
        clauses = ["1=1"]
        params: dict[str, Any] = {}

        if roster_id is not None:
            clauses.append("a.roster_id = :roster_id")
            params["roster_id"] = roster_id
        if entry_id is not None:
            clauses.append("a.entry_id = :entry_id")
            params["entry_id"] = entry_id
        if canonical_action is not None:
            clauses.append("UPPER(TRIM(a.change_action)) = :change_action")
            params["change_action"] = canonical_action
        if changed_by is not None and changed_by.strip():
            clauses.append("COALESCE(a.changed_by, '') ILIKE :changed_by")
            params["changed_by"] = f"%{changed_by.strip()}%"
        if parsed_start is not None:
            clauses.append("a.changed_at >= :start_dt")
            params["start_dt"] = datetime.combine(parsed_start, time.min)
        if parsed_end is not None:
            clauses.append("a.changed_at < :end_exclusive_dt")
            params["end_exclusive_dt"] = datetime.combine(
                parsed_end + timedelta(days=1), time.min
            )

        where_sql = " AND ".join(clauses)
        total_count = int(
            db.execute(
                text(f"SELECT COUNT(*) FROM roster_entry_audit a WHERE {where_sql}"),
                params,
            ).scalar_one()
        )
        total_pages = (total_count + page_size - 1) // page_size if total_count > 0 else 0
        offset = (page - 1) * page_size

        rows = (
            db.execute(
                text(
                    f"""
                    SELECT
                        a.audit_id,
                        a.roster_id,
                        r.month AS roster_month,
                        r.year AS roster_year,
                        r.version AS roster_version,
                        r.status AS roster_status,
                        a.entry_id,
                        a.change_action,
                        a.old_values,
                        a.new_values,
                        a.changed_by,
                        a.changed_at
                    FROM roster_entry_audit a
                    INNER JOIN rosters r ON r.roster_id = a.roster_id
                    WHERE {where_sql}
                    ORDER BY a.changed_at DESC, a.audit_id DESC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {**params, "limit": page_size, "offset": offset},
            )
            .mappings()
            .all()
        )

        items = [
            {
                "audit_id": int(row["audit_id"]),
                "roster_id": int(row["roster_id"]),
                "roster_month": int(row["roster_month"]),
                "roster_year": int(row["roster_year"]),
                "roster_version": int(row["roster_version"]),
                "roster_status": row["roster_status"],
                "entry_id": int(row["entry_id"]) if row["entry_id"] is not None else None,
                "change_action": row["change_action"],
                "old_values": _decode_jsonb_snapshot(row.get("old_values")),
                "new_values": _decode_jsonb_snapshot(row.get("new_values")),
                "changed_by": row.get("changed_by"),
                "changed_at": (
                    row["changed_at"].isoformat() if row.get("changed_at") is not None else None
                ),
            }
            for row in rows
        ]

        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": total_pages > 0 and page < total_pages,
            "has_previous": page > 1 and total_count > 0,
            "items": items,
            "message": f"Found {total_count} roster entry audit record(s).",
        }
    except ValueError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error querying roster entry audit history")
        raise RuntimeError("Failed to retrieve audit history from the database.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def export_roster_data(
    db: Session,
    *,
    roster_id: int,
    export_format: str = "csv",
    roster_date: date | datetime | str | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    employee_id: int | None = None,
    process_id: int | None = None,
    brand_id: int | None = None,
    schedule_status: str | None = None,
    include_summary: bool = True,
) -> dict[str, Any]:
    """
    Export matching roster entries (and optional staffing summary sheet for XLSX)
    to downloadable CSV, Excel (.xlsx), or Google Sheets-ready TSV bytes.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    fmt = str(export_format or "").strip().lower()
    if fmt not in {"csv", "xlsx", "tsv"}:
        raise ValueError("export_format must be one of: csv, xlsx, tsv.")

    validated_employee_id = _validate_optional_positive_int(employee_id, "employee_id")
    validated_process_id = _validate_optional_positive_int(process_id, "process_id")
    validated_brand_id = _validate_optional_positive_int(brand_id, "brand_id")

    parsed_roster_date = _parse_roster_date(roster_date) if roster_date is not None else None
    parsed_start_date = _parse_roster_date(start_date) if start_date is not None else None
    parsed_end_date = _parse_roster_date(end_date) if end_date is not None else None

    if parsed_roster_date is not None and (
        parsed_start_date is not None or parsed_end_date is not None
    ):
        raise ValueError("roster_date cannot be combined with start_date or end_date.")
    if (
        parsed_start_date is not None
        and parsed_end_date is not None
        and parsed_end_date < parsed_start_date
    ):
        raise ValueError("end_date cannot be earlier than start_date.")

    canonical_schedule_status: str | None = None
    if schedule_status is not None:
        canonical_schedule_status = VALID_SCHEDULE_STATUS_MAP.get(
            _normalize_status(schedule_status)
        )
        if canonical_schedule_status is None:
            allowed_statuses = ", ".join(VALID_SCHEDULE_STATUS_MAP.values())
            raise ValueError(
                f"Invalid schedule_status '{schedule_status}'. Allowed values: {allowed_statuses}."
            )

    caller_had_transaction = db.in_transaction()
    try:
        roster_row = (
            db.execute(
                text(
                    """
                    SELECT roster_id, month, year, version, status
                    FROM rosters
                    WHERE roster_id = :roster_id
                    """
                ),
                {"roster_id": roster_id},
            )
            .mappings()
            .first()
        )
        if roster_row is None:
            raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")

        roster_month = int(roster_row["month"])
        roster_year = int(roster_row["year"])
        roster_version = int(roster_row["version"])

        for field_label, dt_val in (
            ("roster_date", parsed_roster_date),
            ("start_date", parsed_start_date),
            ("end_date", parsed_end_date),
        ):
            if dt_val is not None and (
                dt_val.month != roster_month or dt_val.year != roster_year
            ):
                raise ValueError(
                    f"Roster ID {roster_id} ({roster_year:04d}-{roster_month:02d}) does not "
                    f"match requested {field_label} ({dt_val.year:04d}-{dt_val.month:02d})."
                )

        where_sql, base_params = _build_roster_entries_filter_clause(
            roster_id=roster_id,
            parsed_roster_date=parsed_roster_date,
            parsed_start_date=parsed_start_date,
            parsed_end_date=parsed_end_date,
            employee_id=validated_employee_id,
            process_id=validated_process_id,
            brand_id=validated_brand_id,
            canonical_schedule_status=canonical_schedule_status,
        )

        entry_rows = (
            db.execute(
                text(
                    f"""
                    SELECT
                        re.entry_id,
                        re.roster_date,
                        re.schedule_status,
                        re.shift_start,
                        re.shift_end,
                        re.is_manual_change,
                        e.employee_id,
                        e.employee_code,
                        e.full_name AS employee_full_name,
                        p.process_id,
                        p.process_code,
                        p.process_name,
                        b.brand_id,
                        b.brand_code,
                        b.brand_name,
                        ea.assignment_id
                    FROM roster_entries re
                    INNER JOIN employees e ON e.employee_id = re.employee_id
                    INNER JOIN employee_assignments ea ON ea.assignment_id = re.assignment_id
                    INNER JOIN processes p ON p.process_id = ea.process_id
                    INNER JOIN brands b ON b.brand_id = ea.brand_id
                    WHERE {where_sql}
                    ORDER BY re.roster_date ASC, e.full_name ASC, re.entry_id ASC
                    """
                ),
                base_params,
            )
            .mappings()
            .all()
        )

        headers = [
            "Entry ID",
            "Roster Date",
            "Weekday",
            "Employee ID",
            "Employee Code",
            "Employee Name",
            "Brand Code",
            "Brand Name",
            "Process Code",
            "Process Name",
            "Assignment ID",
            "Schedule Status",
            "Shift Start",
            "Shift End",
            "Source",
        ]
        rows: list[list[Any]] = []
        for r in entry_rows:
            dt: date = r["roster_date"]
            rows.append(
                [
                    int(r["entry_id"]),
                    dt.isoformat(),
                    dt.strftime("%A"),
                    int(r["employee_id"]),
                    r["employee_code"],
                    r["employee_full_name"],
                    r["brand_code"],
                    r["brand_name"],
                    r["process_code"],
                    r["process_name"],
                    int(r["assignment_id"]),
                    r["schedule_status"],
                    r["shift_start"].isoformat() if r["shift_start"] is not None else "",
                    r["shift_end"].isoformat() if r["shift_end"] is not None else "",
                    "Manual Edit" if r["is_manual_change"] else "Auto-Generated",
                ]
            )

        base_filename = f"roster_{roster_year:04d}_{roster_month:02d}_v{roster_version}_id{roster_id}"
        if fmt == "csv":
            return {
                "content": export_rows_to_csv_bytes(headers, rows),
                "media_type": "text/csv; charset=utf-8",
                "filename": f"{base_filename}.csv",
                "row_count": len(rows),
            }
        if fmt == "tsv":
            tsv_text = export_rows_to_tsv_text(headers, rows)
            return {
                "content": tsv_text.encode("utf-8"),
                "media_type": "text/tab-separated-values; charset=utf-8",
                "filename": f"{base_filename}.tsv",
                "row_count": len(rows),
            }

        sheets: list[dict[str, Any]] = [
            {"name": "Schedule Entries", "headers": headers, "rows": rows}
        ]
        if include_summary:
            summary = get_roster_summary(db=db, roster_id=roster_id)
            summary_headers = [
                "Process ID",
                "Process Code",
                "Process Name",
                "Operational Days",
                "Fully Staffed Days",
                "Required Staff",
                "Assigned Working Staff",
                "Total Shortage",
                "Status",
            ]
            summary_rows = [
                [
                    p["process_id"],
                    p["process_code"],
                    p["process_name"],
                    p["operational_days"],
                    p["fully_staffed_days"],
                    p["required_staff"],
                    p["assigned_staff"],
                    p["shortage"],
                    "Sufficient" if p["is_fully_staffed"] else f"Short ({p['shortage']})",
                ]
                for p in summary["process_breakdown"]
            ]
            daily_headers = [
                "Date",
                "Operational Day",
                "Required Staff",
                "Assigned Staff",
                "Shortage",
                "Saved Entries",
            ]
            daily_rows = [
                [
                    d["date"],
                    "Yes" if d["is_operational_day"] else "No",
                    d["total_required_staff"],
                    d["total_assigned_staff"],
                    d["total_shortage"],
                    d["total_entries"],
                ]
                for d in summary["daily_rosters"]
            ]
            sheets.append(
                {
                    "name": "Process Summary",
                    "headers": summary_headers,
                    "rows": summary_rows,
                }
            )
            sheets.append(
                {
                    "name": "Daily Coverage",
                    "headers": daily_headers,
                    "rows": daily_rows,
                }
            )

        return {
            "content": export_sheets_to_xlsx_bytes(sheets),
            "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "filename": f"{base_filename}.xlsx",
            "row_count": len(rows),
        }
    except (RosterNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error exporting roster_id=%s", roster_id)
        raise RuntimeError("Failed to export roster data from the database.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
