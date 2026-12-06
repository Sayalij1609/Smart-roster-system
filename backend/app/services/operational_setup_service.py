from datetime import date
import logging
from typing import Any, Callable

from sqlalchemy import bindparam, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.master_data_service import (
    MasterDataConflictError,
    MasterDataNotFoundError,
    _execute_paginated_list,
    _format_created_at,
    _normalize_optional_text,
    _normalize_required_text,
    _normalize_status_text,
    _parse_optional_date,
    _translate_integrity_error,
    _validate_master_status,
    _validate_optional_status_filter,
    _validate_pagination,
    _validate_positive_id,
)

logger = logging.getLogger(__name__)


def _maybe_reconcile_unavailability(
    db: Session,
    *,
    employee_id: int,
    trigger_type: str,
    start_date: date | None = None,
    end_date: date | None = None,
    single_date: date | None = None,
    target_weekday: int | None = None,
    new_entry_status: str = "Leave",
    auto_regenerate: bool = True,
) -> dict[str, Any]:
    """Run Draft reconciliation and Published conflict notifications on unavailability updates."""
    from app.services.roster_enhancements_service import (
        reconcile_rosters_after_unavailability,
    )

    return reconcile_rosters_after_unavailability(
        db,
        employee_id=employee_id,
        trigger_type=trigger_type,
        start_date=start_date,
        end_date=end_date,
        single_date=single_date,
        target_weekday=target_weekday,
        new_entry_status=new_entry_status,
        auto_regenerate=auto_regenerate,
    )

WEEKDAY_NAMES: tuple[str, ...] = (
    "Sunday",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
)

VALID_AVAILABILITY_TYPE_MAP: dict[str, str] = {
    "available": "Available",
    "weekly off": "Weekly Off",
}

VALID_LEAVE_STATUS_MAP: dict[str, str] = {
    "pending": "Pending",
    "approved": "Approved",
    "rejected": "Rejected",
    "cancelled": "Cancelled",
}

VALID_COMP_OFF_STATUS_MAP: dict[str, str] = {
    "pending": "Pending",
    "approved": "Approved",
    "used": "Used",
    "rejected": "Rejected",
    "expired": "Expired",
}

_ACTIVE_LEAVE_STATUSES = ("Pending", "Approved")
_ACTIVE_COMP_OFF_CLAIM_STATUSES = ("Pending", "Approved", "Used")


def _translate_operational_integrity_error(
    exc: IntegrityError, default_conflict_msg: str
) -> Exception:
    orig = getattr(exc, "orig", None)
    pgcode = getattr(orig, "pgcode", None)
    diag = getattr(orig, "diag", None)
    constraint = getattr(diag, "constraint_name", None) or ""

    if pgcode == "23505":
        constraint_messages = {
            "holiday_calendars_calendar_name_key": "A holiday calendar with this calendar_name already exists.",
            "unique_calendar_holiday": "This calendar already has a holiday configured on that date.",
            "unique_rule_day": "Duplicate weekday configuration within the same process rule.",
        }
        if constraint in constraint_messages:
            return MasterDataConflictError(constraint_messages[constraint])

    return _translate_integrity_error(exc, default_conflict_msg)


def _run_tx_mutation(
    db: Session,
    *,
    conflict_msg: str,
    error_label: str,
    fn: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            result = fn()
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_operational_integrity_error(exc, conflict_msg) from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error while %s", error_label)
        raise RuntimeError(f"Failed while {error_label}.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def _parse_required_date(value: Any, field_name: str) -> date:
    parsed = _parse_optional_date(value, field_name)
    if parsed is None:
        raise ValueError(f"{field_name} is required.")
    return parsed


def _validate_date_range(
    start_val: date, end_val: date | None, start_name: str, end_name: str
) -> None:
    if end_val is not None and end_val < start_val:
        raise ValueError(f"{end_name} must be on or after {start_name}.")


def _validate_weekday(day_of_week: int) -> int:
    if not isinstance(day_of_week, int) or isinstance(day_of_week, bool):
        raise ValueError("day_of_week must be an integer between 0 (Sunday) and 6 (Saturday).")
    if day_of_week < 0 or day_of_week > 6:
        raise ValueError("day_of_week must be between 0 (Sunday) and 6 (Saturday).")
    return day_of_week


def _validate_enum_value(
    value: str | None,
    valid_map: dict[str, str],
    field_name: str,
    *,
    required: bool = True,
) -> str | None:
    if value is None:
        if required:
            allowed = ", ".join(valid_map.values())
            raise ValueError(f"{field_name} must be one of: {allowed}.")
        return None
    if not isinstance(value, str) or not value.strip():
        allowed = ", ".join(valid_map.values())
        raise ValueError(f"{field_name} must be one of: {allowed}.")
    canonical = valid_map.get(_normalize_status_text(value))
    if canonical is None:
        allowed = ", ".join(valid_map.values())
        raise ValueError(f"Invalid {field_name} '{value}'. Expected one of: {allowed}.")
    return canonical


def _format_iso_date(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _build_overlap_sql(
    eff_from: date,
    eff_to: date | None,
    *,
    from_col: str = "effective_from",
    to_col: str = "effective_to",
) -> tuple[str, dict[str, Any]]:
    clause = f"({to_col} IS NULL OR {to_col} >= :_ov_from)"
    params: dict[str, Any] = {"_ov_from": eff_from}
    if eff_to is not None:
        clause = f"{clause} AND {from_col} <= :_ov_to"
        params["_ov_to"] = eff_to
    return clause, params


def _ensure_employee_exists(db: Session, employee_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                "SELECT employee_id, employee_code, full_name, status "
                "FROM employees WHERE employee_id = :eid"
            ),
            {"eid": employee_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MasterDataNotFoundError(f"Employee with ID {employee_id} was not found.")
    return dict(row)


def _paginated_response(
    *,
    page: int,
    page_size: int,
    total_count: int,
    total_pages: int,
    items: list[dict[str, Any]],
    message: str,
) -> dict[str, Any]:
    return {
        "page": page,
        "page_size": page_size,
        "total_count": total_count,
        "total_pages": total_pages,
        "has_next": total_pages > 0 and page < total_pages,
        "has_previous": page > 1 and total_count > 0,
        "items": items,
        "message": message,
    }


def _validate_update_keys(updates: dict[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(updates.keys()) - allowed)
    if unknown:
        raise ValueError(f"Unsupported {label} update field(s): {', '.join(unknown)}.")
    if not updates:
        raise ValueError(f"At least one {label} field must be provided to update.")


# =============================================================================
# Part A: Employee Availability & Weekly Offs
# =============================================================================


def _serialize_availability(row: dict[str, Any]) -> dict[str, Any]:
    dow = int(row["day_of_week"])
    return {
        "availability_id": int(row["availability_id"]),
        "employee_id": int(row["employee_id"]),
        "employee_code": row.get("employee_code"),
        "employee_name": row.get("employee_name"),
        "employee_status": row.get("employee_status"),
        "day_of_week": dow,
        "weekday_name": WEEKDAY_NAMES[dow],
        "availability_type": row["availability_type"],
        "effective_from": _format_iso_date(row.get("effective_from")),
        "effective_to": _format_iso_date(row.get("effective_to")),
        "created_at": _format_created_at(row.get("created_at")),
    }


def _fetch_availability_row(db: Session, availability_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                """
                SELECT
                    ea.availability_id,
                    ea.employee_id,
                    e.employee_code,
                    e.full_name AS employee_name,
                    e.status AS employee_status,
                    ea.day_of_week,
                    ea.availability_type,
                    ea.effective_from,
                    ea.effective_to,
                    ea.created_at
                FROM employee_availability ea
                INNER JOIN employees e ON e.employee_id = ea.employee_id
                WHERE ea.availability_id = :aid
                """
            ),
            {"aid": availability_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MasterDataNotFoundError(
            f"Availability record with ID {availability_id} was not found."
        )
    return _serialize_availability(dict(row))


def _check_availability_overlap(
    db: Session,
    *,
    employee_id: int,
    day_of_week: int,
    effective_from: date,
    effective_to: date | None,
    exclude_id: int | None = None,
) -> None:
    overlap_sql, overlap_params = _build_overlap_sql(effective_from, effective_to)
    exclude_sql = " AND availability_id <> :exclude_id" if exclude_id is not None else ""
    params: dict[str, Any] = {
        "eid": employee_id,
        "dow": day_of_week,
        **overlap_params,
    }
    if exclude_id is not None:
        params["exclude_id"] = exclude_id

    dup = (
        db.execute(
            text(
                f"""
                SELECT availability_id, availability_type, effective_from, effective_to
                FROM employee_availability
                WHERE employee_id = :eid
                  AND day_of_week = :dow
                  AND {overlap_sql}
                  {exclude_sql}
                LIMIT 1
                """
            ),
            params,
        )
        .mappings()
        .first()
    )
    if dup is not None:
        end_label = dup["effective_to"].isoformat() if dup["effective_to"] else "Ongoing"
        raise MasterDataConflictError(
            f"Conflicting {WEEKDAY_NAMES[day_of_week]} availability record (ID {dup['availability_id']}, "
            f"{dup['availability_type']}, {dup['effective_from'].isoformat()} to {end_label}) already overlaps these dates."
        )


def list_employee_availability(
    db: Session,
    *,
    search: str | None = None,
    employee_id: int | None = None,
    day_of_week: int | None = None,
    availability_type: str | None = None,
    active_on: date | str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    page, page_size = _validate_pagination(page, page_size)

    clauses = ["1=1"]
    params: dict[str, Any] = {}

    if search and search.strip():
        clauses.append("(e.employee_code ILIKE :search OR e.full_name ILIKE :search)")
        params["search"] = f"%{search.strip()}%"
    if employee_id is not None:
        _validate_positive_id(employee_id, "employee_id")
        clauses.append("ea.employee_id = :employee_id")
        params["employee_id"] = employee_id
    if day_of_week is not None:
        _validate_weekday(day_of_week)
        clauses.append("ea.day_of_week = :day_of_week")
        params["day_of_week"] = day_of_week
    if availability_type is not None:
        canon_type = _validate_enum_value(
            availability_type, VALID_AVAILABILITY_TYPE_MAP, "availability_type"
        )
        clauses.append("LOWER(TRIM(ea.availability_type)) = LOWER(:availability_type)")
        params["availability_type"] = canon_type
    if active_on is not None:
        parsed_active = _parse_required_date(active_on, "active_on")
        clauses.append(
            "ea.effective_from <= :active_on AND (ea.effective_to IS NULL OR ea.effective_to >= :active_on)"
        )
        params["active_on"] = parsed_active

    where_sql = " AND ".join(clauses)
    count_sql = f"""
        SELECT COUNT(*)
        FROM employee_availability ea
        INNER JOIN employees e ON e.employee_id = ea.employee_id
        WHERE {where_sql}
    """
    rows_sql = f"""
        SELECT
            ea.availability_id,
            ea.employee_id,
            e.employee_code,
            e.full_name AS employee_name,
            e.status AS employee_status,
            ea.day_of_week,
            ea.availability_type,
            ea.effective_from,
            ea.effective_to,
            ea.created_at
        FROM employee_availability ea
        INNER JOIN employees e ON e.employee_id = ea.employee_id
        WHERE {where_sql}
        ORDER BY e.full_name ASC, ea.day_of_week ASC, ea.effective_from DESC, ea.availability_id DESC
        LIMIT :limit OFFSET :offset
    """
    total_count, rows, total_pages = _execute_paginated_list(
        db, count_sql=count_sql, rows_sql=rows_sql, params=params, page=page, page_size=page_size
    )
    items = [_serialize_availability(r) for r in rows]
    return _paginated_response(
        page=page,
        page_size=page_size,
        total_count=total_count,
        total_pages=total_pages,
        items=items,
        message=f"Found {total_count} availability record(s).",
    )


def get_employee_availability_by_id(db: Session, availability_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(availability_id, "availability_id")
    return _fetch_availability_row(db, availability_id)


def create_employee_availability(
    db: Session,
    *,
    employee_id: int,
    day_of_week: int,
    availability_type: str,
    effective_from: date | str,
    effective_to: date | str | None = None,
    auto_regenerate: bool = True,
) -> dict[str, Any]:
    _validate_positive_id(employee_id, "employee_id")
    clean_dow = _validate_weekday(day_of_week)
    clean_type = _validate_enum_value(
        availability_type, VALID_AVAILABILITY_TYPE_MAP, "availability_type"
    )
    clean_from = _parse_required_date(effective_from, "effective_from")
    clean_to = _parse_optional_date(effective_to, "effective_to")
    _validate_date_range(clean_from, clean_to, "effective_from", "effective_to")

    def _op() -> dict[str, Any]:
        _ensure_employee_exists(db, employee_id)
        _check_availability_overlap(
            db,
            employee_id=employee_id,
            day_of_week=clean_dow,
            effective_from=clean_from,
            effective_to=clean_to,
        )
        new_id = int(
            db.execute(
                text(
                    """
                    INSERT INTO employee_availability (
                        employee_id, day_of_week, availability_type, effective_from, effective_to
                    )
                    VALUES (:eid, :dow, :atype, :eff_from, :eff_to)
                    RETURNING availability_id
                    """
                ),
                {
                    "eid": employee_id,
                    "dow": clean_dow,
                    "atype": clean_type,
                    "eff_from": clean_from,
                    "eff_to": clean_to,
                },
            ).scalar_one()
        )
        res = _fetch_availability_row(db, new_id)
        if clean_type == "Weekly Off":
            res["auto_regeneration"] = _maybe_reconcile_unavailability(
                db,
                employee_id=employee_id,
                trigger_type="Weekly Off Rule",
                start_date=clean_from,
                end_date=clean_to,
                target_weekday=clean_dow,
                new_entry_status="Weekly Off",
                auto_regenerate=auto_regenerate,
            )
        else:
            res["auto_regeneration"] = None
        res["message"] = "Employee availability rule created successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Availability rule conflicts with an existing record.",
        error_label="creating employee availability",
        fn=_op,
    )


def setup_employee_weekly_availability(
    db: Session,
    *,
    employee_id: int,
    effective_from: date | str,
    effective_to: date | str | None = None,
    days: list[dict[str, Any]],
    auto_regenerate: bool = True,
) -> dict[str, Any]:
    _validate_positive_id(employee_id, "employee_id")
    clean_from = _parse_required_date(effective_from, "effective_from")
    clean_to = _parse_optional_date(effective_to, "effective_to")
    _validate_date_range(clean_from, clean_to, "effective_from", "effective_to")

    if not days:
        raise ValueError("At least one weekday entry is required for weekly setup.")

    seen_dows: set[int] = set()
    normalized_days: list[tuple[int, str]] = []
    for item in days:
        dow = _validate_weekday(item.get("day_of_week"))
        if dow in seen_dows:
            raise ValueError(f"Duplicate day_of_week {dow} ({WEEKDAY_NAMES[dow]}) in weekly setup.")
        seen_dows.add(dow)
        atype = _validate_enum_value(
            item.get("availability_type"), VALID_AVAILABILITY_TYPE_MAP, "availability_type"
        )
        normalized_days.append((dow, str(atype)))

    def _op() -> dict[str, Any]:
        emp = _ensure_employee_exists(db, employee_id)
        created_ids: list[int] = []
        for dow, atype in sorted(normalized_days, key=lambda x: x[0]):
            _check_availability_overlap(
                db,
                employee_id=employee_id,
                day_of_week=dow,
                effective_from=clean_from,
                effective_to=clean_to,
            )
            new_id = int(
                db.execute(
                    text(
                        """
                        INSERT INTO employee_availability (
                            employee_id, day_of_week, availability_type, effective_from, effective_to
                        )
                        VALUES (:eid, :dow, :atype, :eff_from, :eff_to)
                        RETURNING availability_id
                        """
                    ),
                    {
                        "eid": employee_id,
                        "dow": dow,
                        "atype": atype,
                        "eff_from": clean_from,
                        "eff_to": clean_to,
                    },
                ).scalar_one()
            )
            created_ids.append(new_id)

        rows = (
            db.execute(
                text(
                    """
                    SELECT
                        ea.availability_id,
                        ea.employee_id,
                        e.employee_code,
                        e.full_name AS employee_name,
                        e.status AS employee_status,
                        ea.day_of_week,
                        ea.availability_type,
                        ea.effective_from,
                        ea.effective_to,
                        ea.created_at
                    FROM employee_availability ea
                    INNER JOIN employees e ON e.employee_id = ea.employee_id
                    WHERE ea.availability_id IN :ids
                    ORDER BY ea.day_of_week ASC
                    """
                ).bindparams(bindparam("ids", expanding=True)),
                {"ids": created_ids},
            )
            .mappings()
            .all()
        )
        items = [_serialize_availability(dict(r)) for r in rows]
        replaced_all: list[dict[str, Any]] = []
        shortages_all: list[dict[str, Any]] = []
        alerts_all: list[dict[str, Any]] = []
        affected_total = 0
        for dow, atype in normalized_days:
            if atype == "Weekly Off":
                regen = _maybe_reconcile_unavailability(
                    db,
                    employee_id=employee_id,
                    trigger_type="Weekly Off Weekly Setup",
                    start_date=clean_from,
                    end_date=clean_to,
                    target_weekday=dow,
                    new_entry_status="Weekly Off",
                    auto_regenerate=auto_regenerate,
                )
                affected_total += int(regen.get("affected_draft_entries", 0))
                replaced_all.extend(regen.get("replaced_slots", []))
                shortages_all.extend(regen.get("unfilled_shortages", []))
                alerts_all.extend(regen.get("published_alerts", []))

        auto_regen_summary = (
            {
                "triggered": bool(replaced_all or shortages_all or alerts_all or affected_total),
                "trigger_type": "Weekly Off Weekly Setup",
                "affected_draft_entries": affected_total,
                "replaced_slots": replaced_all,
                "unfilled_shortages": shortages_all,
                "published_alerts": alerts_all,
                "message": (
                    f"Auto-reassigned {len(replaced_all)} Draft slot(s)"
                    if replaced_all
                    else "Weekly availability setup saved."
                ),
            }
            if (replaced_all or shortages_all or alerts_all or affected_total)
            else None
        )
        return {
            "employee_id": int(emp["employee_id"]),
            "employee_name": emp["full_name"],
            "created_count": len(items),
            "items": items,
            "auto_regeneration": auto_regen_summary,
            "message": f"Created {len(items)} weekly availability rule(s) for {emp['full_name']}.",
        }

    return _run_tx_mutation(
        db,
        conflict_msg="Weekly setup conflicts with existing availability records.",
        error_label="setting up weekly employee availability",
        fn=_op,
    )


def update_employee_availability(
    db: Session,
    availability_id: int,
    *,
    auto_regenerate: bool = True,
    **updates: Any,
) -> dict[str, Any]:
    _validate_positive_id(availability_id, "availability_id")
    allowed = {"employee_id", "day_of_week", "availability_type", "effective_from", "effective_to"}
    _validate_update_keys(updates, allowed, "availability")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT availability_id, employee_id, day_of_week, availability_type, "
                    "effective_from, effective_to "
                    "FROM employee_availability WHERE availability_id = :aid FOR UPDATE"
                ),
                {"aid": availability_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Availability record with ID {availability_id} was not found."
            )

        final_eid = (
            _validate_positive_id(updates["employee_id"], "employee_id")
            if "employee_id" in updates
            else int(existing["employee_id"])
        )
        final_dow = (
            _validate_weekday(updates["day_of_week"])
            if "day_of_week" in updates
            else int(existing["day_of_week"])
        )
        final_type = (
            _validate_enum_value(
                updates["availability_type"], VALID_AVAILABILITY_TYPE_MAP, "availability_type"
            )
            if "availability_type" in updates
            else existing["availability_type"]
        )
        final_from = (
            _parse_required_date(updates["effective_from"], "effective_from")
            if "effective_from" in updates
            else existing["effective_from"]
        )
        final_to = (
            _parse_optional_date(updates["effective_to"], "effective_to")
            if "effective_to" in updates
            else existing["effective_to"]
        )
        _validate_date_range(final_from, final_to, "effective_from", "effective_to")

        _ensure_employee_exists(db, final_eid)
        _check_availability_overlap(
            db,
            employee_id=final_eid,
            day_of_week=final_dow,
            effective_from=final_from,
            effective_to=final_to,
            exclude_id=availability_id,
        )

        db.execute(
            text(
                """
                UPDATE employee_availability
                SET employee_id = :eid,
                    day_of_week = :dow,
                    availability_type = :atype,
                    effective_from = :eff_from,
                    effective_to = :eff_to
                WHERE availability_id = :aid
                """
            ),
            {
                "aid": availability_id,
                "eid": final_eid,
                "dow": final_dow,
                "atype": final_type,
                "eff_from": final_from,
                "eff_to": final_to,
            },
        )
        res = _fetch_availability_row(db, availability_id)
        if final_type == "Weekly Off":
            res["auto_regeneration"] = _maybe_reconcile_unavailability(
                db,
                employee_id=final_eid,
                trigger_type="Weekly Off Availability Update",
                start_date=final_from,
                end_date=final_to,
                target_weekday=final_dow,
                new_entry_status="Weekly Off",
                auto_regenerate=auto_regenerate,
            )
        else:
            res["auto_regeneration"] = None
        res["message"] = "Employee availability rule updated successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Updated availability rule overlaps an existing record.",
        error_label="updating employee availability",
        fn=_op,
    )


def delete_employee_availability(db: Session, availability_id: int) -> dict[str, Any]:
    _validate_positive_id(availability_id, "availability_id")

    def _op() -> dict[str, Any]:
        deleted = db.execute(
            text(
                "DELETE FROM employee_availability WHERE availability_id = :aid RETURNING availability_id"
            ),
            {"aid": availability_id},
        ).first()
        if deleted is None:
            raise MasterDataNotFoundError(
                f"Availability record with ID {availability_id} was not found."
            )
        return {
            "availability_id": availability_id,
            "message": "Employee availability rule deleted successfully.",
        }

    return _run_tx_mutation(
        db,
        conflict_msg="Cannot delete availability record.",
        error_label="deleting employee availability",
        fn=_op,
    )


# =============================================================================
# Part B: Leave Management
# =============================================================================


def _serialize_leave(row: dict[str, Any]) -> dict[str, Any]:
    start_d = row["start_date"]
    end_d = row["end_date"]
    duration = (end_d - start_d).days + 1 if start_d is not None and end_d is not None else 0
    return {
        "leave_id": int(row["leave_id"]),
        "employee_id": int(row["employee_id"]),
        "employee_code": row.get("employee_code"),
        "employee_name": row.get("employee_name"),
        "employee_status": row.get("employee_status"),
        "start_date": _format_iso_date(start_d),
        "end_date": _format_iso_date(end_d),
        "days_count": duration,
        "leave_type": row["leave_type"],
        "reason": row.get("reason"),
        "status": row["status"],
        "approved_by": row.get("approved_by"),
        "created_at": _format_created_at(row.get("created_at")),
    }


def _fetch_leave_row(db: Session, leave_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                """
                SELECT
                    l.leave_id,
                    l.employee_id,
                    e.employee_code,
                    e.full_name AS employee_name,
                    e.status AS employee_status,
                    l.start_date,
                    l.end_date,
                    l.leave_type,
                    l.reason,
                    l.status,
                    l.approved_by,
                    l.created_at
                FROM leaves l
                INNER JOIN employees e ON e.employee_id = l.employee_id
                WHERE l.leave_id = :lid
                """
            ),
            {"lid": leave_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MasterDataNotFoundError(f"Leave request with ID {leave_id} was not found.")
    return _serialize_leave(dict(row))


def _check_leave_overlap(
    db: Session,
    *,
    employee_id: int,
    start_date: date,
    end_date: date,
    exclude_leave_id: int | None = None,
) -> None:
    exclude_sql = " AND leave_id <> :exclude_id" if exclude_leave_id is not None else ""
    params: dict[str, Any] = {
        "eid": employee_id,
        "start_date": start_date,
        "end_date": end_date,
    }
    if exclude_leave_id is not None:
        params["exclude_id"] = exclude_leave_id

    dup = (
        db.execute(
            text(
                f"""
                SELECT leave_id, leave_type, status, start_date, end_date
                FROM leaves
                WHERE employee_id = :eid
                  AND LOWER(TRIM(COALESCE(status, ''))) IN ('pending', 'approved')
                  AND start_date <= :end_date
                  AND end_date >= :start_date
                  {exclude_sql}
                LIMIT 1
                """
            ),
            params,
        )
        .mappings()
        .first()
    )
    if dup is not None:
        raise MasterDataConflictError(
            f"Employee already has a {dup['status']} {dup['leave_type']} leave "
            f"(ID {dup['leave_id']}: {dup['start_date'].isoformat()} to {dup['end_date'].isoformat()}) "
            "overlapping these dates."
        )


def list_leaves(
    db: Session,
    *,
    search: str | None = None,
    employee_id: int | None = None,
    status: str | None = None,
    leave_type: str | None = None,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    page, page_size = _validate_pagination(page, page_size)

    clauses = ["1=1"]
    params: dict[str, Any] = {}

    if search and search.strip():
        clauses.append(
            "(e.employee_code ILIKE :search OR e.full_name ILIKE :search "
            "OR l.leave_type ILIKE :search OR COALESCE(l.reason, '') ILIKE :search)"
        )
        params["search"] = f"%{search.strip()}%"
    if employee_id is not None:
        _validate_positive_id(employee_id, "employee_id")
        clauses.append("l.employee_id = :employee_id")
        params["employee_id"] = employee_id
    if status is not None:
        canon_status = _validate_enum_value(status, VALID_LEAVE_STATUS_MAP, "status")
        clauses.append("LOWER(TRIM(COALESCE(l.status, ''))) = LOWER(:status)")
        params["status"] = canon_status
    if leave_type and leave_type.strip():
        clauses.append("LOWER(TRIM(l.leave_type)) = LOWER(:leave_type)")
        params["leave_type"] = leave_type.strip()

    parsed_start = _parse_optional_date(start_date, "start_date")
    parsed_end = _parse_optional_date(end_date, "end_date")
    if parsed_start is not None and parsed_end is not None and parsed_end < parsed_start:
        raise ValueError("end_date filter must be on or after start_date filter.")
    if parsed_start is not None:
        clauses.append("l.end_date >= :filter_start")
        params["filter_start"] = parsed_start
    if parsed_end is not None:
        clauses.append("l.start_date <= :filter_end")
        params["filter_end"] = parsed_end

    where_sql = " AND ".join(clauses)
    count_sql = f"""
        SELECT COUNT(*)
        FROM leaves l
        INNER JOIN employees e ON e.employee_id = l.employee_id
        WHERE {where_sql}
    """
    rows_sql = f"""
        SELECT
            l.leave_id,
            l.employee_id,
            e.employee_code,
            e.full_name AS employee_name,
            e.status AS employee_status,
            l.start_date,
            l.end_date,
            l.leave_type,
            l.reason,
            l.status,
            l.approved_by,
            l.created_at
        FROM leaves l
        INNER JOIN employees e ON e.employee_id = l.employee_id
        WHERE {where_sql}
        ORDER BY l.start_date DESC, l.leave_id DESC
        LIMIT :limit OFFSET :offset
    """
    total_count, rows, total_pages = _execute_paginated_list(
        db, count_sql=count_sql, rows_sql=rows_sql, params=params, page=page, page_size=page_size
    )
    items = [_serialize_leave(r) for r in rows]
    return _paginated_response(
        page=page,
        page_size=page_size,
        total_count=total_count,
        total_pages=total_pages,
        items=items,
        message=f"Found {total_count} leave record(s).",
    )


def get_leave_by_id(db: Session, leave_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(leave_id, "leave_id")
    return _fetch_leave_row(db, leave_id)


def create_leave(
    db: Session,
    *,
    employee_id: int,
    start_date: date | str,
    end_date: date | str,
    leave_type: str,
    reason: str | None = None,
    status: str | None = "Pending",
    approved_by: str | None = None,
    auto_regenerate: bool = True,
) -> dict[str, Any]:
    _validate_positive_id(employee_id, "employee_id")
    clean_start = _parse_required_date(start_date, "start_date")
    clean_end = _parse_required_date(end_date, "end_date")
    _validate_date_range(clean_start, clean_end, "start_date", "end_date")
    clean_type = _normalize_required_text(leave_type, "leave_type", 30)
    clean_reason = _normalize_optional_text(reason, "reason")
    clean_status = (
        "Pending"
        if status is None
        else _validate_enum_value(status, VALID_LEAVE_STATUS_MAP, "status")
    )
    clean_approved_by = _normalize_optional_text(approved_by, "approved_by", 100)

    def _op() -> dict[str, Any]:
        _ensure_employee_exists(db, employee_id)
        if clean_status in _ACTIVE_LEAVE_STATUSES:
            _check_leave_overlap(
                db,
                employee_id=employee_id,
                start_date=clean_start,
                end_date=clean_end,
            )
        new_id = int(
            db.execute(
                text(
                    """
                    INSERT INTO leaves (
                        employee_id, start_date, end_date, leave_type, reason, status, approved_by
                    )
                    VALUES (:eid, :sdate, :edate, :ltype, :reason, :status, :approved_by)
                    RETURNING leave_id
                    """
                ),
                {
                    "eid": employee_id,
                    "sdate": clean_start,
                    "edate": clean_end,
                    "ltype": clean_type,
                    "reason": clean_reason,
                    "status": clean_status,
                    "approved_by": clean_approved_by,
                },
            ).scalar_one()
        )
        res = _fetch_leave_row(db, new_id)
        if clean_status == "Approved":
            res["auto_regeneration"] = _maybe_reconcile_unavailability(
                db,
                employee_id=employee_id,
                trigger_type="Approved Leave",
                start_date=clean_start,
                end_date=clean_end,
                new_entry_status="Leave",
                auto_regenerate=auto_regenerate,
            )
        else:
            res["auto_regeneration"] = None
        res["message"] = "Leave request created successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Leave request conflicts with an existing leave.",
        error_label="creating leave request",
        fn=_op,
    )


def update_leave(
    db: Session,
    leave_id: int,
    *,
    auto_regenerate: bool = True,
    **updates: Any,
) -> dict[str, Any]:
    _validate_positive_id(leave_id, "leave_id")
    allowed = {
        "employee_id",
        "start_date",
        "end_date",
        "leave_type",
        "reason",
        "status",
        "approved_by",
    }
    _validate_update_keys(updates, allowed, "leave")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT leave_id, employee_id, start_date, end_date, leave_type, reason, "
                    "status, approved_by FROM leaves WHERE leave_id = :lid FOR UPDATE"
                ),
                {"lid": leave_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(f"Leave request with ID {leave_id} was not found.")

        final_eid = (
            _validate_positive_id(updates["employee_id"], "employee_id")
            if "employee_id" in updates
            else int(existing["employee_id"])
        )
        final_start = (
            _parse_required_date(updates["start_date"], "start_date")
            if "start_date" in updates
            else existing["start_date"]
        )
        final_end = (
            _parse_required_date(updates["end_date"], "end_date")
            if "end_date" in updates
            else existing["end_date"]
        )
        _validate_date_range(final_start, final_end, "start_date", "end_date")
        final_type = (
            _normalize_required_text(updates["leave_type"], "leave_type", 30)
            if "leave_type" in updates
            else existing["leave_type"]
        )
        final_reason = (
            _normalize_optional_text(updates["reason"], "reason")
            if "reason" in updates
            else existing["reason"]
        )
        final_status = (
            _validate_enum_value(updates["status"], VALID_LEAVE_STATUS_MAP, "status")
            if "status" in updates
            else existing["status"]
        )
        final_approved_by = (
            _normalize_optional_text(updates["approved_by"], "approved_by", 100)
            if "approved_by" in updates
            else existing["approved_by"]
        )

        _ensure_employee_exists(db, final_eid)
        if final_status in _ACTIVE_LEAVE_STATUSES:
            _check_leave_overlap(
                db,
                employee_id=final_eid,
                start_date=final_start,
                end_date=final_end,
                exclude_leave_id=leave_id,
            )

        db.execute(
            text(
                """
                UPDATE leaves
                SET employee_id = :eid,
                    start_date = :sdate,
                    end_date = :edate,
                    leave_type = :ltype,
                    reason = :reason,
                    status = :status,
                    approved_by = :approved_by
                WHERE leave_id = :lid
                """
            ),
            {
                "lid": leave_id,
                "eid": final_eid,
                "sdate": final_start,
                "edate": final_end,
                "ltype": final_type,
                "reason": final_reason,
                "status": final_status,
                "approved_by": final_approved_by,
            },
        )
        res = _fetch_leave_row(db, leave_id)
        if final_status == "Approved":
            res["auto_regeneration"] = _maybe_reconcile_unavailability(
                db,
                employee_id=final_eid,
                trigger_type="Approved Leave",
                start_date=final_start,
                end_date=final_end,
                new_entry_status="Leave",
                auto_regenerate=auto_regenerate,
            )
        else:
            res["auto_regeneration"] = None
        res["message"] = "Leave request updated successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Updated leave request overlaps another active leave.",
        error_label="updating leave request",
        fn=_op,
    )


def delete_leave(db: Session, leave_id: int) -> dict[str, Any]:
    _validate_positive_id(leave_id, "leave_id")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text("SELECT leave_id, status FROM leaves WHERE leave_id = :lid FOR UPDATE"),
                {"lid": leave_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(f"Leave request with ID {leave_id} was not found.")
        if _normalize_status_text(existing["status"]) == "approved":
            raise MasterDataConflictError(
                "Cannot delete an Approved leave directly. Cancel or reject it instead so schedule history remains consistent."
            )
        db.execute(text("DELETE FROM leaves WHERE leave_id = :lid"), {"lid": leave_id})
        return {"leave_id": leave_id, "message": "Leave request deleted successfully."}

    return _run_tx_mutation(
        db,
        conflict_msg="Cannot delete leave request.",
        error_label="deleting leave request",
        fn=_op,
    )


# =============================================================================
# Part C: Comp-Off Management
# =============================================================================


def _serialize_comp_off(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "comp_off_id": int(row["comp_off_id"]),
        "employee_id": int(row["employee_id"]),
        "employee_code": row.get("employee_code"),
        "employee_name": row.get("employee_name"),
        "employee_status": row.get("employee_status"),
        "earned_date": _format_iso_date(row.get("earned_date")),
        "off_date": _format_iso_date(row.get("off_date")),
        "status": row["status"],
        "approved_by": row.get("approved_by"),
        "created_at": _format_created_at(row.get("created_at")),
    }


def _fetch_comp_off_row(db: Session, comp_off_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                """
                SELECT
                    c.comp_off_id,
                    c.employee_id,
                    e.employee_code,
                    e.full_name AS employee_name,
                    e.status AS employee_status,
                    c.earned_date,
                    c.off_date,
                    c.status,
                    c.approved_by,
                    c.created_at
                FROM comp_offs c
                INNER JOIN employees e ON e.employee_id = c.employee_id
                WHERE c.comp_off_id = :cid
                """
            ),
            {"cid": comp_off_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MasterDataNotFoundError(f"Comp-off record with ID {comp_off_id} was not found.")
    return _serialize_comp_off(dict(row))


def _check_comp_off_conflicts(
    db: Session,
    *,
    employee_id: int,
    earned_date: date,
    off_date: date | None,
    exclude_comp_off_id: int | None = None,
) -> None:
    exclude_sql = " AND comp_off_id <> :exclude_id" if exclude_comp_off_id is not None else ""
    params: dict[str, Any] = {"eid": employee_id, "edate": earned_date}
    if exclude_comp_off_id is not None:
        params["exclude_id"] = exclude_comp_off_id

    dup_earned = (
        db.execute(
            text(
                f"""
                SELECT comp_off_id, status
                FROM comp_offs
                WHERE employee_id = :eid
                  AND earned_date = :edate
                  AND LOWER(TRIM(COALESCE(status, ''))) IN ('pending', 'approved', 'used')
                  {exclude_sql}
                LIMIT 1
                """
            ),
            params,
        )
        .mappings()
        .first()
    )
    if dup_earned is not None:
        raise MasterDataConflictError(
            f"Employee already has an active {dup_earned['status']} comp-off claim "
            f"(ID {dup_earned['comp_off_id']}) for earned date {earned_date.isoformat()}."
        )

    if off_date is not None:
        off_params: dict[str, Any] = {"eid": employee_id, "odate": off_date}
        if exclude_comp_off_id is not None:
            off_params["exclude_id"] = exclude_comp_off_id
        dup_off = (
            db.execute(
                text(
                    f"""
                    SELECT comp_off_id, status
                    FROM comp_offs
                    WHERE employee_id = :eid
                      AND off_date = :odate
                      AND LOWER(TRIM(COALESCE(status, ''))) IN ('pending', 'approved', 'used')
                      {exclude_sql}
                    LIMIT 1
                    """
                ),
                off_params,
            )
            .mappings()
            .first()
        )
        if dup_off is not None:
            raise MasterDataConflictError(
                f"Employee already has a {dup_off['status']} comp-off scheduled on "
                f"off_date {off_date.isoformat()} (ID {dup_off['comp_off_id']})."
            )


def list_comp_offs(
    db: Session,
    *,
    search: str | None = None,
    employee_id: int | None = None,
    status: str | None = None,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    page, page_size = _validate_pagination(page, page_size)

    clauses = ["1=1"]
    params: dict[str, Any] = {}

    if search and search.strip():
        clauses.append(
            "(e.employee_code ILIKE :search OR e.full_name ILIKE :search "
            "OR COALESCE(c.approved_by, '') ILIKE :search)"
        )
        params["search"] = f"%{search.strip()}%"
    if employee_id is not None:
        _validate_positive_id(employee_id, "employee_id")
        clauses.append("c.employee_id = :employee_id")
        params["employee_id"] = employee_id
    if status is not None:
        canon_status = _validate_enum_value(status, VALID_COMP_OFF_STATUS_MAP, "status")
        clauses.append("LOWER(TRIM(COALESCE(c.status, ''))) = LOWER(:status)")
        params["status"] = canon_status

    parsed_start = _parse_optional_date(start_date, "start_date")
    parsed_end = _parse_optional_date(end_date, "end_date")
    if parsed_start is not None and parsed_end is not None and parsed_end < parsed_start:
        raise ValueError("end_date filter must be on or after start_date filter.")
    if parsed_start is not None or parsed_end is not None:
        earned_parts = ["1=1"]
        off_parts = ["c.off_date IS NOT NULL"]
        if parsed_start is not None:
            earned_parts.append("c.earned_date >= :filter_start")
            off_parts.append("c.off_date >= :filter_start")
            params["filter_start"] = parsed_start
        if parsed_end is not None:
            earned_parts.append("c.earned_date <= :filter_end")
            off_parts.append("c.off_date <= :filter_end")
            params["filter_end"] = parsed_end
        clauses.append(f"(({' AND '.join(earned_parts)}) OR ({' AND '.join(off_parts)}))")

    where_sql = " AND ".join(clauses)
    count_sql = f"""
        SELECT COUNT(*)
        FROM comp_offs c
        INNER JOIN employees e ON e.employee_id = c.employee_id
        WHERE {where_sql}
    """
    rows_sql = f"""
        SELECT
            c.comp_off_id,
            c.employee_id,
            e.employee_code,
            e.full_name AS employee_name,
            e.status AS employee_status,
            c.earned_date,
            c.off_date,
            c.status,
            c.approved_by,
            c.created_at
        FROM comp_offs c
        INNER JOIN employees e ON e.employee_id = c.employee_id
        WHERE {where_sql}
        ORDER BY COALESCE(c.off_date, c.earned_date) DESC, c.comp_off_id DESC
        LIMIT :limit OFFSET :offset
    """
    total_count, rows, total_pages = _execute_paginated_list(
        db, count_sql=count_sql, rows_sql=rows_sql, params=params, page=page, page_size=page_size
    )
    items = [_serialize_comp_off(r) for r in rows]
    return _paginated_response(
        page=page,
        page_size=page_size,
        total_count=total_count,
        total_pages=total_pages,
        items=items,
        message=f"Found {total_count} comp-off record(s).",
    )


def get_comp_off_by_id(db: Session, comp_off_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(comp_off_id, "comp_off_id")
    return _fetch_comp_off_row(db, comp_off_id)


def create_comp_off(
    db: Session,
    *,
    employee_id: int,
    earned_date: date | str,
    off_date: date | str | None = None,
    status: str | None = "Pending",
    approved_by: str | None = None,
    auto_regenerate: bool = True,
) -> dict[str, Any]:
    _validate_positive_id(employee_id, "employee_id")
    clean_earned = _parse_required_date(earned_date, "earned_date")
    clean_off = _parse_optional_date(off_date, "off_date")
    _validate_date_range(clean_earned, clean_off, "earned_date", "off_date")
    clean_status = (
        "Pending"
        if status is None
        else _validate_enum_value(status, VALID_COMP_OFF_STATUS_MAP, "status")
    )
    clean_approved_by = _normalize_optional_text(approved_by, "approved_by", 100)

    def _op() -> dict[str, Any]:
        _ensure_employee_exists(db, employee_id)
        if clean_status in _ACTIVE_COMP_OFF_CLAIM_STATUSES:
            _check_comp_off_conflicts(
                db,
                employee_id=employee_id,
                earned_date=clean_earned,
                off_date=clean_off,
            )
        new_id = int(
            db.execute(
                text(
                    """
                    INSERT INTO comp_offs (
                        employee_id, earned_date, off_date, status, approved_by
                    )
                    VALUES (:eid, :edate, :odate, :status, :approved_by)
                    RETURNING comp_off_id
                    """
                ),
                {
                    "eid": employee_id,
                    "edate": clean_earned,
                    "odate": clean_off,
                    "status": clean_status,
                    "approved_by": clean_approved_by,
                },
            ).scalar_one()
        )
        res = _fetch_comp_off_row(db, new_id)
        if clean_status == "Approved" and clean_off is not None:
            res["auto_regeneration"] = _maybe_reconcile_unavailability(
                db,
                employee_id=employee_id,
                trigger_type="Approved Comp-Off",
                single_date=clean_off,
                new_entry_status="Comp-Off",
                auto_regenerate=auto_regenerate,
            )
        else:
            res["auto_regeneration"] = None
        res["message"] = "Comp-off record created successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Comp-off conflicts with an existing record.",
        error_label="creating comp-off record",
        fn=_op,
    )


def update_comp_off(
    db: Session,
    comp_off_id: int,
    *,
    auto_regenerate: bool = True,
    **updates: Any,
) -> dict[str, Any]:
    _validate_positive_id(comp_off_id, "comp_off_id")
    allowed = {"employee_id", "earned_date", "off_date", "status", "approved_by"}
    _validate_update_keys(updates, allowed, "comp-off")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT comp_off_id, employee_id, earned_date, off_date, status, approved_by "
                    "FROM comp_offs WHERE comp_off_id = :cid FOR UPDATE"
                ),
                {"cid": comp_off_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Comp-off record with ID {comp_off_id} was not found."
            )

        final_eid = (
            _validate_positive_id(updates["employee_id"], "employee_id")
            if "employee_id" in updates
            else int(existing["employee_id"])
        )
        final_earned = (
            _parse_required_date(updates["earned_date"], "earned_date")
            if "earned_date" in updates
            else existing["earned_date"]
        )
        final_off = (
            _parse_optional_date(updates["off_date"], "off_date")
            if "off_date" in updates
            else existing["off_date"]
        )
        _validate_date_range(final_earned, final_off, "earned_date", "off_date")
        final_status = (
            _validate_enum_value(updates["status"], VALID_COMP_OFF_STATUS_MAP, "status")
            if "status" in updates
            else existing["status"]
        )
        final_approved_by = (
            _normalize_optional_text(updates["approved_by"], "approved_by", 100)
            if "approved_by" in updates
            else existing["approved_by"]
        )

        _ensure_employee_exists(db, final_eid)
        if final_status in _ACTIVE_COMP_OFF_CLAIM_STATUSES:
            _check_comp_off_conflicts(
                db,
                employee_id=final_eid,
                earned_date=final_earned,
                off_date=final_off,
                exclude_comp_off_id=comp_off_id,
            )

        db.execute(
            text(
                """
                UPDATE comp_offs
                SET employee_id = :eid,
                    earned_date = :edate,
                    off_date = :odate,
                    status = :status,
                    approved_by = :approved_by
                WHERE comp_off_id = :cid
                """
            ),
            {
                "cid": comp_off_id,
                "eid": final_eid,
                "edate": final_earned,
                "odate": final_off,
                "status": final_status,
                "approved_by": final_approved_by,
            },
        )
        res = _fetch_comp_off_row(db, comp_off_id)
        if final_status == "Approved" and final_off is not None:
            res["auto_regeneration"] = _maybe_reconcile_unavailability(
                db,
                employee_id=final_eid,
                trigger_type="Approved Comp-Off",
                single_date=final_off,
                new_entry_status="Comp-Off",
                auto_regenerate=auto_regenerate,
            )
        else:
            res["auto_regeneration"] = None
        res["message"] = "Comp-off record updated successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Updated comp-off conflicts with an existing record.",
        error_label="updating comp-off record",
        fn=_op,
    )


def delete_comp_off(db: Session, comp_off_id: int) -> dict[str, Any]:
    _validate_positive_id(comp_off_id, "comp_off_id")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT comp_off_id, status FROM comp_offs WHERE comp_off_id = :cid FOR UPDATE"
                ),
                {"cid": comp_off_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Comp-off record with ID {comp_off_id} was not found."
            )
        if _normalize_status_text(existing["status"]) in ("approved", "used"):
            raise MasterDataConflictError(
                "Cannot delete an Approved or Used comp-off record directly. "
                "Mark it as Rejected or Expired instead."
            )
        db.execute(text("DELETE FROM comp_offs WHERE comp_off_id = :cid"), {"cid": comp_off_id})
        return {
            "comp_off_id": comp_off_id,
            "message": "Comp-off record deleted successfully.",
        }

    return _run_tx_mutation(
        db,
        conflict_msg="Cannot delete comp-off record.",
        error_label="deleting comp-off record",
        fn=_op,
    )


# =============================================================================
# Part D: Holiday Calendars, Public Holidays, and Brand Assignments
# =============================================================================


def _batch_calendar_brand_links(
    db: Session, calendar_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    if not calendar_ids:
        return {}
    rows = (
        db.execute(
            text(
                """
                SELECT
                    hcb.id,
                    hcb.calendar_id,
                    hcb.brand_id,
                    b.brand_code,
                    b.brand_name,
                    b.status AS brand_status,
                    hcb.effective_from,
                    hcb.effective_to
                FROM holiday_calendar_brands hcb
                INNER JOIN brands b ON b.brand_id = hcb.brand_id
                WHERE hcb.calendar_id IN :cids
                ORDER BY b.brand_name ASC, hcb.effective_from DESC, hcb.id DESC
                """
            ).bindparams(bindparam("cids", expanding=True)),
            {"cids": list(set(calendar_ids))},
        )
        .mappings()
        .all()
    )
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        cid = int(row["calendar_id"])
        grouped.setdefault(cid, []).append(
            {
                "id": int(row["id"]),
                "brand_id": int(row["brand_id"]),
                "brand_code": row["brand_code"],
                "brand_name": row["brand_name"],
                "brand_status": row["brand_status"],
                "effective_from": _format_iso_date(row.get("effective_from")),
                "effective_to": _format_iso_date(row.get("effective_to")),
            }
        )
    return grouped


def _serialize_holiday_calendar(
    row: dict[str, Any], assigned_brands: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "calendar_id": int(row["calendar_id"]),
        "calendar_name": row["calendar_name"],
        "description": row.get("description"),
        "status": row["status"],
        "created_at": _format_created_at(row.get("created_at")),
        "holiday_count": int(row.get("holiday_count") or 0),
        "brand_assignment_count": len(assigned_brands),
        "assigned_brands": assigned_brands,
    }


def _fetch_holiday_calendar_row(db: Session, calendar_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                """
                SELECT
                    hc.calendar_id,
                    hc.calendar_name,
                    hc.description,
                    COALESCE(hc.status, 'Active') AS status,
                    hc.created_at,
                    (SELECT COUNT(*) FROM public_holidays ph WHERE ph.calendar_id = hc.calendar_id) AS holiday_count
                FROM holiday_calendars hc
                WHERE hc.calendar_id = :cid
                """
            ),
            {"cid": calendar_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MasterDataNotFoundError(
            f"Holiday calendar with ID {calendar_id} was not found."
        )
    brands_map = _batch_calendar_brand_links(db, [calendar_id])
    return _serialize_holiday_calendar(dict(row), brands_map.get(calendar_id, []))


def list_holiday_calendars(
    db: Session,
    *,
    search: str | None = None,
    status: str | None = None,
    brand_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    page, page_size = _validate_pagination(page, page_size)

    clauses = ["1=1"]
    params: dict[str, Any] = {}

    if search and search.strip():
        clauses.append("(hc.calendar_name ILIKE :search OR COALESCE(hc.description, '') ILIKE :search)")
        params["search"] = f"%{search.strip()}%"
    clean_status = _validate_optional_status_filter(status)
    if clean_status is not None:
        clauses.append("LOWER(TRIM(COALESCE(hc.status, 'Active'))) = LOWER(:status)")
        params["status"] = clean_status
    if brand_id is not None:
        _validate_positive_id(brand_id, "brand_id")
        clauses.append(
            "EXISTS (SELECT 1 FROM holiday_calendar_brands hcb "
            "WHERE hcb.calendar_id = hc.calendar_id AND hcb.brand_id = :brand_id)"
        )
        params["brand_id"] = brand_id

    where_sql = " AND ".join(clauses)
    count_sql = f"SELECT COUNT(*) FROM holiday_calendars hc WHERE {where_sql}"
    rows_sql = f"""
        SELECT
            hc.calendar_id,
            hc.calendar_name,
            hc.description,
            COALESCE(hc.status, 'Active') AS status,
            hc.created_at,
            COALESCE(hc_cnt.cnt, 0) AS holiday_count
        FROM holiday_calendars hc
        LEFT JOIN (
            SELECT calendar_id, COUNT(*) AS cnt
            FROM public_holidays
            GROUP BY calendar_id
        ) hc_cnt ON hc_cnt.calendar_id = hc.calendar_id
        WHERE {where_sql}
        ORDER BY hc.calendar_name ASC, hc.calendar_id ASC
        LIMIT :limit OFFSET :offset
    """
    total_count, rows, total_pages = _execute_paginated_list(
        db, count_sql=count_sql, rows_sql=rows_sql, params=params, page=page, page_size=page_size
    )
    brands_map = _batch_calendar_brand_links(db, [int(r["calendar_id"]) for r in rows])
    items = [
        _serialize_holiday_calendar(r, brands_map.get(int(r["calendar_id"]), []))
        for r in rows
    ]
    return _paginated_response(
        page=page,
        page_size=page_size,
        total_count=total_count,
        total_pages=total_pages,
        items=items,
        message=f"Found {total_count} holiday calendar(s).",
    )


def get_holiday_calendar_by_id(db: Session, calendar_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(calendar_id, "calendar_id")
    cal = _fetch_holiday_calendar_row(db, calendar_id)
    holiday_rows = (
        db.execute(
            text(
                """
                SELECT holiday_id, calendar_id, holiday_name, holiday_date, description, created_at
                FROM public_holidays
                WHERE calendar_id = :cid
                ORDER BY holiday_date ASC, holiday_id ASC
                """
            ),
            {"cid": calendar_id},
        )
        .mappings()
        .all()
    )
    cal["holidays"] = [
        {
            "holiday_id": int(r["holiday_id"]),
            "calendar_id": int(r["calendar_id"]),
            "holiday_name": r["holiday_name"],
            "holiday_date": _format_iso_date(r.get("holiday_date")),
            "description": r.get("description"),
            "created_at": _format_created_at(r.get("created_at")),
        }
        for r in holiday_rows
    ]
    return cal


def create_holiday_calendar(
    db: Session,
    *,
    calendar_name: str,
    description: str | None = None,
    status: str | None = "Active",
) -> dict[str, Any]:
    clean_name = _normalize_required_text(calendar_name, "calendar_name", 100)
    clean_desc = _normalize_optional_text(description, "description")
    clean_status = _validate_master_status(status, default="Active")

    def _op() -> dict[str, Any]:
        dup = db.execute(
            text(
                "SELECT calendar_id FROM holiday_calendars "
                "WHERE LOWER(TRIM(calendar_name)) = LOWER(:n) LIMIT 1"
            ),
            {"n": clean_name},
        ).first()
        if dup is not None:
            raise MasterDataConflictError(
                f"Holiday calendar name '{clean_name}' already exists."
            )

        new_id = int(
            db.execute(
                text(
                    """
                    INSERT INTO holiday_calendars (calendar_name, description, status)
                    VALUES (:name, :desc, :status)
                    RETURNING calendar_id
                    """
                ),
                {"name": clean_name, "desc": clean_desc, "status": clean_status},
            ).scalar_one()
        )
        res = _fetch_holiday_calendar_row(db, new_id)
        res["message"] = "Holiday calendar created successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg=f"Holiday calendar '{clean_name}' already exists.",
        error_label="creating holiday calendar",
        fn=_op,
    )


def update_holiday_calendar(db: Session, calendar_id: int, **updates: Any) -> dict[str, Any]:
    _validate_positive_id(calendar_id, "calendar_id")
    allowed = {"calendar_name", "description", "status"}
    _validate_update_keys(updates, allowed, "holiday calendar")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT calendar_id, calendar_name, description, status "
                    "FROM holiday_calendars WHERE calendar_id = :cid FOR UPDATE"
                ),
                {"cid": calendar_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Holiday calendar with ID {calendar_id} was not found."
            )

        final_name = (
            _normalize_required_text(updates["calendar_name"], "calendar_name", 100)
            if "calendar_name" in updates
            else existing["calendar_name"]
        )
        final_desc = (
            _normalize_optional_text(updates["description"], "description")
            if "description" in updates
            else existing["description"]
        )
        final_status = (
            _validate_master_status(updates["status"])
            if "status" in updates
            else existing["status"]
        )

        dup = db.execute(
            text(
                "SELECT calendar_id FROM holiday_calendars "
                "WHERE LOWER(TRIM(calendar_name)) = LOWER(:n) AND calendar_id <> :cid LIMIT 1"
            ),
            {"n": final_name, "cid": calendar_id},
        ).first()
        if dup is not None:
            raise MasterDataConflictError(
                f"Holiday calendar name '{final_name}' already exists."
            )

        db.execute(
            text(
                """
                UPDATE holiday_calendars
                SET calendar_name = :name,
                    description = :desc,
                    status = :status
                WHERE calendar_id = :cid
                """
            ),
            {
                "cid": calendar_id,
                "name": final_name,
                "desc": final_desc,
                "status": final_status,
            },
        )
        res = _fetch_holiday_calendar_row(db, calendar_id)
        res["message"] = "Holiday calendar updated successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Holiday calendar name already exists.",
        error_label="updating holiday calendar",
        fn=_op,
    )


def delete_holiday_calendar(db: Session, calendar_id: int) -> dict[str, Any]:
    _validate_positive_id(calendar_id, "calendar_id")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT calendar_id, calendar_name FROM holiday_calendars "
                    "WHERE calendar_id = :cid FOR UPDATE"
                ),
                {"cid": calendar_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Holiday calendar with ID {calendar_id} was not found."
            )

        holiday_refs = int(
            db.execute(
                text("SELECT COUNT(*) FROM public_holidays WHERE calendar_id = :cid"),
                {"cid": calendar_id},
            ).scalar_one()
        )
        brand_refs = int(
            db.execute(
                text("SELECT COUNT(*) FROM holiday_calendar_brands WHERE calendar_id = :cid"),
                {"cid": calendar_id},
            ).scalar_one()
        )
        if holiday_refs + brand_refs > 0:
            raise MasterDataConflictError(
                f"Cannot delete holiday calendar '{existing['calendar_name']}' because dependent records exist "
                f"(holidays={holiday_refs}, brand_assignments={brand_refs}). Set status to 'Inactive' instead."
            )

        db.execute(
            text("DELETE FROM holiday_calendars WHERE calendar_id = :cid"),
            {"cid": calendar_id},
        )
        return {
            "calendar_id": calendar_id,
            "message": "Holiday calendar deleted successfully.",
        }

    return _run_tx_mutation(
        db,
        conflict_msg="Cannot delete referenced holiday calendar.",
        error_label="deleting holiday calendar",
        fn=_op,
    )


def _serialize_public_holiday(
    row: dict[str, Any], assigned_brands: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "holiday_id": int(row["holiday_id"]),
        "calendar_id": int(row["calendar_id"]),
        "calendar_name": row.get("calendar_name"),
        "calendar_status": row.get("calendar_status"),
        "holiday_name": row["holiday_name"],
        "holiday_date": _format_iso_date(row.get("holiday_date")),
        "description": row.get("description"),
        "created_at": _format_created_at(row.get("created_at")),
        "assigned_brands": assigned_brands,
    }


def _fetch_public_holiday_row(db: Session, holiday_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                """
                SELECT
                    ph.holiday_id,
                    ph.calendar_id,
                    hc.calendar_name,
                    COALESCE(hc.status, 'Active') AS calendar_status,
                    ph.holiday_name,
                    ph.holiday_date,
                    ph.description,
                    ph.created_at
                FROM public_holidays ph
                INNER JOIN holiday_calendars hc ON hc.calendar_id = ph.calendar_id
                WHERE ph.holiday_id = :hid
                """
            ),
            {"hid": holiday_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MasterDataNotFoundError(f"Public holiday with ID {holiday_id} was not found.")
    brands_map = _batch_calendar_brand_links(db, [int(row["calendar_id"])])
    return _serialize_public_holiday(
        dict(row), brands_map.get(int(row["calendar_id"]), [])
    )


def list_public_holidays(
    db: Session,
    *,
    search: str | None = None,
    calendar_id: int | None = None,
    brand_id: int | None = None,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    page, page_size = _validate_pagination(page, page_size)

    clauses = ["1=1"]
    params: dict[str, Any] = {}

    if search and search.strip():
        clauses.append(
            "(ph.holiday_name ILIKE :search OR COALESCE(ph.description, '') ILIKE :search "
            "OR hc.calendar_name ILIKE :search)"
        )
        params["search"] = f"%{search.strip()}%"
    if calendar_id is not None:
        _validate_positive_id(calendar_id, "calendar_id")
        clauses.append("ph.calendar_id = :calendar_id")
        params["calendar_id"] = calendar_id
    if brand_id is not None:
        _validate_positive_id(brand_id, "brand_id")
        clauses.append(
            """
            EXISTS (
                SELECT 1
                FROM holiday_calendar_brands hcb
                WHERE hcb.calendar_id = ph.calendar_id
                  AND hcb.brand_id = :brand_id
                  AND hcb.effective_from <= ph.holiday_date
                  AND (hcb.effective_to IS NULL OR hcb.effective_to >= ph.holiday_date)
            )
            """
        )
        params["brand_id"] = brand_id

    parsed_start = _parse_optional_date(start_date, "start_date")
    parsed_end = _parse_optional_date(end_date, "end_date")
    if parsed_start is not None and parsed_end is not None and parsed_end < parsed_start:
        raise ValueError("end_date filter must be on or after start_date filter.")
    if parsed_start is not None:
        clauses.append("ph.holiday_date >= :start_date")
        params["start_date"] = parsed_start
    if parsed_end is not None:
        clauses.append("ph.holiday_date <= :end_date")
        params["end_date"] = parsed_end

    where_sql = " AND ".join(clauses)
    count_sql = f"""
        SELECT COUNT(*)
        FROM public_holidays ph
        INNER JOIN holiday_calendars hc ON hc.calendar_id = ph.calendar_id
        WHERE {where_sql}
    """
    rows_sql = f"""
        SELECT
            ph.holiday_id,
            ph.calendar_id,
            hc.calendar_name,
            COALESCE(hc.status, 'Active') AS calendar_status,
            ph.holiday_name,
            ph.holiday_date,
            ph.description,
            ph.created_at
        FROM public_holidays ph
        INNER JOIN holiday_calendars hc ON hc.calendar_id = ph.calendar_id
        WHERE {where_sql}
        ORDER BY ph.holiday_date ASC, hc.calendar_name ASC, ph.holiday_id ASC
        LIMIT :limit OFFSET :offset
    """
    total_count, rows, total_pages = _execute_paginated_list(
        db, count_sql=count_sql, rows_sql=rows_sql, params=params, page=page, page_size=page_size
    )
    brands_map = _batch_calendar_brand_links(db, [int(r["calendar_id"]) for r in rows])
    items = [
        _serialize_public_holiday(r, brands_map.get(int(r["calendar_id"]), []))
        for r in rows
    ]
    return _paginated_response(
        page=page,
        page_size=page_size,
        total_count=total_count,
        total_pages=total_pages,
        items=items,
        message=f"Found {total_count} public holiday(s).",
    )


def get_public_holiday_by_id(db: Session, holiday_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(holiday_id, "holiday_id")
    return _fetch_public_holiday_row(db, holiday_id)


def create_public_holiday(
    db: Session,
    *,
    calendar_id: int,
    holiday_name: str,
    holiday_date: date | str,
    description: str | None = None,
) -> dict[str, Any]:
    _validate_positive_id(calendar_id, "calendar_id")
    clean_name = _normalize_required_text(holiday_name, "holiday_name", 100)
    clean_date = _parse_required_date(holiday_date, "holiday_date")
    clean_desc = _normalize_optional_text(description, "description")

    def _op() -> dict[str, Any]:
        cal = (
            db.execute(
                text(
                    "SELECT calendar_id, calendar_name FROM holiday_calendars WHERE calendar_id = :cid"
                ),
                {"cid": calendar_id},
            )
            .mappings()
            .first()
        )
        if cal is None:
            raise MasterDataNotFoundError(
                f"Holiday calendar with ID {calendar_id} was not found."
            )

        dup = db.execute(
            text(
                "SELECT holiday_id, holiday_name FROM public_holidays "
                "WHERE calendar_id = :cid AND holiday_date = :hdate LIMIT 1"
            ),
            {"cid": calendar_id, "hdate": clean_date},
        ).mappings().first()
        if dup is not None:
            raise MasterDataConflictError(
                f"Calendar '{cal['calendar_name']}' already has holiday '{dup['holiday_name']}' on {clean_date.isoformat()}."
            )

        new_id = int(
            db.execute(
                text(
                    """
                    INSERT INTO public_holidays (calendar_id, holiday_name, holiday_date, description)
                    VALUES (:cid, :name, :hdate, :desc)
                    RETURNING holiday_id
                    """
                ),
                {
                    "cid": calendar_id,
                    "name": clean_name,
                    "hdate": clean_date,
                    "desc": clean_desc,
                },
            ).scalar_one()
        )
        res = _fetch_public_holiday_row(db, new_id)
        res["message"] = "Public holiday created successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="This calendar already has a holiday configured on that date.",
        error_label="creating public holiday",
        fn=_op,
    )


def update_public_holiday(db: Session, holiday_id: int, **updates: Any) -> dict[str, Any]:
    _validate_positive_id(holiday_id, "holiday_id")
    allowed = {"calendar_id", "holiday_name", "holiday_date", "description"}
    _validate_update_keys(updates, allowed, "public holiday")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT holiday_id, calendar_id, holiday_name, holiday_date, description "
                    "FROM public_holidays WHERE holiday_id = :hid FOR UPDATE"
                ),
                {"hid": holiday_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Public holiday with ID {holiday_id} was not found."
            )

        final_cid = (
            _validate_positive_id(updates["calendar_id"], "calendar_id")
            if "calendar_id" in updates
            else int(existing["calendar_id"])
        )
        final_name = (
            _normalize_required_text(updates["holiday_name"], "holiday_name", 100)
            if "holiday_name" in updates
            else existing["holiday_name"]
        )
        final_date = (
            _parse_required_date(updates["holiday_date"], "holiday_date")
            if "holiday_date" in updates
            else existing["holiday_date"]
        )
        final_desc = (
            _normalize_optional_text(updates["description"], "description")
            if "description" in updates
            else existing["description"]
        )

        cal = (
            db.execute(
                text(
                    "SELECT calendar_id, calendar_name FROM holiday_calendars WHERE calendar_id = :cid"
                ),
                {"cid": final_cid},
            )
            .mappings()
            .first()
        )
        if cal is None:
            raise MasterDataNotFoundError(
                f"Holiday calendar with ID {final_cid} was not found."
            )

        dup = db.execute(
            text(
                "SELECT holiday_id, holiday_name FROM public_holidays "
                "WHERE calendar_id = :cid AND holiday_date = :hdate AND holiday_id <> :hid LIMIT 1"
            ),
            {"cid": final_cid, "hdate": final_date, "hid": holiday_id},
        ).mappings().first()
        if dup is not None:
            raise MasterDataConflictError(
                f"Calendar '{cal['calendar_name']}' already has holiday '{dup['holiday_name']}' on {final_date.isoformat()}."
            )

        db.execute(
            text(
                """
                UPDATE public_holidays
                SET calendar_id = :cid,
                    holiday_name = :name,
                    holiday_date = :hdate,
                    description = :desc
                WHERE holiday_id = :hid
                """
            ),
            {
                "hid": holiday_id,
                "cid": final_cid,
                "name": final_name,
                "hdate": final_date,
                "desc": final_desc,
            },
        )
        res = _fetch_public_holiday_row(db, holiday_id)
        res["message"] = "Public holiday updated successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Calendar already has a holiday configured on that date.",
        error_label="updating public holiday",
        fn=_op,
    )


def delete_public_holiday(db: Session, holiday_id: int) -> dict[str, Any]:
    _validate_positive_id(holiday_id, "holiday_id")

    def _op() -> dict[str, Any]:
        deleted = db.execute(
            text(
                "DELETE FROM public_holidays WHERE holiday_id = :hid RETURNING holiday_id"
            ),
            {"hid": holiday_id},
        ).first()
        if deleted is None:
            raise MasterDataNotFoundError(
                f"Public holiday with ID {holiday_id} was not found."
            )
        return {
            "holiday_id": holiday_id,
            "message": "Public holiday deleted successfully.",
        }

    return _run_tx_mutation(
        db,
        conflict_msg="Cannot delete public holiday.",
        error_label="deleting public holiday",
        fn=_op,
    )


def _serialize_calendar_brand(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "calendar_id": int(row["calendar_id"]),
        "calendar_name": row.get("calendar_name"),
        "calendar_status": row.get("calendar_status"),
        "brand_id": int(row["brand_id"]),
        "brand_code": row.get("brand_code"),
        "brand_name": row.get("brand_name"),
        "brand_status": row.get("brand_status"),
        "effective_from": _format_iso_date(row.get("effective_from")),
        "effective_to": _format_iso_date(row.get("effective_to")),
    }


def _fetch_calendar_brand_row(db: Session, link_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                """
                SELECT
                    hcb.id,
                    hcb.calendar_id,
                    hc.calendar_name,
                    COALESCE(hc.status, 'Active') AS calendar_status,
                    hcb.brand_id,
                    b.brand_code,
                    b.brand_name,
                    b.status AS brand_status,
                    hcb.effective_from,
                    hcb.effective_to
                FROM holiday_calendar_brands hcb
                INNER JOIN holiday_calendars hc ON hc.calendar_id = hcb.calendar_id
                INNER JOIN brands b ON b.brand_id = hcb.brand_id
                WHERE hcb.id = :lid
                """
            ),
            {"lid": link_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MasterDataNotFoundError(
            f"Brand holiday calendar assignment with ID {link_id} was not found."
        )
    return _serialize_calendar_brand(dict(row))


def _check_calendar_brand_overlap(
    db: Session,
    *,
    brand_id: int,
    effective_from: date,
    effective_to: date | None,
    exclude_id: int | None = None,
) -> None:
    overlap_sql, overlap_params = _build_overlap_sql(effective_from, effective_to)
    exclude_sql = " AND hcb.id <> :exclude_id" if exclude_id is not None else ""
    params: dict[str, Any] = {"bid": brand_id, **overlap_params}
    if exclude_id is not None:
        params["exclude_id"] = exclude_id

    dup = (
        db.execute(
            text(
                f"""
                SELECT hcb.id, hc.calendar_name, hcb.effective_from, hcb.effective_to
                FROM holiday_calendar_brands hcb
                INNER JOIN holiday_calendars hc ON hc.calendar_id = hcb.calendar_id
                WHERE hcb.brand_id = :bid
                  AND {overlap_sql}
                  {exclude_sql}
                LIMIT 1
                """
            ),
            params,
        )
        .mappings()
        .first()
    )
    if dup is not None:
        end_label = dup["effective_to"].isoformat() if dup["effective_to"] else "Ongoing"
        raise MasterDataConflictError(
            f"Brand already has holiday calendar '{dup['calendar_name']}' assigned for overlapping dates "
            f"({dup['effective_from'].isoformat()} to {end_label}, link ID {dup['id']})."
        )


def list_holiday_calendar_brands(
    db: Session,
    *,
    calendar_id: int | None = None,
    brand_id: int | None = None,
    active_on: date | str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    page, page_size = _validate_pagination(page, page_size)

    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if calendar_id is not None:
        _validate_positive_id(calendar_id, "calendar_id")
        clauses.append("hcb.calendar_id = :calendar_id")
        params["calendar_id"] = calendar_id
    if brand_id is not None:
        _validate_positive_id(brand_id, "brand_id")
        clauses.append("hcb.brand_id = :brand_id")
        params["brand_id"] = brand_id
    if active_on is not None:
        parsed_active = _parse_required_date(active_on, "active_on")
        clauses.append(
            "hcb.effective_from <= :active_on AND (hcb.effective_to IS NULL OR hcb.effective_to >= :active_on)"
        )
        params["active_on"] = parsed_active

    where_sql = " AND ".join(clauses)
    count_sql = f"SELECT COUNT(*) FROM holiday_calendar_brands hcb WHERE {where_sql}"
    rows_sql = f"""
        SELECT
            hcb.id,
            hcb.calendar_id,
            hc.calendar_name,
            COALESCE(hc.status, 'Active') AS calendar_status,
            hcb.brand_id,
            b.brand_code,
            b.brand_name,
            b.status AS brand_status,
            hcb.effective_from,
            hcb.effective_to
        FROM holiday_calendar_brands hcb
        INNER JOIN holiday_calendars hc ON hc.calendar_id = hcb.calendar_id
        INNER JOIN brands b ON b.brand_id = hcb.brand_id
        WHERE {where_sql}
        ORDER BY b.brand_name ASC, hcb.effective_from DESC, hcb.id DESC
        LIMIT :limit OFFSET :offset
    """
    total_count, rows, total_pages = _execute_paginated_list(
        db, count_sql=count_sql, rows_sql=rows_sql, params=params, page=page, page_size=page_size
    )
    items = [_serialize_calendar_brand(r) for r in rows]
    return _paginated_response(
        page=page,
        page_size=page_size,
        total_count=total_count,
        total_pages=total_pages,
        items=items,
        message=f"Found {total_count} brand calendar assignment(s).",
    )


def get_holiday_calendar_brand_by_id(db: Session, link_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(link_id, "id")
    return _fetch_calendar_brand_row(db, link_id)


def create_holiday_calendar_brand(
    db: Session,
    *,
    calendar_id: int,
    brand_id: int,
    effective_from: date | str,
    effective_to: date | str | None = None,
) -> dict[str, Any]:
    _validate_positive_id(calendar_id, "calendar_id")
    _validate_positive_id(brand_id, "brand_id")
    clean_from = _parse_required_date(effective_from, "effective_from")
    clean_to = _parse_optional_date(effective_to, "effective_to")
    _validate_date_range(clean_from, clean_to, "effective_from", "effective_to")

    def _op() -> dict[str, Any]:
        cal = (
            db.execute(
                text(
                    "SELECT calendar_id, calendar_name, COALESCE(status, 'Active') AS status "
                    "FROM holiday_calendars WHERE calendar_id = :cid"
                ),
                {"cid": calendar_id},
            )
            .mappings()
            .first()
        )
        if cal is None:
            raise MasterDataNotFoundError(
                f"Holiday calendar with ID {calendar_id} was not found."
            )
        if _normalize_status_text(cal["status"]) != "active":
            raise ValueError(
                f"Cannot assign Inactive holiday calendar '{cal['calendar_name']}'."
            )

        brand = (
            db.execute(
                text("SELECT brand_id, brand_name, status FROM brands WHERE brand_id = :bid"),
                {"bid": brand_id},
            )
            .mappings()
            .first()
        )
        if brand is None:
            raise MasterDataNotFoundError(f"Brand with ID {brand_id} was not found.")
        if _normalize_status_text(brand["status"]) != "active":
            raise ValueError(f"Cannot assign a holiday calendar to Inactive brand '{brand['brand_name']}'.")

        _check_calendar_brand_overlap(
            db, brand_id=brand_id, effective_from=clean_from, effective_to=clean_to
        )
        new_id = int(
            db.execute(
                text(
                    """
                    INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from, effective_to)
                    VALUES (:cid, :bid, :eff_from, :eff_to)
                    RETURNING id
                    """
                ),
                {
                    "cid": calendar_id,
                    "bid": brand_id,
                    "eff_from": clean_from,
                    "eff_to": clean_to,
                },
            ).scalar_one()
        )
        res = _fetch_calendar_brand_row(db, new_id)
        res["message"] = "Holiday calendar assigned to brand successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Brand calendar assignment conflicts with an existing record.",
        error_label="assigning holiday calendar to brand",
        fn=_op,
    )


def update_holiday_calendar_brand(
    db: Session, link_id: int, **updates: Any
) -> dict[str, Any]:
    _validate_positive_id(link_id, "id")
    allowed = {"calendar_id", "brand_id", "effective_from", "effective_to"}
    _validate_update_keys(updates, allowed, "brand calendar assignment")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT id, calendar_id, brand_id, effective_from, effective_to "
                    "FROM holiday_calendar_brands WHERE id = :lid FOR UPDATE"
                ),
                {"lid": link_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Brand holiday calendar assignment with ID {link_id} was not found."
            )

        final_cid = (
            _validate_positive_id(updates["calendar_id"], "calendar_id")
            if "calendar_id" in updates
            else int(existing["calendar_id"])
        )
        final_bid = (
            _validate_positive_id(updates["brand_id"], "brand_id")
            if "brand_id" in updates
            else int(existing["brand_id"])
        )
        final_from = (
            _parse_required_date(updates["effective_from"], "effective_from")
            if "effective_from" in updates
            else existing["effective_from"]
        )
        final_to = (
            _parse_optional_date(updates["effective_to"], "effective_to")
            if "effective_to" in updates
            else existing["effective_to"]
        )
        _validate_date_range(final_from, final_to, "effective_from", "effective_to")

        cal = (
            db.execute(
                text(
                    "SELECT calendar_id, calendar_name, COALESCE(status, 'Active') AS status "
                    "FROM holiday_calendars WHERE calendar_id = :cid"
                ),
                {"cid": final_cid},
            )
            .mappings()
            .first()
        )
        if cal is None:
            raise MasterDataNotFoundError(
                f"Holiday calendar with ID {final_cid} was not found."
            )
        if "calendar_id" in updates and _normalize_status_text(cal["status"]) != "active":
            raise ValueError(
                f"Cannot assign Inactive holiday calendar '{cal['calendar_name']}'."
            )

        brand = (
            db.execute(
                text("SELECT brand_id, brand_name, status FROM brands WHERE brand_id = :bid"),
                {"bid": final_bid},
            )
            .mappings()
            .first()
        )
        if brand is None:
            raise MasterDataNotFoundError(f"Brand with ID {final_bid} was not found.")
        if "brand_id" in updates and _normalize_status_text(brand["status"]) != "active":
            raise ValueError(
                f"Cannot assign a holiday calendar to Inactive brand '{brand['brand_name']}'."
            )

        _check_calendar_brand_overlap(
            db,
            brand_id=final_bid,
            effective_from=final_from,
            effective_to=final_to,
            exclude_id=link_id,
        )

        db.execute(
            text(
                """
                UPDATE holiday_calendar_brands
                SET calendar_id = :cid,
                    brand_id = :bid,
                    effective_from = :eff_from,
                    effective_to = :eff_to
                WHERE id = :lid
                """
            ),
            {
                "lid": link_id,
                "cid": final_cid,
                "bid": final_bid,
                "eff_from": final_from,
                "eff_to": final_to,
            },
        )
        res = _fetch_calendar_brand_row(db, link_id)
        res["message"] = "Brand holiday calendar assignment updated successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Updated brand calendar assignment overlaps an existing assignment.",
        error_label="updating brand holiday calendar assignment",
        fn=_op,
    )


def delete_holiday_calendar_brand(db: Session, link_id: int) -> dict[str, Any]:
    _validate_positive_id(link_id, "id")

    def _op() -> dict[str, Any]:
        deleted = db.execute(
            text("DELETE FROM holiday_calendar_brands WHERE id = :lid RETURNING id"),
            {"lid": link_id},
        ).first()
        if deleted is None:
            raise MasterDataNotFoundError(
                f"Brand holiday calendar assignment with ID {link_id} was not found."
            )
        return {
            "id": link_id,
            "message": "Brand holiday calendar assignment deleted successfully.",
        }

    return _run_tx_mutation(
        db,
        conflict_msg="Cannot delete brand holiday calendar assignment.",
        error_label="deleting brand holiday calendar assignment",
        fn=_op,
    )


# =============================================================================
# Part E: Process Staffing Rules & Day Rules
# =============================================================================


def _validate_day_rules_list(day_rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen_dows: set[int] = set()
    normalized: list[dict[str, Any]] = []
    for entry in day_rules:
        dow = _validate_weekday(entry.get("day_of_week"))
        if dow in seen_dows:
            raise ValueError(f"Duplicate day_of_week {dow} ({WEEKDAY_NAMES[dow]}) in day_rules.")
        seen_dows.add(dow)

        is_op = entry.get("is_operational", True)
        if not isinstance(is_op, bool):
            raise ValueError(f"is_operational for {WEEKDAY_NAMES[dow]} must be a boolean.")

        min_staff = entry.get("minimum_staff", 0)
        if not isinstance(min_staff, int) or isinstance(min_staff, bool) or min_staff < 0:
            raise ValueError(f"minimum_staff for {WEEKDAY_NAMES[dow]} must be a nonnegative integer.")
        if not is_op and min_staff != 0:
            raise ValueError(
                f"minimum_staff must be 0 when {WEEKDAY_NAMES[dow]} is marked non-operational."
            )

        normalized.append(
            {
                "day_of_week": dow,
                "is_operational": is_op,
                "minimum_staff": min_staff,
            }
        )
    return sorted(normalized, key=lambda x: x["day_of_week"])


def _batch_process_day_rules(
    db: Session, rule_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    if not rule_ids:
        return {}
    rows = (
        db.execute(
            text(
                """
                SELECT day_rule_id, rule_id, day_of_week, COALESCE(is_operational, true) AS is_operational, minimum_staff
                FROM process_day_rules
                WHERE rule_id IN :rids
                ORDER BY rule_id ASC, day_of_week ASC
                """
            ).bindparams(bindparam("rids", expanding=True)),
            {"rids": list(set(rule_ids))},
        )
        .mappings()
        .all()
    )
    grouped: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        rid = int(r["rule_id"])
        dow = int(r["day_of_week"])
        grouped.setdefault(rid, []).append(
            {
                "day_rule_id": int(r["day_rule_id"]),
                "rule_id": rid,
                "day_of_week": dow,
                "weekday_name": WEEKDAY_NAMES[dow],
                "is_operational": bool(r["is_operational"]),
                "minimum_staff": int(r["minimum_staff"]),
            }
        )
    return grouped


def _serialize_process_rule(
    row: dict[str, Any], day_rules: list[dict[str, Any]]
) -> dict[str, Any]:
    operational_days = sum(1 for dr in day_rules if dr["is_operational"])
    return {
        "rule_id": int(row["rule_id"]),
        "process_id": int(row["process_id"]),
        "process_code": row.get("process_code"),
        "process_name": row.get("process_name"),
        "process_status": row.get("process_status"),
        "brand_id": int(row["brand_id"]) if row.get("brand_id") is not None else None,
        "brand_code": row.get("brand_code"),
        "brand_name": row.get("brand_name"),
        "operating_type": row.get("operating_type") or "Weekly",
        "effective_from": _format_iso_date(row.get("effective_from")),
        "effective_to": _format_iso_date(row.get("effective_to")),
        "created_at": _format_created_at(row.get("created_at")),
        "operational_days_count": operational_days,
        "day_rules": day_rules,
    }


def _fetch_process_rule_row(db: Session, rule_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(
                """
                SELECT
                    pr.rule_id,
                    pr.process_id,
                    p.process_code,
                    p.process_name,
                    p.status AS process_status,
                    b.brand_id,
                    b.brand_code,
                    b.brand_name,
                    pr.operating_type,
                    pr.effective_from,
                    pr.effective_to,
                    pr.created_at
                FROM process_rules pr
                INNER JOIN processes p ON p.process_id = pr.process_id
                INNER JOIN brands b ON b.brand_id = p.brand_id
                WHERE pr.rule_id = :rid
                """
            ),
            {"rid": rule_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MasterDataNotFoundError(f"Process staffing rule with ID {rule_id} was not found.")
    day_rules_map = _batch_process_day_rules(db, [rule_id])
    return _serialize_process_rule(dict(row), day_rules_map.get(rule_id, []))


def _check_process_rule_overlap(
    db: Session,
    *,
    process_id: int,
    effective_from: date,
    effective_to: date | None,
    exclude_rule_id: int | None = None,
) -> None:
    overlap_sql, overlap_params = _build_overlap_sql(effective_from, effective_to)
    exclude_sql = " AND rule_id <> :exclude_id" if exclude_rule_id is not None else ""
    params: dict[str, Any] = {"pid": process_id, **overlap_params}
    if exclude_rule_id is not None:
        params["exclude_id"] = exclude_rule_id

    dup = (
        db.execute(
            text(
                f"""
                SELECT rule_id, operating_type, effective_from, effective_to
                FROM process_rules
                WHERE process_id = :pid
                  AND {overlap_sql}
                  {exclude_sql}
                LIMIT 1
                """
            ),
            params,
        )
        .mappings()
        .first()
    )
    if dup is not None:
        end_label = dup["effective_to"].isoformat() if dup["effective_to"] else "Ongoing"
        raise MasterDataConflictError(
            f"Overlapping process staffing rule already exists for this process "
            f"(Rule ID {dup['rule_id']}: {dup['effective_from'].isoformat()} to {end_label}). "
            "Close or adjust the existing rule period before creating an overlapping rule."
        )


def _upsert_process_day_rules(
    db: Session, rule_id: int, normalized_days: list[dict[str, Any]]
) -> None:
    for item in normalized_days:
        db.execute(
            text(
                """
                INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff)
                VALUES (:rid, :dow, :is_op, :min_staff)
                ON CONFLICT (rule_id, day_of_week)
                DO UPDATE SET
                    is_operational = EXCLUDED.is_operational,
                    minimum_staff = EXCLUDED.minimum_staff
                """
            ),
            {
                "rid": rule_id,
                "dow": item["day_of_week"],
                "is_op": item["is_operational"],
                "min_staff": item["minimum_staff"],
            },
        )


def list_process_rules(
    db: Session,
    *,
    search: str | None = None,
    process_id: int | None = None,
    brand_id: int | None = None,
    active_on: date | str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    page, page_size = _validate_pagination(page, page_size)

    clauses = ["1=1"]
    params: dict[str, Any] = {}

    if search and search.strip():
        clauses.append(
            "(p.process_code ILIKE :search OR p.process_name ILIKE :search "
            "OR b.brand_code ILIKE :search OR b.brand_name ILIKE :search "
            "OR COALESCE(pr.operating_type, '') ILIKE :search)"
        )
        params["search"] = f"%{search.strip()}%"
    if process_id is not None:
        _validate_positive_id(process_id, "process_id")
        clauses.append("pr.process_id = :process_id")
        params["process_id"] = process_id
    if brand_id is not None:
        _validate_positive_id(brand_id, "brand_id")
        clauses.append("p.brand_id = :brand_id")
        params["brand_id"] = brand_id
    if active_on is not None:
        parsed_active = _parse_required_date(active_on, "active_on")
        clauses.append(
            "pr.effective_from <= :active_on AND (pr.effective_to IS NULL OR pr.effective_to >= :active_on)"
        )
        params["active_on"] = parsed_active

    where_sql = " AND ".join(clauses)
    count_sql = f"""
        SELECT COUNT(*)
        FROM process_rules pr
        INNER JOIN processes p ON p.process_id = pr.process_id
        INNER JOIN brands b ON b.brand_id = p.brand_id
        WHERE {where_sql}
    """
    rows_sql = f"""
        SELECT
            pr.rule_id,
            pr.process_id,
            p.process_code,
            p.process_name,
            p.status AS process_status,
            b.brand_id,
            b.brand_code,
            b.brand_name,
            pr.operating_type,
            pr.effective_from,
            pr.effective_to,
            pr.created_at
        FROM process_rules pr
        INNER JOIN processes p ON p.process_id = pr.process_id
        INNER JOIN brands b ON b.brand_id = p.brand_id
        WHERE {where_sql}
        ORDER BY p.process_name ASC, pr.effective_from DESC, pr.rule_id DESC
        LIMIT :limit OFFSET :offset
    """
    total_count, rows, total_pages = _execute_paginated_list(
        db, count_sql=count_sql, rows_sql=rows_sql, params=params, page=page, page_size=page_size
    )
    day_rules_map = _batch_process_day_rules(db, [int(r["rule_id"]) for r in rows])
    items = [
        _serialize_process_rule(r, day_rules_map.get(int(r["rule_id"]), []))
        for r in rows
    ]
    return _paginated_response(
        page=page,
        page_size=page_size,
        total_count=total_count,
        total_pages=total_pages,
        items=items,
        message=f"Found {total_count} process staffing rule(s).",
    )


def get_process_rule_by_id(db: Session, rule_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(rule_id, "rule_id")
    return _fetch_process_rule_row(db, rule_id)


def create_process_rule(
    db: Session,
    *,
    process_id: int,
    operating_type: str | None = "Weekly",
    effective_from: date | str,
    effective_to: date | str | None = None,
    day_rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    _validate_positive_id(process_id, "process_id")
    clean_op_type = (
        "Weekly"
        if operating_type is None
        else _normalize_required_text(operating_type, "operating_type", 30)
    )
    clean_from = _parse_required_date(effective_from, "effective_from")
    clean_to = _parse_optional_date(effective_to, "effective_to")
    _validate_date_range(clean_from, clean_to, "effective_from", "effective_to")
    normalized_days = _validate_day_rules_list(day_rules) if day_rules is not None else []

    def _op() -> dict[str, Any]:
        proc = (
            db.execute(
                text("SELECT process_id, process_name, status FROM processes WHERE process_id = :pid"),
                {"pid": process_id},
            )
            .mappings()
            .first()
        )
        if proc is None:
            raise MasterDataNotFoundError(f"Process with ID {process_id} was not found.")

        _check_process_rule_overlap(
            db,
            process_id=process_id,
            effective_from=clean_from,
            effective_to=clean_to,
        )

        new_rule_id = int(
            db.execute(
                text(
                    """
                    INSERT INTO process_rules (process_id, operating_type, effective_from, effective_to)
                    VALUES (:pid, :otype, :eff_from, :eff_to)
                    RETURNING rule_id
                    """
                ),
                {
                    "pid": process_id,
                    "otype": clean_op_type,
                    "eff_from": clean_from,
                    "eff_to": clean_to,
                },
            ).scalar_one()
        )

        if normalized_days:
            _upsert_process_day_rules(db, new_rule_id, normalized_days)

        res = _fetch_process_rule_row(db, new_rule_id)
        res["message"] = "Process staffing rule created successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Process staffing rule conflicts with an existing rule.",
        error_label="creating process staffing rule",
        fn=_op,
    )


def update_process_rule(db: Session, rule_id: int, **updates: Any) -> dict[str, Any]:
    _validate_positive_id(rule_id, "rule_id")
    allowed = {"process_id", "operating_type", "effective_from", "effective_to", "day_rules"}
    _validate_update_keys(updates, allowed, "process staffing rule")

    normalized_days: list[dict[str, Any]] | None = None
    if "day_rules" in updates:
        if updates["day_rules"] is None:
            raise ValueError("day_rules cannot be null when provided.")
        normalized_days = _validate_day_rules_list(updates["day_rules"])

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text(
                    "SELECT rule_id, process_id, operating_type, effective_from, effective_to "
                    "FROM process_rules WHERE rule_id = :rid FOR UPDATE"
                ),
                {"rid": rule_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Process staffing rule with ID {rule_id} was not found."
            )

        final_pid = (
            _validate_positive_id(updates["process_id"], "process_id")
            if "process_id" in updates
            else int(existing["process_id"])
        )
        final_op_type = (
            _normalize_required_text(updates["operating_type"], "operating_type", 30)
            if "operating_type" in updates
            else (existing["operating_type"] or "Weekly")
        )
        final_from = (
            _parse_required_date(updates["effective_from"], "effective_from")
            if "effective_from" in updates
            else existing["effective_from"]
        )
        final_to = (
            _parse_optional_date(updates["effective_to"], "effective_to")
            if "effective_to" in updates
            else existing["effective_to"]
        )
        _validate_date_range(final_from, final_to, "effective_from", "effective_to")

        proc = (
            db.execute(
                text("SELECT process_id FROM processes WHERE process_id = :pid"),
                {"pid": final_pid},
            ).first()
        )
        if proc is None:
            raise MasterDataNotFoundError(f"Process with ID {final_pid} was not found.")

        _check_process_rule_overlap(
            db,
            process_id=final_pid,
            effective_from=final_from,
            effective_to=final_to,
            exclude_rule_id=rule_id,
        )

        db.execute(
            text(
                """
                UPDATE process_rules
                SET process_id = :pid,
                    operating_type = :otype,
                    effective_from = :eff_from,
                    effective_to = :eff_to
                WHERE rule_id = :rid
                """
            ),
            {
                "rid": rule_id,
                "pid": final_pid,
                "otype": final_op_type,
                "eff_from": final_from,
                "eff_to": final_to,
            },
        )

        if normalized_days is not None and normalized_days:
            _upsert_process_day_rules(db, rule_id, normalized_days)

        res = _fetch_process_rule_row(db, rule_id)
        res["message"] = "Process staffing rule updated successfully."
        return res

    return _run_tx_mutation(
        db,
        conflict_msg="Updated process staffing rule conflicts with an existing rule.",
        error_label="updating process staffing rule",
        fn=_op,
    )


def delete_process_rule(db: Session, rule_id: int) -> dict[str, Any]:
    _validate_positive_id(rule_id, "rule_id")

    def _op() -> dict[str, Any]:
        existing = (
            db.execute(
                text("SELECT rule_id FROM process_rules WHERE rule_id = :rid FOR UPDATE"),
                {"rid": rule_id},
            ).first()
        )
        if existing is None:
            raise MasterDataNotFoundError(
                f"Process staffing rule with ID {rule_id} was not found."
            )
        db.execute(text("DELETE FROM process_day_rules WHERE rule_id = :rid"), {"rid": rule_id})
        db.execute(text("DELETE FROM process_rules WHERE rule_id = :rid"), {"rid": rule_id})
        return {
            "rule_id": rule_id,
            "message": "Process staffing rule deleted successfully.",
        }

    return _run_tx_mutation(
        db,
        conflict_msg="Cannot delete process staffing rule.",
        error_label="deleting process staffing rule",
        fn=_op,
    )
