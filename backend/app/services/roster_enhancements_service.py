import calendar
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
import json
import logging
import math
import os
from typing import Any
import urllib.error
import urllib.request

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.roster_service import (
    DraftRosterRequiredError,
    InvalidRosterStatusTransitionError,
    ProcessNotFoundError,
    RosterEntryNotFoundError,
    RosterNotFoundError,
    _acquire_working_entry_advisory_locks,
    _calculate_employee_fairness,
    _get_employee_workload_metrics,
    _get_operational_processes_for_date,
    _get_process,
    _get_process_allocation_data,
    _get_process_operating_info,
    _insert_roster_entry_audit,
    _normalize_changed_by,
    _normalize_status,
    _parse_optional_shift_time,
    _parse_roster_date,
    _select_employees_for_process,
    _serialize_roster_entry_snapshot,
    _serialize_roster_metadata_row,
    _to_postgres_weekday,
    _update_allocation_history,
    create_roster_entry,
    get_eligible_employees,
    get_roster_summary,
    update_roster_entry,
)

logger = logging.getLogger(__name__)


def _decode_json_list(raw_val: Any) -> list[int]:
    if raw_val is None:
        return []
    if isinstance(raw_val, list):
        return [int(x) for x in raw_val if isinstance(x, (int, str)) and str(x).isdigit()]
    if isinstance(raw_val, str):
        try:
            parsed = json.loads(raw_val)
            if isinstance(parsed, list):
                return [int(x) for x in parsed if isinstance(x, (int, str)) and str(x).isdigit()]
        except ValueError:
            return []
    return []


def _fetch_preferences_map(db: Session) -> dict[int, dict[str, Any]]:
    """Fetch employee_preferences keyed by employee_id cleanly (safe if empty)."""
    try:
        rows = (
            db.execute(
                text(
                    """
                    SELECT
                        employee_id,
                        preferred_process_id,
                        preferred_shift_start,
                        preferred_shift_end,
                        preferred_off_days,
                        avoid_days,
                        max_consecutive_days,
                        notes
                    FROM employee_preferences
                    """
                )
            )
            .mappings()
            .all()
        )
    except SQLAlchemyError:
        return {}

    prefs: dict[int, dict[str, Any]] = {}
    for row in rows:
        emp_id = int(row["employee_id"])
        prefs[emp_id] = {
            "employee_id": emp_id,
            "preferred_process_id": (
                int(row["preferred_process_id"])
                if row["preferred_process_id"] is not None
                else None
            ),
            "preferred_off_days": set(_decode_json_list(row.get("preferred_off_days"))),
            "avoid_days": set(_decode_json_list(row.get("avoid_days"))),
            "max_consecutive_days": int(row.get("max_consecutive_days") or 5),
            "notes": row.get("notes"),
        }
    return prefs


def recommend_backup_employees(
    db: Session,
    *,
    process_id: int,
    roster_date: date | datetime | str,
    roster_id: int | None = None,
    exclude_employee_ids: list[int] | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """
    Recommend ranked eligible backup employees for (process_id, roster_date),
    ordered by fairness workload balance and preference fit, plus cross-process
    secondary candidates when direct backups are scarce.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(process_id, int) or isinstance(process_id, bool) or process_id <= 0:
        raise ValueError("process_id must be a positive integer.")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1 or limit > 50:
        raise ValueError("limit must be an integer between 1 and 50.")

    parsed_date = _parse_roster_date(roster_date)
    pg_weekday = _to_postgres_weekday(parsed_date)
    excluded_ids_set = {
        int(eid) for eid in (exclude_employee_ids or []) if isinstance(eid, int) and eid > 0
    }

    caller_had_transaction = db.in_transaction()
    try:
        process = _get_process(db, process_id)
        operating_info = _get_process_operating_info(db, process, parsed_date, pg_weekday)

        resolved_roster_id: int | None = None
        effective_mode = "validation"
        if roster_id is not None:
            r_row = (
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
            if r_row is None:
                raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")
            if int(r_row["month"]) != parsed_date.month or int(r_row["year"]) != parsed_date.year:
                raise ValueError(
                    f"Roster ID {roster_id} period ({int(r_row['year']):04d}-{int(r_row['month']):02d}) "
                    f"does not match roster_date ({parsed_date.year:04d}-{parsed_date.month:02d})."
                )
            if _normalize_status(r_row.get("status")) == "archived":
                raise ValueError(f"Roster ID {roster_id} is Archived.")
            resolved_roster_id = int(r_row["roster_id"])
            effective_mode = (
                "allocation" if _normalize_status(r_row.get("status")) == "draft" else "validation"
            )
        else:
            draft_row = (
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
                    {"month": parsed_date.month, "year": parsed_date.year},
                )
                .mappings()
                .first()
            )
            if draft_row is not None:
                resolved_roster_id = int(draft_row["roster_id"])
                effective_mode = "allocation"

        elig = get_eligible_employees(
            db,
            process_id=process_id,
            roster_date=parsed_date,
            roster_id=resolved_roster_id,
            check_mode=effective_mode,
        )
        effective_roster_id = elig["roster_id"]

        # Ensure anyone already Working on parsed_date in effective_roster_id is excluded
        already_working_ids: set[int] = set()
        if effective_roster_id is not None:
            already_working_ids = {
                int(eid)
                for eid in db.execute(
                    text(
                        """
                        SELECT DISTINCT employee_id
                        FROM roster_entries
                        WHERE roster_id = :roster_id
                          AND roster_date = :roster_date
                          AND LOWER(TRIM(COALESCE(schedule_status, ''))) = 'working'
                        """
                    ),
                    {"roster_id": effective_roster_id, "roster_date": parsed_date},
                )
                .scalars()
                .all()
            }

        workload_metrics = _get_employee_workload_metrics(
            db, parsed_date, target_roster_id=effective_roster_id
        )
        prefs_map = _fetch_preferences_map(db)

        raw_eligible = [
            emp
            for emp in elig["eligible_employees"]
            if int(emp["employee_id"]) not in excluded_ids_set
            and int(emp["employee_id"]) not in already_working_ids
        ]

        ranked_primary: list[dict[str, Any]] = []
        for emp in raw_eligible:
            eid = int(emp["employee_id"])
            m = workload_metrics.get(eid) or {
                "monthly_working_days": 0,
                "consecutive_working_days": 0,
                "last_working_date": None,
            }
            fairness_key = _calculate_employee_fairness(eid, workload_metrics)
            pref = prefs_map.get(eid)
            pref_bonus = 0
            reasons: list[str] = []
            if m["monthly_working_days"] == 0:
                reasons.append("0 monthly shifts scheduled so far")
            else:
                reasons.append(f"{m['monthly_working_days']} monthly shift(s) prior to date")
            if m["consecutive_working_days"] == 0:
                reasons.append("No consecutive work streak")
            else:
                reasons.append(f"{m['consecutive_working_days']} day(s) consecutive streak")

            if pref is not None:
                if pref["preferred_process_id"] == process_id:
                    pref_bonus += 5
                    reasons.append("Matches preferred process")
                if pg_weekday in pref["avoid_days"] or pg_weekday in pref["preferred_off_days"]:
                    pref_bonus -= 6
                    reasons.append("Note: falls on preferred rest/avoid day")

            suitability = max(
                10,
                min(
                    100,
                    100
                    - int(m["monthly_working_days"]) * 3
                    - int(m["consecutive_working_days"]) * 8
                    + pref_bonus,
                ),
            )
            ranked_primary.append(
                {
                    "sort_key": (-pref_bonus, fairness_key),
                    "payload": {
                        "employee_id": eid,
                        "employee_code": emp["employee_code"],
                        "full_name": emp["full_name"],
                        "assignment_id": int(emp["assignment_id"]),
                        "candidate_type": "primary",
                        "monthly_working_days": int(m["monthly_working_days"]),
                        "consecutive_working_days": int(m["consecutive_working_days"]),
                        "last_working_date": (
                            m["last_working_date"].isoformat()
                            if m["last_working_date"] is not None
                            else None
                        ),
                        "suitability_score": suitability,
                        "match_reasons": reasons,
                    },
                }
            )

        ranked_primary.sort(key=lambda item: item["sort_key"])
        eligible_backups: list[dict[str, Any]] = []
        for idx, item in enumerate(ranked_primary[:limit], start=1):
            row_payload = dict(item["payload"])
            row_payload["fairness_rank"] = idx
            eligible_backups.append(row_payload)

        # Secondary cross-process candidates (free Active staff with weekday Available, no leave/comp-off)
        primary_ids = {int(e["employee_id"]) for e in elig["eligible_employees"]}
        blocked_ids = excluded_ids_set | already_working_ids | primary_ids
        secondary_candidates: list[dict[str, Any]] = []

        if operating_info["process_operational"]:
            cross_rows = (
                db.execute(
                    text(
                        """
                        SELECT DISTINCT ON (e.employee_id)
                            e.employee_id,
                            e.employee_code,
                            e.full_name,
                            ea.assignment_id,
                            ea.brand_id,
                            b.brand_name,
                            p.process_name AS primary_process_name
                        FROM employees e
                        INNER JOIN employee_availability av
                            ON av.employee_id = e.employee_id
                           AND av.day_of_week = :pg_dow
                           AND av.effective_from <= :roster_date
                           AND (av.effective_to IS NULL OR av.effective_to >= :roster_date)
                           AND LOWER(TRIM(COALESCE(av.availability_type, ''))) = 'available'
                        LEFT JOIN employee_assignments ea
                            ON ea.employee_id = e.employee_id
                           AND LOWER(TRIM(COALESCE(ea.status, ''))) = 'active'
                           AND ea.start_date <= :roster_date
                           AND (ea.end_date IS NULL OR ea.end_date >= :roster_date)
                        LEFT JOIN processes p ON p.process_id = ea.process_id
                        LEFT JOIN brands b ON b.brand_id = ea.brand_id
                        WHERE LOWER(TRIM(COALESCE(e.status, ''))) = 'active'
                          AND NOT EXISTS (
                              SELECT 1 FROM leaves lv
                              WHERE lv.employee_id = e.employee_id
                                AND LOWER(TRIM(COALESCE(lv.status, ''))) = 'approved'
                                AND lv.start_date <= :roster_date
                                AND lv.end_date >= :roster_date
                          )
                          AND NOT EXISTS (
                              SELECT 1 FROM comp_offs co
                              WHERE co.employee_id = e.employee_id
                                AND LOWER(TRIM(COALESCE(co.status, ''))) = 'approved'
                                AND co.off_date = :roster_date
                          )
                        ORDER BY e.employee_id ASC,
                                 (ea.brand_id = :target_brand_id) DESC NULLS LAST,
                                 av.effective_from DESC
                        """
                    ),
                    {
                        "pg_dow": pg_weekday,
                        "roster_date": parsed_date,
                        "target_brand_id": int(process["brand_id"]),
                    },
                )
                .mappings()
                .all()
            )
            sec_ranked: list[tuple[tuple, dict[str, Any]]] = []
            for cr in cross_rows:
                eid = int(cr["employee_id"])
                if eid in blocked_ids:
                    continue
                same_brand = cr["brand_id"] is not None and int(cr["brand_id"]) == int(
                    process["brand_id"]
                )
                m = workload_metrics.get(eid) or {
                    "monthly_working_days": 0,
                    "consecutive_working_days": 0,
                    "last_working_date": None,
                }
                fair_key = _calculate_employee_fairness(eid, workload_metrics)
                sec_ranked.append(
                    (
                        (0 if same_brand else 1, fair_key),
                        {
                            "employee_id": eid,
                            "employee_code": cr["employee_code"],
                            "full_name": cr["full_name"],
                            "candidate_type": "cross_process",
                            "same_brand": bool(same_brand),
                            "current_process_name": cr["primary_process_name"],
                            "monthly_working_days": int(m["monthly_working_days"]),
                            "consecutive_working_days": int(m["consecutive_working_days"]),
                            "blocking_note": (
                                f"Requires an active assignment to {process['process_name']} "
                                f"before scheduling ({cr['brand_name'] or 'Cross-brand'} free today)."
                            ),
                        },
                    )
                )
            sec_ranked.sort(key=lambda item: item[0])
            secondary_candidates = [item[1] for item in sec_ranked[: min(5, limit)]]

        excluded_counts = Counter(
            ex["exclusion_reason"] for ex in elig["excluded_employees"]
        )

        return {
            "process_id": int(process["process_id"]),
            "process_name": process["process_name"],
            "brand_id": int(process["brand_id"]),
            "roster_id": effective_roster_id,
            "roster_date": parsed_date.isoformat(),
            "process_operational": bool(operating_info["process_operational"]),
            "required_staff": int(operating_info["required_staff"]),
            "eligible_backup_count": len(raw_eligible),
            "eligible_backups": eligible_backups,
            "secondary_candidates": secondary_candidates,
            "excluded_breakdown": dict(excluded_counts),
            "message": (
                f"Found {len(raw_eligible)} eligible backup employee(s) for "
                f"{process['process_name']} on {parsed_date.isoformat()}."
                if operating_info["process_operational"]
                else operating_info["message"]
            ),
        }
    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        DraftRosterRequiredError,
        ValueError,
    ):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error recommending backups for process_id=%s", process_id)
        raise RuntimeError("Failed to compute backup employee recommendations.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def _compute_plan_metrics_for_roster(
    db: Session,
    roster_id: int,
) -> dict[str, Any]:
    """Extract summary and fairness distribution statistics for one saved roster."""
    summary = get_roster_summary(db=db, roster_id=roster_id)
    rows = (
        db.execute(
            text(
                """
                SELECT
                    re.entry_id,
                    re.roster_date,
                    re.schedule_status,
                    re.is_manual_change,
                    e.employee_id,
                    e.employee_code,
                    e.full_name AS employee_name,
                    p.process_id,
                    p.process_name
                FROM roster_entries re
                INNER JOIN employees e ON e.employee_id = re.employee_id
                INNER JOIN employee_assignments ea ON ea.assignment_id = re.assignment_id
                INNER JOIN processes p ON p.process_id = ea.process_id
                WHERE re.roster_id = :roster_id
                ORDER BY re.roster_date ASC, p.process_id ASC, e.employee_id ASC
                """
            ),
            {"roster_id": roster_id},
        )
        .mappings()
        .all()
    )

    working_by_emp: dict[int, int] = defaultdict(int)
    weekend_by_emp: dict[int, int] = defaultdict(int)
    weekly_off_by_emp: dict[int, int] = defaultdict(int)
    emp_names: dict[int, str] = {}
    emp_codes: dict[int, str] = {}
    slots: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)

    status_counts: Counter[str] = Counter()
    manual_changes = 0
    weekend_working_shifts = 0

    for row in rows:
        eid = int(row["employee_id"])
        emp_names[eid] = row["employee_name"]
        emp_codes[eid] = row["employee_code"]
        st = str(row["schedule_status"] or "")
        status_counts[st] += 1
        if row["is_manual_change"]:
            manual_changes += 1
        dt: date = row["roster_date"]
        pg_dow = _to_postgres_weekday(dt)

        if _normalize_status(st) == "working":
            working_by_emp[eid] += 1
            if pg_dow in (0, 6):
                weekend_by_emp[eid] += 1
                weekend_working_shifts += 1
            slots[(dt.isoformat(), int(row["process_id"]))].append(
                {
                    "employee_id": eid,
                    "employee_name": row["employee_name"],
                    "process_name": row["process_name"],
                }
            )
        elif _normalize_status(st) == "weekly off":
            weekly_off_by_emp[eid] += 1

    counts = list(working_by_emp.values())
    min_days = min(counts) if counts else 0
    max_days = max(counts) if counts else 0
    mean_days = sum(counts) / len(counts) if counts else 0.0
    variance = (
        sum((c - mean_days) ** 2 for c in counts) / len(counts) if counts else 0.0
    )
    stddev = round(math.sqrt(variance), 2)
    req_total = int(summary["total_required_staff"])
    assigned_total = int(summary["total_assigned_staff"])
    coverage_pct = (
        round((assigned_total / req_total) * 100.0, 2) if req_total > 0 else 100.0
    )

    return {
        "roster_id": int(summary["roster_id"]),
        "month": int(summary["month"]),
        "year": int(summary["year"]),
        "version": int(summary["version"]),
        "roster_status": summary["roster_status"],
        "total_entries": int(summary["total_entries"]),
        "working_entries": int(status_counts.get("Working", 0)),
        "weekly_off_entries": int(status_counts.get("Weekly Off", 0)),
        "leave_entries": int(status_counts.get("Leave", 0)),
        "manual_changes": manual_changes,
        "total_required_staff": req_total,
        "total_assigned_staff": assigned_total,
        "total_shortage": int(summary["total_shortage"]),
        "coverage_pct": coverage_pct,
        "unique_employees_scheduled": len(working_by_emp),
        "min_working_days": min_days,
        "max_working_days": max_days,
        "workload_spread": max_days - min_days,
        "workload_stddev": stddev,
        "weekend_working_shifts": weekend_working_shifts,
        "_working_by_emp": dict(working_by_emp),
        "_weekend_by_emp": dict(weekend_by_emp),
        "_weekly_off_by_emp": dict(weekly_off_by_emp),
        "_emp_names": emp_names,
        "_emp_codes": emp_codes,
        "_slots": dict(slots),
    }


def compare_rosters(
    db: Session,
    *,
    left_roster_id: int,
    right_roster_id: int,
) -> dict[str, Any]:
    """Compare two saved rosters side-by-side across staffing coverage, fairness, and slot diffs."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if left_roster_id <= 0 or right_roster_id <= 0:
        raise ValueError("left_roster_id and right_roster_id must be positive integers.")
    if left_roster_id == right_roster_id:
        raise ValueError("Select two different rosters to compare.")

    caller_had_transaction = db.in_transaction()
    try:
        left = _compute_plan_metrics_for_roster(db, left_roster_id)
        right = _compute_plan_metrics_for_roster(db, right_roster_id)

        all_slot_keys = sorted(set(left["_slots"].keys()) | set(right["_slots"].keys()))
        slot_differences: list[dict[str, Any]] = []
        identical_slots_count = 0
        changed_slots_count = 0

        for slot_key in all_slot_keys:
            dt_str, pid = slot_key
            left_emps = left["_slots"].get(slot_key, [])
            right_emps = right["_slots"].get(slot_key, [])
            left_ids = sorted(e["employee_id"] for e in left_emps)
            right_ids = sorted(e["employee_id"] for e in right_emps)
            if left_ids == right_ids:
                identical_slots_count += 1
                continue
            changed_slots_count += 1
            if len(slot_differences) < 100:
                proc_name = (
                    (left_emps[0]["process_name"] if left_emps else None)
                    or (right_emps[0]["process_name"] if right_emps else None)
                    or f"Process #{pid}"
                )
                slot_differences.append(
                    {
                        "date": dt_str,
                        "process_id": pid,
                        "process_name": proc_name,
                        "left_employees": [e["employee_name"] for e in left_emps],
                        "right_employees": [e["employee_name"] for e in right_emps],
                    }
                )

        all_emp_ids = sorted(
            set(left["_working_by_emp"].keys()) | set(right["_working_by_emp"].keys())
        )
        emp_names = {**left["_emp_names"], **right["_emp_names"]}
        emp_codes = {**left["_emp_codes"], **right["_emp_codes"]}

        employee_comparison = [
            {
                "employee_id": eid,
                "employee_code": emp_codes.get(eid, ""),
                "employee_name": emp_names.get(eid, f"Employee #{eid}"),
                "left_working_days": left["_working_by_emp"].get(eid, 0),
                "right_working_days": right["_working_by_emp"].get(eid, 0),
                "delta_working_days": right["_working_by_emp"].get(eid, 0)
                - left["_working_by_emp"].get(eid, 0),
                "left_weekend_days": left["_weekend_by_emp"].get(eid, 0),
                "right_weekend_days": right["_weekend_by_emp"].get(eid, 0),
            }
            for eid in all_emp_ids
        ]

        def _public_view(m: dict[str, Any]) -> dict[str, Any]:
            return {k: v for k, v in m.items() if not k.startswith("_")}

        deltas = {
            "coverage_pct_delta": round(right["coverage_pct"] - left["coverage_pct"], 2),
            "assigned_staff_delta": right["total_assigned_staff"] - left["total_assigned_staff"],
            "shortage_delta": right["total_shortage"] - left["total_shortage"],
            "workload_spread_delta": right["workload_spread"] - left["workload_spread"],
            "workload_stddev_delta": round(
                right["workload_stddev"] - left["workload_stddev"], 2
            ),
            "weekend_shifts_delta": right["weekend_working_shifts"]
            - left["weekend_working_shifts"],
        }

        return {
            "left_roster": _public_view(left),
            "right_roster": _public_view(right),
            "deltas": deltas,
            "identical_slots_count": identical_slots_count,
            "changed_slots_count": changed_slots_count,
            "slot_differences": slot_differences,
            "employee_comparison": employee_comparison,
            "message": (
                f"Compared Roster #{left_roster_id} vs Roster #{right_roster_id}: "
                f"{changed_slots_count} day-process slot difference(s) found."
            ),
        }
    except (RosterNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error comparing rosters %s and %s", left_roster_id, right_roster_id)
        raise RuntimeError("Failed to compare rosters from the database.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def _simulate_strategy_month(
    db: Session,
    *,
    roster_id: int,
    month: int,
    year: int,
    strategy_key: str,
    strategy_label: str,
    fair_weekly_offs: bool,
    use_preferences: bool,
) -> dict[str, Any]:
    """
    Run an in-memory monthly allocation simulation using a specific fairness/weekly-off/
    preference configuration without writing to roster_entries.
    """
    _, total_days = calendar.monthrange(year, month)
    prefs_map = _fetch_preferences_map(db) if use_preferences else {}

    allocation_history: dict[int, dict[str, Any]] = {}
    emp_working_days: dict[int, int] = defaultdict(int)
    emp_weekend_days: dict[int, int] = defaultdict(int)
    emp_names: dict[int, str] = {}
    weekly_off_counters: dict[tuple[int, tuple[int, int]], int] = defaultdict(int)
    weekend_off_target_rotation: dict[int, int] = defaultdict(int)
    slot_assignments: dict[tuple[str, int], list[int]] = {}

    total_required = 0
    total_assigned = 0
    total_shortage = 0
    pref_hits = 0
    pref_checks = 0
    avoid_hits = 0

    for day in range(1, total_days + 1):
        current_date = date(year, month, day)
        iso_year, iso_week, _ = current_date.isocalendar()
        pg_dow = _to_postgres_weekday(current_date)
        is_weekend = pg_dow in (0, 6)

        operational_processes = _get_operational_processes_for_date(db, current_date)
        if not operational_processes:
            continue

        process_data_list = _get_process_allocation_data(
            db,
            operational_processes,
            current_date,
            resolved_roster_id=roster_id,
            ignore_existing_working=True,
        )
        for proc in process_data_list:
            for emp in proc["eligible_employees"]:
                emp_names[int(emp["employee_id"])] = emp["full_name"]

        workload_metrics = _get_employee_workload_metrics(
            db,
            current_date,
            target_roster_id=None,
            allocation_history=allocation_history,
        )

        # In fair_rotating_offs mode, reserve equitable rest days per ISO week so nobody
        # works 7 consecutive days or hogs/suffers all weekend shifts when backups exist.
        if fair_weekly_offs:
            adjusted_process_list: list[dict[str, Any]] = []
            for proc in process_data_list:
                req = int(proc["required_staff"])
                cands = list(proc["eligible_employees"])
                if len(cands) > req:
                    def _rest_priority(e: dict[str, Any]) -> tuple:
                        eid = int(e["employee_id"])
                        wk_key = (eid, (iso_year, iso_week))
                        worked_this_week = weekly_off_counters.get(wk_key, 0)
                        streak = int((workload_metrics.get(eid) or {}).get("consecutive_working_days", 0))
                        # Employees with max streak >= 5 or highest weekly shifts or most weekend work
                        # should get a rotating weekly off first (so keep them OUT of today's pool
                        # ONLY down to req staff).
                        return (
                            -(1 if streak >= 5 else 0),
                            -(worked_this_week),
                            -(emp_weekend_days.get(eid, 0) if is_weekend else 0),
                            -((eid + iso_week) % 7 == pg_dow),
                            eid,
                        )

                    # Candidates NOT needing rest stay; those highest needing rest are given off
                    # as long as remaining >= required_staff
                    by_rest_need = sorted(cands, key=_rest_priority)
                    max_can_rest = len(cands) - req
                    rest_given = 0
                    kept: list[dict[str, Any]] = []
                    for c in by_rest_need:
                        eid = int(c["employee_id"])
                        streak = int((workload_metrics.get(eid) or {}).get("consecutive_working_days", 0))
                        needs_rest = (
                            streak >= 5
                            or (is_weekend and emp_weekend_days.get(eid, 0) > min((emp_weekend_days.get(int(x["employee_id"]), 0) for x in cands), default=0))
                            or ((eid + iso_week) % 7 == pg_dow)
                        )
                        if rest_given < max_can_rest and needs_rest:
                            rest_given += 1
                            weekend_off_target_rotation[eid] += 1
                        else:
                            kept.append(c)
                    filtered_cands = kept
                else:
                    filtered_cands = cands
                adjusted_process_list.append({**proc, "eligible_employees": filtered_cands})
            effective_process_list = adjusted_process_list
        else:
            effective_process_list = process_data_list

        # Build adjusted workload_metrics ranking cleanly when preference weighting enabled
        effective_metrics = dict(workload_metrics)
        if use_preferences:
            for proc in effective_process_list:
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
            effective_process_list,
            effective_metrics,
        )

        allocations_for_day: list[dict[str, Any]] = []
        for proc in effective_process_list:
            pid = int(proc["process_id"])
            req = int(proc["required_staff"])
            assigned_emps = assigned_by_process.get(pid, [])
            total_required += req
            total_assigned += len(assigned_emps)
            total_shortage += max(0, req - len(assigned_emps))
            slot_assignments[(current_date.isoformat(), pid)] = sorted(
                int(e["employee_id"]) for e in assigned_emps
            )
            for ae in assigned_emps:
                eid = int(ae["employee_id"])
                emp_working_days[eid] += 1
                weekly_off_counters[(eid, (iso_year, iso_week))] += 1
                if is_weekend:
                    emp_weekend_days[eid] += 1
                if eid in prefs_map:
                    pref_checks += 1
                    p = prefs_map[eid]
                    if p["preferred_process_id"] in (None, pid) and pg_dow not in p["avoid_days"]:
                        pref_hits += 1
                    if pg_dow in p["avoid_days"]:
                        avoid_hits += 1

            allocations_for_day.append(
                {
                    "process_id": pid,
                    "assigned_employees": assigned_emps,
                }
            )

        _update_allocation_history(
            allocation_history,
            current_date,
            {"allocations": allocations_for_day},
        )

    all_emps = sorted(set(emp_names.keys()) | set(emp_working_days.keys()))
    counts = [emp_working_days.get(eid, 0) for eid in all_emps]
    min_days = min(counts) if counts else 0
    max_days = max(counts) if counts else 0
    mean_days = sum(counts) / len(counts) if counts else 0.0
    stddev = round(
        math.sqrt(sum((c - mean_days) ** 2 for c in counts) / len(counts)) if counts else 0.0,
        2,
    )
    weekend_counts = [emp_weekend_days.get(eid, 0) for eid in all_emps]
    weekend_spread = (max(weekend_counts) - min(weekend_counts)) if weekend_counts else 0
    coverage_pct = (
        round((total_assigned / total_required) * 100.0, 2) if total_required > 0 else 100.0
    )
    pref_fit_pct = (
        round((pref_hits / pref_checks) * 100.0, 1) if pref_checks > 0 else 100.0
    )

    return {
        "strategy_key": strategy_key,
        "strategy_label": strategy_label,
        "total_required_staff": total_required,
        "total_assigned_staff": total_assigned,
        "total_shortage": total_shortage,
        "coverage_pct": coverage_pct,
        "unique_employees_scheduled": sum(1 for c in counts if c > 0),
        "min_working_days": min_days,
        "max_working_days": max_days,
        "workload_spread": max_days - min_days,
        "workload_stddev": stddev,
        "weekend_working_shifts": sum(weekend_counts),
        "weekend_shift_spread": weekend_spread,
        "preference_fit_pct": pref_fit_pct,
        "avoid_day_hits": avoid_hits,
        "_slot_assignments": slot_assignments,
        "_emp_working_days": dict(emp_working_days),
        "_emp_weekend_days": dict(emp_weekend_days),
        "_emp_names": emp_names,
    }


def compare_monthly_allocation_strategies(
    db: Session,
    *,
    roster_id: int | None = None,
    month: int | None = None,
    year: int | None = None,
) -> dict[str, Any]:
    """
    Compare 3 alternative monthly auto-generation strategies (Baseline Fairness,
    Fair Rotating Weekly Offs, Preference-Weighted Fairness) in memory for planning
    evaluation before generating entries.
    """
    if db is None:
        raise ValueError("Database session must not be None.")

    caller_had_transaction = db.in_transaction()
    try:
        if roster_id is not None:
            r_row = (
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
            if r_row is None:
                raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")
            target_roster_id = int(r_row["roster_id"])
            target_month = int(r_row["month"])
            target_year = int(r_row["year"])
        else:
            if month is None or year is None:
                raise ValueError("Either roster_id or both month and year are required.")
            r_row = (
                db.execute(
                    text(
                        """
                        SELECT roster_id, month, year, version, status
                        FROM rosters
                        WHERE month = :month
                          AND year = :year
                        ORDER BY
                            CASE LOWER(TRIM(COALESCE(status, '')))
                                WHEN 'draft' THEN 1
                                ELSE 2
                            END ASC,
                            version DESC,
                            roster_id DESC
                        LIMIT 1
                        """
                    ),
                    {"month": month, "year": year},
                )
                .mappings()
                .first()
            )
            if r_row is None:
                raise DraftRosterRequiredError(
                    f"No roster found for {year:04d}-{month:02d}. Create a Draft roster first."
                )
            target_roster_id = int(r_row["roster_id"])
            target_month = int(r_row["month"])
            target_year = int(r_row["year"])

        baseline = _simulate_strategy_month(
            db,
            roster_id=target_roster_id,
            month=target_month,
            year=target_year,
            strategy_key="baseline_fairness",
            strategy_label="Baseline Workload Fairness",
            fair_weekly_offs=False,
            use_preferences=False,
        )
        rotating = _simulate_strategy_month(
            db,
            roster_id=target_roster_id,
            month=target_month,
            year=target_year,
            strategy_key="fair_rotating_offs",
            strategy_label="Fair Rotating Weekly & Weekend Offs",
            fair_weekly_offs=True,
            use_preferences=False,
        )
        pref_weighted = _simulate_strategy_month(
            db,
            roster_id=target_roster_id,
            month=target_month,
            year=target_year,
            strategy_key="preference_weighted",
            strategy_label="Preference-Weighted + Rotating Offs",
            fair_weekly_offs=True,
            use_preferences=True,
        )

        strategies_raw = [baseline, rotating, pref_weighted]
        base_slots = baseline["_slot_assignments"]
        all_emp_ids = sorted(
            set(baseline["_emp_names"].keys())
            | set(rotating["_emp_names"].keys())
            | set(pref_weighted["_emp_names"].keys())
        )
        merged_names = {
            **baseline["_emp_names"],
            **rotating["_emp_names"],
            **pref_weighted["_emp_names"],
        }

        strategies_public: list[dict[str, Any]] = []
        for s in strategies_raw:
            diff_slots = sum(
                1
                for k in set(base_slots.keys()) | set(s["_slot_assignments"].keys())
                if base_slots.get(k, []) != s["_slot_assignments"].get(k, [])
            )
            pub = {k: v for k, v in s.items() if not k.startswith("_")}
            pub["diff_slots_vs_baseline"] = diff_slots
            strategies_public.append(pub)

        employee_breakdown = [
            {
                "employee_id": eid,
                "employee_name": merged_names.get(eid, f"Employee #{eid}"),
                "baseline_days": baseline["_emp_working_days"].get(eid, 0),
                "rotating_days": rotating["_emp_working_days"].get(eid, 0),
                "preference_days": pref_weighted["_emp_working_days"].get(eid, 0),
                "baseline_weekends": baseline["_emp_weekend_days"].get(eid, 0),
                "rotating_weekends": rotating["_emp_weekend_days"].get(eid, 0),
                "preference_weekends": pref_weighted["_emp_weekend_days"].get(eid, 0),
            }
            for eid in all_emp_ids
        ]

        return {
            "roster_id": target_roster_id,
            "month": target_month,
            "year": target_year,
            "strategies": strategies_public,
            "employee_breakdown": employee_breakdown,
            "message": (
                f"Simulated 3 scheduling strategies for {target_year:04d}-{target_month:02d} "
                f"(Roster #{target_roster_id})."
            ),
        }
    except (RosterNotFoundError, DraftRosterRequiredError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error comparing strategies")
        raise RuntimeError("Failed to compare scheduling strategies.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


# =============================================================================
# Step 3: Fair Weekly Off Equity & Round-Robin Weekly Off Balancer
# =============================================================================


def get_weekly_off_equity_report(
    db: Session,
    roster_id: int,
    *,
    process_id: int | None = None,
) -> dict[str, Any]:
    """
    Analyze scheduled working days, weekend shifts, unscheduled/weekly-off rest days,
    and maximum consecutive work streaks across all active & scheduled employees in a roster
    (optionally scoped to a specific process_id).
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if not isinstance(roster_id, int) or isinstance(roster_id, bool) or roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")
    if process_id is not None and (not isinstance(process_id, int) or isinstance(process_id, bool) or process_id <= 0):
        raise ValueError("process_id must be a positive integer.")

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

        month = int(roster_row["month"])
        year = int(roster_row["year"])
        _, total_days = calendar.monthrange(year, month)
        month_start = date(year, month, 1)
        month_end = date(year, month, total_days)

        weekend_dates = {
            date(year, month, d)
            for d in range(1, total_days + 1)
            if _to_postgres_weekday(date(year, month, d)) in (0, 6)
        }

        entry_params: dict[str, Any] = {"roster_id": roster_id}
        proc_clause = ""
        if process_id is not None:
            proc_clause = " AND ea.process_id = :process_id"
            entry_params["process_id"] = process_id

        entry_rows = (
            db.execute(
                text(
                    f"""
                    SELECT re.employee_id, re.roster_date, re.schedule_status,
                           e.employee_code, e.full_name
                    FROM roster_entries re
                    INNER JOIN employees e ON e.employee_id = re.employee_id
                    INNER JOIN employee_assignments ea ON ea.assignment_id = re.assignment_id
                    WHERE re.roster_id = :roster_id
                      {proc_clause}
                    ORDER BY re.roster_date ASC
                    """
                ),
                entry_params,
            )
            .mappings()
            .all()
        )

        emp_info: dict[int, dict[str, str]] = {}
        if not entry_rows:
            emp_rows = (
                db.execute(
                    text(
                        """
                        SELECT DISTINCT e.employee_id, e.employee_code, e.full_name
                        FROM employees e
                        INNER JOIN employee_assignments ea ON ea.employee_id = e.employee_id
                        WHERE LOWER(TRIM(COALESCE(e.status, ''))) = 'active'
                          AND LOWER(TRIM(COALESCE(ea.status, ''))) = 'active'
                          AND ea.start_date <= :month_end
                          AND (ea.end_date IS NULL OR ea.end_date >= :month_start)
                        ORDER BY e.employee_id ASC
                        """
                    ),
                    {"month_start": month_start, "month_end": month_end},
                )
                .mappings()
                .all()
            )
            emp_info = {
                int(r["employee_id"]): {
                    "employee_code": r["employee_code"],
                    "full_name": r["full_name"],
                }
                for r in emp_rows
            }
        working_dates_by_emp: dict[int, set[date]] = defaultdict(set)
        explicit_wo_by_emp: dict[int, set[date]] = defaultdict(set)
        leave_or_holiday_by_emp: dict[int, set[date]] = defaultdict(set)

        for r in entry_rows:
            eid = int(r["employee_id"])
            emp_info.setdefault(
                eid,
                {"employee_code": r["employee_code"], "full_name": r["full_name"]},
            )
            dt: date = r["roster_date"]
            st = _normalize_status(r.get("schedule_status"))
            if st == "working":
                working_dates_by_emp[eid].add(dt)
            elif st == "weekly off":
                explicit_wo_by_emp[eid].add(dt)
            else:
                leave_or_holiday_by_emp[eid].add(dt)

        employee_metrics: list[dict[str, Any]] = []
        for eid in sorted(emp_info.keys()):
            w_dates = working_dates_by_emp.get(eid, set())
            wo_dates = explicit_wo_by_emp.get(eid, set())
            other_off = leave_or_holiday_by_emp.get(eid, set())
            rest_days = total_days - len(w_dates) - len(other_off)
            weekend_working = len(w_dates & weekend_dates)
            weekend_offs = len(weekend_dates) - len((w_dates | other_off) & weekend_dates)

            max_streak = 0
            streak = 0
            for d in range(1, total_days + 1):
                if date(year, month, d) in w_dates:
                    streak += 1
                    max_streak = max(max_streak, streak)
                else:
                    streak = 0

            employee_metrics.append(
                {
                    "employee_id": eid,
                    "employee_code": emp_info[eid]["employee_code"],
                    "employee_name": emp_info[eid]["full_name"],
                    "working_days": len(w_dates),
                    "explicit_weekly_off_entries": len(wo_dates),
                    "total_rest_days": max(0, rest_days),
                    "weekend_working_days": weekend_working,
                    "weekend_off_days": max(0, weekend_offs),
                    "max_consecutive_working_days": max_streak,
                }
            )

        rest_counts = [m["total_rest_days"] for m in employee_metrics]
        wknd_counts = [m["weekend_off_days"] for m in employee_metrics]
        rest_spread = (max(rest_counts) - min(rest_counts)) if rest_counts else 0
        wknd_spread = (max(wknd_counts) - min(wknd_counts)) if wknd_counts else 0
        max_streak_team = max((m["max_consecutive_working_days"] for m in employee_metrics), default=0)

        penalty = rest_spread * 8 + wknd_spread * 10 + max(0, max_streak_team - 6) * 8
        equity_score = max(0, min(100, 100 - penalty))

        return {
            "roster_id": roster_id,
            "month": month,
            "year": year,
            "total_days": total_days,
            "total_weekend_days": len(weekend_dates),
            "rest_day_spread": rest_spread,
            "weekend_off_spread": wknd_spread,
            "max_team_consecutive_days": max_streak_team,
            "equity_score": equity_score,
            "fairness_status": "Balanced" if equity_score >= 75 else "Needs Rebalancing",
            "employees": employee_metrics,
            "message": f"Computed weekly-off fairness equity (score {equity_score}/100) for Roster #{roster_id}.",
        }
    except (RosterNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error computing weekly off equity for roster_id=%s", roster_id)
        raise RuntimeError("Failed to analyze weekly off equity from the database.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


_WEEKDAY_LABELS = [
    "Sunday",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
]


def balance_team_weekly_offs(
    db: Session,
    *,
    effective_from: date | datetime | str,
    pod_id: int | None = None,
    process_id: int | None = None,
    weekly_offs_per_week: int = 1,
    apply: bool = False,
) -> dict[str, Any]:
    """
    Distribute recurring weekly-off days round-robin across active employees
    (rotating through Sunday..Saturday so weekend and weekday coverage remains balanced).
    When apply=True, closes prior open-ended availability rules cleanly and writes
    balanced weekly availability rules starting at effective_from.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if weekly_offs_per_week not in (1, 2):
        raise ValueError("weekly_offs_per_week must be 1 or 2.")

    parsed_eff_from = _parse_roster_date(effective_from)
    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None

    try:
        clauses = ["LOWER(TRIM(COALESCE(e.status, ''))) = 'active'"]
        params: dict[str, Any] = {"eff_from": parsed_eff_from}
        if pod_id is not None:
            clauses.append("e.pod_id = :pod_id")
            params["pod_id"] = pod_id
        if process_id is not None:
            clauses.append(
                """
                EXISTS (
                    SELECT 1 FROM employee_assignments ea
                    WHERE ea.employee_id = e.employee_id
                      AND ea.process_id = :process_id
                      AND LOWER(TRIM(COALESCE(ea.status, ''))) = 'active'
                      AND ea.start_date <= :eff_from
                      AND (ea.end_date IS NULL OR ea.end_date >= :eff_from)
                )
                """
            )
            params["process_id"] = process_id

        emp_rows = (
            db.execute(
                text(
                    f"""
                    SELECT e.employee_id, e.employee_code, e.full_name, e.pod_id
                    FROM employees e
                    WHERE {" AND ".join(clauses)}
                    ORDER BY e.employee_id ASC
                    """
                ),
                params,
            )
            .mappings()
            .all()
        )
        if not emp_rows:
            raise ValueError("No active employees matched the selected filter criteria.")

        daily_available_counts = {dow: 0 for dow in range(7)}
        employee_plans: list[dict[str, Any]] = []

        # Rotate start weekday evenly; if 2 offs/wk pick consecutive pair rotating around the 7-day cycle
        for idx, emp in enumerate(emp_rows):
            eid = int(emp["employee_id"])
            primary_off = idx % 7
            if weekly_offs_per_week == 1:
                off_days = [primary_off]
            else:
                secondary_off = (primary_off + 1) % 7
                off_days = sorted({primary_off, secondary_off})

            for dow in range(7):
                if dow not in off_days:
                    daily_available_counts[dow] += 1

            employee_plans.append(
                {
                    "employee_id": eid,
                    "employee_code": emp["employee_code"],
                    "employee_name": emp["full_name"],
                    "off_days": off_days,
                    "off_day_names": [_WEEKDAY_LABELS[d] for d in off_days],
                }
            )

        if apply:
            savepoint = db.begin_nested()
            prev_day = parsed_eff_from - timedelta(days=1)
            for plan in employee_plans:
                eid = plan["employee_id"]
                off_set = set(plan["off_days"])

                # Remove any rules already starting on/after effective_from and cap open prior rules cleanly
                db.execute(
                    text(
                        """
                        DELETE FROM employee_availability
                        WHERE employee_id = :eid
                          AND effective_from >= :eff_from
                        """
                    ),
                    {"eid": eid, "eff_from": parsed_eff_from},
                )
                db.execute(
                    text(
                        """
                        UPDATE employee_availability
                        SET effective_to = :prev_day
                        WHERE employee_id = :eid
                          AND effective_from < :eff_from
                          AND (effective_to IS NULL OR effective_to >= :eff_from)
                        """
                    ),
                    {"eid": eid, "eff_from": parsed_eff_from, "prev_day": prev_day},
                )

                for dow in range(7):
                    atype = "Weekly Off" if dow in off_set else "Available"
                    db.execute(
                        text(
                            """
                            INSERT INTO employee_availability (
                                employee_id, day_of_week, availability_type, effective_from, effective_to
                            )
                            VALUES (:eid, :dow, :atype, :eff_from, NULL)
                            """
                        ),
                        {
                            "eid": eid,
                            "dow": dow,
                            "atype": atype,
                            "eff_from": parsed_eff_from,
                        },
                    )
            savepoint.commit()
            if not caller_had_transaction:
                db.commit()

        return {
            "applied": bool(apply),
            "effective_from": parsed_eff_from.isoformat(),
            "weekly_offs_per_week": weekly_offs_per_week,
            "employee_count": len(employee_plans),
            "daily_available_coverage": [
                {
                    "day_of_week": dow,
                    "day_name": _WEEKDAY_LABELS[dow],
                    "available_employees": daily_available_counts[dow],
                    "weekly_off_employees": len(employee_plans) - daily_available_counts[dow],
                }
                for dow in range(7)
            ],
            "employee_plans": employee_plans,
            "message": (
                f"Applied balanced weekly off schedule ({weekly_offs_per_week} day(s)/week) "
                f"for {len(employee_plans)} employee(s) effective {parsed_eff_from.isoformat()}."
                if apply
                else f"Generated preview of balanced weekly offs for {len(employee_plans)} employee(s)."
            ),
        }
    except ValueError:
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        raise
    except SQLAlchemyError as exc:
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        logger.exception("Database error balancing weekly offs")
        raise RuntimeError("Failed to distribute weekly offs cleanly.") from exc
    finally:
        if not apply and not caller_had_transaction and db.in_transaction():
            db.rollback()


# =============================================================================
# Step 4: Employee Scheduling Preferences CRUD
# =============================================================================


class PreferenceResourceNotFoundError(LookupError):
    """Raised when an employee, process, or preference record does not exist."""


def _validate_weekday_list(raw_days: Any, field_name: str) -> list[int]:
    if raw_days is None:
        return []
    if not isinstance(raw_days, list):
        raise ValueError(f"{field_name} must be a list of integers (0=Sunday..6=Saturday).")
    cleaned: set[int] = set()
    for val in raw_days:
        if not isinstance(val, int) or isinstance(val, bool) or val < 0 or val > 6:
            raise ValueError(f"{field_name} values must be integers between 0 and 6.")
        cleaned.add(val)
    return sorted(cleaned)


def _serialize_preference_row(row: dict[str, Any]) -> dict[str, Any]:
    pref_off = _decode_json_list(row.get("preferred_off_days"))
    avoid = _decode_json_list(row.get("avoid_days"))
    return {
        "preference_id": int(row["preference_id"]),
        "employee_id": int(row["employee_id"]),
        "employee_code": row.get("employee_code"),
        "employee_name": row.get("employee_name"),
        "employee_status": row.get("employee_status"),
        "preferred_process_id": (
            int(row["preferred_process_id"])
            if row.get("preferred_process_id") is not None
            else None
        ),
        "preferred_process_name": row.get("preferred_process_name"),
        "preferred_shift_start": (
            row["preferred_shift_start"].isoformat()
            if row.get("preferred_shift_start") is not None
            else None
        ),
        "preferred_shift_end": (
            row["preferred_shift_end"].isoformat()
            if row.get("preferred_shift_end") is not None
            else None
        ),
        "preferred_off_days": pref_off,
        "preferred_off_day_names": [_WEEKDAY_LABELS[d] for d in pref_off if 0 <= d <= 6],
        "avoid_days": avoid,
        "avoid_day_names": [_WEEKDAY_LABELS[d] for d in avoid if 0 <= d <= 6],
        "max_consecutive_days": int(row.get("max_consecutive_days") or 5),
        "notes": row.get("notes"),
        "updated_at": (
            row["updated_at"].isoformat() if row.get("updated_at") is not None else None
        ),
    }


def list_employee_preferences(
    db: Session,
    *,
    search: str | None = None,
    employee_id: int | None = None,
    preferred_process_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """List saved employee scheduling preferences with pagination and filters."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if page < 1 or page_size < 1 or page_size > 200:
        raise ValueError("Invalid pagination parameters.")

    caller_had_transaction = db.in_transaction()
    try:
        clauses = ["1=1"]
        params: dict[str, Any] = {}
        if employee_id is not None:
            clauses.append("ep.employee_id = :employee_id")
            params["employee_id"] = employee_id
        if preferred_process_id is not None:
            clauses.append("ep.preferred_process_id = :preferred_process_id")
            params["preferred_process_id"] = preferred_process_id
        if search is not None and search.strip():
            clauses.append(
                "(e.full_name ILIKE :q OR e.employee_code ILIKE :q OR COALESCE(ep.notes, '') ILIKE :q)"
            )
            params["q"] = f"%{search.strip()}%"

        where_sql = " AND ".join(clauses)
        total_count = int(
            db.execute(
                text(
                    f"""
                    SELECT COUNT(*)
                    FROM employee_preferences ep
                    INNER JOIN employees e ON e.employee_id = ep.employee_id
                    WHERE {where_sql}
                    """
                ),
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
                        ep.preference_id,
                        ep.employee_id,
                        e.employee_code,
                        e.full_name AS employee_name,
                        e.status AS employee_status,
                        ep.preferred_process_id,
                        p.process_name AS preferred_process_name,
                        ep.preferred_shift_start,
                        ep.preferred_shift_end,
                        ep.preferred_off_days,
                        ep.avoid_days,
                        ep.max_consecutive_days,
                        ep.notes,
                        ep.updated_at
                    FROM employee_preferences ep
                    INNER JOIN employees e ON e.employee_id = ep.employee_id
                    LEFT JOIN processes p ON p.process_id = ep.preferred_process_id
                    WHERE {where_sql}
                    ORDER BY e.full_name ASC, ep.preference_id ASC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {**params, "limit": page_size, "offset": offset},
            )
            .mappings()
            .all()
        )

        items = [_serialize_preference_row(dict(r)) for r in rows]
        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": total_count > 0 and page > 1,
            "items": items,
            "message": f"Retrieved {len(items)} employee preference record(s).",
        }
    except ValueError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error listing employee preferences")
        raise RuntimeError("Failed to list employee preferences.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def get_employee_preference(db: Session, employee_id: int) -> dict[str, Any]:
    """Retrieve one employee's scheduling preference record (or raise 404)."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if employee_id <= 0:
        raise ValueError("employee_id must be a positive integer.")

    caller_had_transaction = db.in_transaction()
    try:
        emp_exists = db.execute(
            text("SELECT employee_id FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id},
        ).first()
        if emp_exists is None:
            raise PreferenceResourceNotFoundError(f"Employee ID {employee_id} was not found.")

        row = (
            db.execute(
                text(
                    """
                    SELECT
                        ep.preference_id,
                        ep.employee_id,
                        e.employee_code,
                        e.full_name AS employee_name,
                        e.status AS employee_status,
                        ep.preferred_process_id,
                        p.process_name AS preferred_process_name,
                        ep.preferred_shift_start,
                        ep.preferred_shift_end,
                        ep.preferred_off_days,
                        ep.avoid_days,
                        ep.max_consecutive_days,
                        ep.notes,
                        ep.updated_at
                    FROM employee_preferences ep
                    INNER JOIN employees e ON e.employee_id = ep.employee_id
                    LEFT JOIN processes p ON p.process_id = ep.preferred_process_id
                    WHERE ep.employee_id = :eid
                    """
                ),
                {"eid": employee_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise PreferenceResourceNotFoundError(
                f"No scheduling preferences configured for employee ID {employee_id}."
            )
        return _serialize_preference_row(dict(row))
    except (PreferenceResourceNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching preference for employee_id=%s", employee_id)
        raise RuntimeError("Failed to fetch employee preference.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def upsert_employee_preference(
    db: Session,
    *,
    employee_id: int,
    preferred_process_id: int | None = None,
    preferred_shift_start: time | None = None,
    preferred_shift_end: time | None = None,
    preferred_off_days: list[int] | None = None,
    avoid_days: list[int] | None = None,
    max_consecutive_days: int = 5,
    notes: str | None = None,
) -> dict[str, Any]:
    """Create or update an employee's scheduling preferences atomically."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if employee_id <= 0:
        raise ValueError("employee_id must be a positive integer.")
    if preferred_process_id is not None and preferred_process_id <= 0:
        raise ValueError("preferred_process_id must be a positive integer.")
    if (
        preferred_shift_start is not None
        and preferred_shift_end is not None
        and preferred_shift_end <= preferred_shift_start
    ):
        raise ValueError("preferred_shift_end must be greater than preferred_shift_start.")
    if not isinstance(max_consecutive_days, int) or isinstance(max_consecutive_days, bool) or max_consecutive_days < 1 or max_consecutive_days > 7:
        raise ValueError("max_consecutive_days must be between 1 and 7.")

    clean_off_days = _validate_weekday_list(preferred_off_days, "preferred_off_days")
    clean_avoid_days = _validate_weekday_list(avoid_days, "avoid_days")
    clean_notes = notes.strip() if isinstance(notes, str) and notes.strip() else None

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        savepoint = db.begin_nested()
        emp = db.execute(
            text("SELECT employee_id FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id},
        ).first()
        if emp is None:
            raise PreferenceResourceNotFoundError(f"Employee ID {employee_id} was not found.")

        if preferred_process_id is not None:
            proc = db.execute(
                text("SELECT process_id FROM processes WHERE process_id = :pid"),
                {"pid": preferred_process_id},
            ).first()
            if proc is None:
                raise PreferenceResourceNotFoundError(
                    f"Preferred Process ID {preferred_process_id} was not found."
                )

        db.execute(
            text(
                """
                INSERT INTO employee_preferences (
                    employee_id,
                    preferred_process_id,
                    preferred_shift_start,
                    preferred_shift_end,
                    preferred_off_days,
                    avoid_days,
                    max_consecutive_days,
                    notes,
                    updated_at
                )
                VALUES (
                    :eid,
                    :pid,
                    :sstart,
                    :send,
                    CAST(:off_days AS jsonb),
                    CAST(:avoid_days AS jsonb),
                    :max_cons,
                    :notes,
                    CURRENT_TIMESTAMP
                )
                ON CONFLICT (employee_id) DO UPDATE SET
                    preferred_process_id = EXCLUDED.preferred_process_id,
                    preferred_shift_start = EXCLUDED.preferred_shift_start,
                    preferred_shift_end = EXCLUDED.preferred_shift_end,
                    preferred_off_days = EXCLUDED.preferred_off_days,
                    avoid_days = EXCLUDED.avoid_days,
                    max_consecutive_days = EXCLUDED.max_consecutive_days,
                    notes = EXCLUDED.notes,
                    updated_at = CURRENT_TIMESTAMP
                """
            ),
            {
                "eid": employee_id,
                "pid": preferred_process_id,
                "sstart": preferred_shift_start,
                "send": preferred_shift_end,
                "off_days": json.dumps(clean_off_days),
                "avoid_days": json.dumps(clean_avoid_days),
                "max_cons": max_consecutive_days,
                "notes": clean_notes,
            },
        )
        savepoint.commit()
        if not caller_had_transaction:
            db.commit()

        saved = get_employee_preference(db, employee_id)
        saved["message"] = f"Saved scheduling preferences for {saved['employee_name']}."
        return saved
    except (PreferenceResourceNotFoundError, ValueError):
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        logger.exception("Database error saving preference for employee_id=%s", employee_id)
        raise RuntimeError("Failed to save employee preference.") from exc


def delete_employee_preference(db: Session, employee_id: int) -> dict[str, Any]:
    """Remove an employee's scheduling preference record."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if employee_id <= 0:
        raise ValueError("employee_id must be a positive integer.")

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        savepoint = db.begin_nested()
        deleted = (
            db.execute(
                text(
                    """
                    DELETE FROM employee_preferences
                    WHERE employee_id = :eid
                    RETURNING preference_id, employee_id
                    """
                ),
                {"eid": employee_id},
            )
            .mappings()
            .first()
        )
        if deleted is None:
            raise PreferenceResourceNotFoundError(
                f"No preference record found for employee ID {employee_id}."
            )
        savepoint.commit()
        if not caller_had_transaction:
            db.commit()
        return {
            "preference_id": int(deleted["preference_id"]),
            "employee_id": int(deleted["employee_id"]),
            "message": f"Deleted scheduling preferences for employee #{employee_id}.",
        }
    except (PreferenceResourceNotFoundError, ValueError):
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        logger.exception("Database error deleting preference for employee_id=%s", employee_id)
        raise RuntimeError("Failed to delete employee preference.") from exc


# =============================================================================
# Step 5: Automatic Draft Roster Regeneration & Notification Emission
# =============================================================================


def emit_roster_notification(
    db: Session,
    *,
    roster_id: int | None = None,
    employee_id: int | None = None,
    severity: str = "info",
    event_type: str,
    title: str,
    message: str,
) -> dict[str, Any]:
    """Insert a persisted roster_notifications record inside the active transaction."""
    clean_sev = str(severity or "info").strip().lower()
    if clean_sev not in {"info", "warning", "critical"}:
        clean_sev = "info"

    row = (
        db.execute(
            text(
                """
                INSERT INTO roster_notifications (
                    roster_id, employee_id, severity, event_type, title, message
                )
                VALUES (:rid, :eid, :sev, :etype, :title, :msg)
                RETURNING notification_id, roster_id, employee_id, severity,
                          event_type, title, message, is_read, created_at
                """
            ),
            {
                "rid": roster_id,
                "eid": employee_id,
                "sev": clean_sev,
                "etype": event_type[:60],
                "title": title[:200],
                "msg": message,
            },
        )
        .mappings()
        .one()
    )
    return {
        "notification_id": int(row["notification_id"]),
        "roster_id": int(row["roster_id"]) if row["roster_id"] is not None else None,
        "employee_id": int(row["employee_id"]) if row["employee_id"] is not None else None,
        "severity": row["severity"],
        "event_type": row["event_type"],
        "title": row["title"],
        "message": row["message"],
        "is_read": bool(row["is_read"]),
        "created_at": row["created_at"].isoformat() if row["created_at"] is not None else None,
    }


def reconcile_rosters_after_unavailability(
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
    """
    Detect Working roster_entries invalidated by an Approved leave, Approved comp-off,
    or Weekly Off availability change:
    - On Draft rosters (when auto_regenerate=True): updates each conflicted Working entry
      to new_entry_status, assigns the best eligible backup employee as Working with full
      CREATE/UPDATE audit trails (changed_by='auto_regenerator'), and tracks unfilled shortages.
    - On Published / Pending / Approved rosters: leaves entries untouched and emits a
      critical/warning notification alert so operations can perform an emergency amendment.
    """
    clauses = [
        "re.employee_id = :eid",
        "LOWER(TRIM(COALESCE(re.schedule_status, ''))) = 'working'",
        "LOWER(TRIM(COALESCE(r.status, 'Draft'))) <> 'archived'",
        "LOWER(TRIM(COALESCE(r.status, 'Draft'))) <> 'finalised'",
    ]
    params: dict[str, Any] = {"eid": employee_id}

    if single_date is not None:
        clauses.append("re.roster_date = :single_date")
        params["single_date"] = single_date
    else:
        if start_date is not None:
            clauses.append("re.roster_date >= :sdate")
            params["sdate"] = start_date
        if end_date is not None:
            clauses.append("re.roster_date <= :edate")
            params["edate"] = end_date
        if target_weekday is not None:
            clauses.append("EXTRACT(DOW FROM re.roster_date)::int = :pg_dow")
            params["pg_dow"] = int(target_weekday)

    where_sql = " AND ".join(clauses)
    affected_rows = (
        db.execute(
            text(
                f"""
                SELECT
                    re.entry_id,
                    re.roster_id,
                    re.roster_date,
                    re.shift_start,
                    re.shift_end,
                    r.status AS roster_status,
                    ea.process_id,
                    p.process_name,
                    e.full_name AS employee_name
                FROM roster_entries re
                INNER JOIN rosters r ON r.roster_id = re.roster_id
                INNER JOIN employee_assignments ea ON ea.assignment_id = re.assignment_id
                INNER JOIN processes p ON p.process_id = ea.process_id
                INNER JOIN employees e ON e.employee_id = re.employee_id
                WHERE {where_sql}
                ORDER BY re.roster_date ASC, re.entry_id ASC
                """
            ),
            params,
        )
        .mappings()
        .all()
    )

    if not affected_rows:
        return {
            "triggered": False,
            "trigger_type": trigger_type,
            "affected_draft_entries": 0,
            "replaced_slots": [],
            "unfilled_shortages": [],
            "published_alerts": [],
            "message": "No active roster entries overlapped the change.",
        }

    replaced_slots: list[dict[str, Any]] = []
    unfilled_shortages: list[dict[str, Any]] = []
    published_alerts: list[dict[str, Any]] = []
    affected_draft_entries = 0

    for row in affected_rows:
        entry_id = int(row["entry_id"])
        rid = int(row["roster_id"])
        r_date: date = row["roster_date"]
        pid = int(row["process_id"])
        proc_name = row["process_name"]
        emp_name = row["employee_name"]
        r_status_norm = _normalize_status(row.get("roster_status"))

        if r_status_norm == "draft":
            affected_draft_entries += 1
            if not auto_regenerate:
                continue

            update_roster_entry(
                db,
                entry_id,
                schedule_status=new_entry_status,
                shift_start=None,
                shift_end=None,
                changed_by="auto_regenerator",
            )

            backups_res = recommend_backup_employees(
                db,
                process_id=pid,
                roster_date=r_date,
                roster_id=rid,
                exclude_employee_ids=[employee_id],
                limit=10,
            )

            chosen_backup: dict[str, Any] | None = None
            for cand in backups_res.get("eligible_backups", []):
                exists_same_assign = db.execute(
                    text(
                        """
                        SELECT 1 FROM roster_entries
                        WHERE roster_id = :rid
                          AND assignment_id = :aid
                          AND roster_date = :rdate
                        LIMIT 1
                        """
                    ),
                    {
                        "rid": rid,
                        "aid": int(cand["assignment_id"]),
                        "rdate": r_date,
                    },
                ).first()
                if exists_same_assign is None:
                    chosen_backup = cand
                    break

            if chosen_backup is not None:
                created_rep = create_roster_entry(
                    db,
                    roster_id=rid,
                    employee_id=int(chosen_backup["employee_id"]),
                    assignment_id=int(chosen_backup["assignment_id"]),
                    roster_date=r_date,
                    schedule_status="Working",
                    shift_start=row["shift_start"],
                    shift_end=row["shift_end"],
                    changed_by="auto_regenerator",
                )
                db.execute(
                    text("UPDATE roster_entries SET is_manual_change = FALSE WHERE entry_id = :eid"),
                    {"eid": int(created_rep["entry_id"])},
                )
                replaced_slots.append(
                    {
                        "roster_id": rid,
                        "date": r_date.isoformat(),
                        "process_id": pid,
                        "process_name": proc_name,
                        "vacated_entry_id": entry_id,
                        "previous_employee_name": emp_name,
                        "replacement_entry_id": int(created_rep["entry_id"]),
                        "replacement_employee_id": int(chosen_backup["employee_id"]),
                        "replacement_employee_name": chosen_backup["full_name"],
                    }
                )
            else:
                unfilled_shortages.append(
                    {
                        "roster_id": rid,
                        "date": r_date.isoformat(),
                        "process_id": pid,
                        "process_name": proc_name,
                        "vacated_entry_id": entry_id,
                        "reason": f"No eligible backup available on {r_date.isoformat()} after {trigger_type}.",
                    }
                )
        else:
            notif = emit_roster_notification(
                db,
                roster_id=rid,
                employee_id=employee_id,
                severity="critical" if r_status_norm == "published" else "warning",
                event_type="PUBLISHED_ROSTER_CONFLICT",
                title=f"Action Needed: {row['roster_status']} Roster #{rid} Conflict",
                message=(
                    f"{emp_name} has a {trigger_type} impacting {proc_name} on "
                    f"{r_date.isoformat()} in {row['roster_status']} Roster #{rid}. "
                    "Use Emergency Amend on the roster page to assign a backup."
                ),
            )
            published_alerts.append(notif)

    summary_parts = []
    if replaced_slots:
        summary_parts.append(f"Auto-reassigned {len(replaced_slots)} Draft slot(s)")
    if unfilled_shortages:
        summary_parts.append(f"{len(unfilled_shortages)} unfilled shortage(s)")
    if published_alerts:
        summary_parts.append(f"{len(published_alerts)} Published/Submitted conflict alert(s) issued")

    return {
        "triggered": True,
        "trigger_type": trigger_type,
        "affected_draft_entries": affected_draft_entries,
        "replaced_slots": replaced_slots,
        "unfilled_shortages": unfilled_shortages,
        "published_alerts": published_alerts,
        "message": "; ".join(summary_parts) if summary_parts else "Draft availability scanned.",
    }


# =============================================================================
# Step 6: Pod Lead & Ops Manager Approval Workflow + Published Roster Amendments
# =============================================================================


def _serialize_approval_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "approval_id": int(row["approval_id"]),
        "roster_id": int(row["roster_id"]),
        "stage": row["stage"],
        "decision": row["decision"],
        "reviewer_name": row.get("reviewer_name"),
        "comments": row.get("comments"),
        "decided_at": row["decided_at"].isoformat() if row.get("decided_at") is not None else None,
        "created_at": row["created_at"].isoformat() if row.get("created_at") is not None else None,
    }


def list_roster_approvals(db: Session, roster_id: int) -> dict[str, Any]:
    """Return roster lifecycle status alongside Pod Lead / Ops Manager review history."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    caller_had_transaction = db.in_transaction()
    try:
        r_row = (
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
        if r_row is None:
            raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")

        approval_rows = (
            db.execute(
                text(
                    """
                    SELECT approval_id, roster_id, stage, decision, reviewer_name,
                           comments, decided_at, created_at
                    FROM roster_approvals
                    WHERE roster_id = :roster_id
                    ORDER BY approval_id DESC
                    """
                ),
                {"roster_id": roster_id},
            )
            .mappings()
            .all()
        )
        return {
            "roster_id": int(r_row["roster_id"]),
            "month": int(r_row["month"]),
            "year": int(r_row["year"]),
            "version": int(r_row["version"]),
            "roster_status": r_row["status"],
            "approvals": [_serialize_approval_row(dict(a)) for a in approval_rows],
            "message": f"Retrieved {len(approval_rows)} approval record(s) for Roster #{roster_id}.",
        }
    except (RosterNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching approvals for roster_id=%s", roster_id)
        raise RuntimeError("Failed to fetch roster approvals.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def submit_roster_for_approval(
    db: Session,
    *,
    roster_id: int,
    submitted_by: str | None = None,
    comments: str | None = None,
) -> dict[str, Any]:
    """Transition a Draft roster to Pending Pod Approval and queue Pod Lead review."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    clean_actor = _normalize_changed_by(submitted_by)
    clean_comments = comments.strip() if isinstance(comments, str) and comments.strip() else None

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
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
        if _normalize_status(row.get("status")) != "draft":
            raise InvalidRosterStatusTransitionError(
                f"Cannot submit Roster #{roster_id} for approval from '{row.get('status')}'. "
                "Only Draft rosters can be submitted for Pod Lead approval."
            )

        updated = (
            db.execute(
                text(
                    """
                    UPDATE rosters
                    SET status = 'Pending Pod Approval'
                    WHERE roster_id = :roster_id
                    RETURNING roster_id, month, year, version, status, generated_at, created_by
                    """
                ),
                {"roster_id": roster_id},
            )
            .mappings()
            .one()
        )
        entry_count = int(
            db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE roster_id = :rid"),
                {"rid": roster_id},
            ).scalar_one()
        )
        approval_row = (
            db.execute(
                text(
                    """
                    INSERT INTO roster_approvals (
                        roster_id, stage, decision, reviewer_name, comments
                    )
                    VALUES (:rid, 'Pod Lead', 'Pending', :actor, :comments)
                    RETURNING approval_id, roster_id, stage, decision, reviewer_name,
                              comments, decided_at, created_at
                    """
                ),
                {"rid": roster_id, "actor": clean_actor, "comments": clean_comments},
            )
            .mappings()
            .one()
        )

        emit_roster_notification(
            db,
            roster_id=roster_id,
            severity="info",
            event_type="APPROVAL_SUBMITTED",
            title=f"Roster #{roster_id} Awaiting Pod Lead Review",
            message=(
                f"Roster #{roster_id} ({int(updated['year']):04d}-{int(updated['month']):02d} "
                f"v{int(updated['version'])}) submitted for Pod Lead approval"
                f"{f' by {clean_actor}' if clean_actor else ''}."
            ),
        )
        savepoint.commit()
        if not caller_had_transaction:
            db.commit()

        meta = _serialize_roster_metadata_row({**dict(updated), "entry_count": entry_count})
        return {
            **meta,
            "previous_status": "Draft",
            "approval": _serialize_approval_row(dict(approval_row)),
            "message": f"Roster #{roster_id} submitted for Pod Lead approval.",
        }
    except (RosterNotFoundError, InvalidRosterStatusTransitionError, ValueError):
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        logger.exception("Database error submitting roster_id=%s for approval", roster_id)
        raise RuntimeError("Failed to submit roster for approval.") from exc


def review_roster_approval_stage(
    db: Session,
    *,
    roster_id: int,
    stage: str,
    decision: str,
    reviewer_name: str | None = None,
    comments: str | None = None,
) -> dict[str, Any]:
    """
    Execute a Pod Lead or Operations Manager review transition:
    - Pod Lead Approve: Pending Pod Approval -> Pending Ops Approval
    - Operations Manager Approve: Pending Ops Approval -> Approved
    - Either Reject: -> Draft (for rework)
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    norm_decision = _normalize_status(decision)
    if norm_decision not in {"approved", "rejected"}:
        raise ValueError("decision must be 'Approved' or 'Rejected'.")
    canonical_decision = "Approved" if norm_decision == "approved" else "Rejected"

    if stage == "Pod Lead":
        expected_status_norm = "pending pod approval"
        next_status_on_approve = "Pending Ops Approval"
    elif stage == "Operations Manager":
        expected_status_norm = "pending ops approval"
        next_status_on_approve = "Approved"
    else:
        raise ValueError("stage must be 'Pod Lead' or 'Operations Manager'.")

    clean_reviewer = _normalize_changed_by(reviewer_name)
    clean_comments = comments.strip() if isinstance(comments, str) and comments.strip() else None

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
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

        previous_status = str(row["status"])
        if _normalize_status(previous_status) != expected_status_norm:
            raise InvalidRosterStatusTransitionError(
                f"{stage} review requires Roster #{roster_id} to be in '{expected_status_norm.title()}' "
                f"status, but it is currently '{previous_status}'."
            )

        target_status = (
            next_status_on_approve if canonical_decision == "Approved" else "Draft"
        )
        updated = (
            db.execute(
                text(
                    """
                    UPDATE rosters
                    SET status = :new_status
                    WHERE roster_id = :roster_id
                    RETURNING roster_id, month, year, version, status, generated_at, created_by
                    """
                ),
                {"new_status": target_status, "roster_id": roster_id},
            )
            .mappings()
            .one()
        )
        entry_count = int(
            db.execute(
                text("SELECT COUNT(*) FROM roster_entries WHERE roster_id = :rid"),
                {"rid": roster_id},
            ).scalar_one()
        )

        # Resolve any matching pending row or insert new decision record cleanly
        db.execute(
            text(
                """
                UPDATE roster_approvals
                SET decision = :decision,
                    reviewer_name = COALESCE(:reviewer, reviewer_name),
                    comments = COALESCE(:comments, comments),
                    decided_at = CURRENT_TIMESTAMP
                WHERE roster_id = :rid
                  AND stage = :stage
                  AND decision = 'Pending'
                """
            ),
            {
                "rid": roster_id,
                "stage": stage,
                "decision": canonical_decision,
                "reviewer": clean_reviewer,
                "comments": clean_comments,
            },
        )
        latest_approval = (
            db.execute(
                text(
                    """
                    INSERT INTO roster_approvals (
                        roster_id, stage, decision, reviewer_name, comments, decided_at
                    )
                    VALUES (:rid, :stage, :decision, :reviewer, :comments, CURRENT_TIMESTAMP)
                    RETURNING approval_id, roster_id, stage, decision, reviewer_name,
                              comments, decided_at, created_at
                    """
                ),
                {
                    "rid": roster_id,
                    "stage": stage,
                    "decision": canonical_decision,
                    "reviewer": clean_reviewer,
                    "comments": clean_comments,
                },
            )
            .mappings()
            .one()
        )

        if canonical_decision == "Approved" and stage == "Pod Lead":
            db.execute(
                text(
                    """
                    INSERT INTO roster_approvals (roster_id, stage, decision)
                    VALUES (:rid, 'Operations Manager', 'Pending')
                    """
                ),
                {"rid": roster_id},
            )

        emit_roster_notification(
            db,
            roster_id=roster_id,
            severity="info" if canonical_decision == "Approved" else "warning",
            event_type=(
                "APPROVAL_STAGE_APPROVED"
                if canonical_decision == "Approved"
                else "APPROVAL_REJECTED"
            ),
            title=f"Roster #{roster_id} {stage} {canonical_decision}",
            message=(
                f"{stage} {canonical_decision.lower()} Roster #{roster_id} -> status is now '{target_status}'."
                + (f" Note: {clean_comments}" if clean_comments else "")
            ),
        )

        savepoint.commit()
        if not caller_had_transaction:
            db.commit()

        meta = _serialize_roster_metadata_row({**dict(updated), "entry_count": entry_count})
        return {
            **meta,
            "previous_status": previous_status,
            "approval": _serialize_approval_row(dict(latest_approval)),
            "message": f"Roster #{roster_id} {stage} review marked {canonical_decision} (now {target_status}).",
        }
    except (RosterNotFoundError, InvalidRosterStatusTransitionError, ValueError):
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        logger.exception("Database error reviewing roster_id=%s stage=%s", roster_id, stage)
        raise RuntimeError("Failed to record roster approval review.") from exc


def amend_published_roster_entry(
    db: Session,
    *,
    roster_id: int,
    entry_id: int,
    reason: str,
    new_employee_id: int | None = None,
    new_assignment_id: int | None = None,
    new_schedule_status: str | None = None,
    shift_start: time | str | None = None,
    shift_end: time | str | None = None,
    changed_by: str | None = None,
) -> dict[str, Any]:
    """
    Perform a controlled post-publish amendment (e.g., emergency backup swap) on a Published
    roster, recording audit snapshots and emitting high-visibility roster notifications.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if roster_id <= 0 or entry_id <= 0:
        raise ValueError("roster_id and entry_id must be positive integers.")
    clean_reason = str(reason or "").strip()
    if not clean_reason:
        raise ValueError("An amendment reason is required when modifying a Published roster.")

    clean_actor = _normalize_changed_by(changed_by) or "ops_admin"
    audit_actor = f"{clean_actor} ({clean_reason})"[:100]

    parsed_start = _parse_optional_shift_time(shift_start, "shift_start")
    parsed_end = _parse_optional_shift_time(shift_end, "shift_end")
    if parsed_start is not None and parsed_end is not None and parsed_end <= parsed_start:
        raise ValueError("shift_end must be greater than shift_start.")

    caller_had_transaction = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        savepoint = db.begin_nested()
        roster_row = (
            db.execute(
                text("SELECT roster_id, status FROM rosters WHERE roster_id = :rid FOR UPDATE"),
                {"rid": roster_id},
            )
            .mappings()
            .first()
        )
        if roster_row is None:
            raise RosterNotFoundError(f"Roster with ID {roster_id} was not found.")
        if _normalize_status(roster_row.get("status")) != "published":
            raise InvalidRosterStatusTransitionError(
                f"Controlled emergency amendment is only supported on Published rosters "
                f"(current status: '{roster_row.get('status')}')."
            )

        existing = (
            db.execute(
                text(
                    """
                    SELECT entry_id, roster_id, employee_id, assignment_id, roster_date,
                           schedule_status, shift_start, shift_end, is_manual_change, created_at
                    FROM roster_entries
                    WHERE entry_id = :eid
                    FOR UPDATE
                    """
                ),
                {"eid": entry_id},
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise RosterEntryNotFoundError(f"Roster entry #{entry_id} was not found.")
        existing = dict(existing)
        if int(existing["roster_id"]) != roster_id:
            raise RosterEntryNotFoundError(
                f"Entry #{entry_id} does not belong to Roster #{roster_id}."
            )

        old_values = _serialize_roster_entry_snapshot(existing)
        target_emp = new_employee_id if new_employee_id is not None else int(existing["employee_id"])
        target_assign = (
            new_assignment_id if new_assignment_id is not None else int(existing["assignment_id"])
        )
        target_status = (
            new_schedule_status.strip() if isinstance(new_schedule_status, str) and new_schedule_status.strip()
            else existing["schedule_status"]
        )
        target_date: date = existing["roster_date"]

        if target_status == "Working" and (
            new_employee_id is not None and int(new_employee_id) != int(existing["employee_id"])
        ):
            assign_row = (
                db.execute(
                    text(
                        """
                        SELECT employee_id, process_id, status
                        FROM employee_assignments
                        WHERE assignment_id = :aid
                        """
                    ),
                    {"aid": target_assign},
                )
                .mappings()
                .first()
            )
            if assign_row is None or int(assign_row["employee_id"]) != target_emp:
                raise ValueError(
                    f"Assignment #{target_assign} is invalid or does not belong to employee #{target_emp}."
                )
            elig = get_eligible_employees(
                db,
                process_id=int(assign_row["process_id"]),
                roster_date=target_date,
                roster_id=roster_id,
                check_mode="validation",
                exclude_entry_id=None,
                preferred_assignment_id=target_assign,
            )
            elig_ids = {int(e["employee_id"]) for e in elig["eligible_employees"]}
            if target_emp not in elig_ids:
                raise ValueError(
                    f"Replacement employee #{target_emp} is not eligible for this process on {target_date.isoformat()}."
                )

        _acquire_working_entry_advisory_locks(
            db, [(roster_id, target_emp, target_date)]
        )

        final_start = parsed_start if shift_start is not None else existing["shift_start"]
        final_end = parsed_end if shift_end is not None else existing["shift_end"]

        updated_row = (
            db.execute(
                text(
                    """
                    UPDATE roster_entries
                    SET employee_id = :eid,
                        assignment_id = :aid,
                        schedule_status = :status,
                        shift_start = :sstart,
                        shift_end = :send,
                        is_manual_change = TRUE
                    WHERE entry_id = :entry_id
                    RETURNING entry_id, roster_id, employee_id, assignment_id, roster_date,
                              schedule_status, shift_start, shift_end, is_manual_change, created_at
                    """
                ),
                {
                    "eid": target_emp,
                    "aid": target_assign,
                    "status": target_status,
                    "sstart": final_start,
                    "send": final_end,
                    "entry_id": entry_id,
                },
            )
            .mappings()
            .one()
        )
        new_values = _serialize_roster_entry_snapshot(dict(updated_row))
        audit_id, changed_at = _insert_roster_entry_audit(
            db,
            roster_id=roster_id,
            entry_id=entry_id,
            change_action="UPDATE",
            old_values=old_values,
            new_values=new_values,
            changed_by=audit_actor,
        )

        emp_name = db.execute(
            text("SELECT full_name FROM employees WHERE employee_id = :eid"),
            {"eid": target_emp},
        ).scalar_one()

        notif = emit_roster_notification(
            db,
            roster_id=roster_id,
            employee_id=target_emp,
            severity="warning",
            event_type="PUBLISHED_ROSTER_AMENDED",
            title=f"Published Roster #{roster_id} Amended ({target_date.isoformat()})",
            message=(
                f"Entry #{entry_id} updated on {target_date.isoformat()} -> {emp_name} "
                f"({target_status}) by {clean_actor}. Reason: {clean_reason}"
            ),
        )
        savepoint.commit()
        if not caller_had_transaction:
            db.commit()

        return {
            **new_values,
            "audit_id": audit_id,
            "change_action": "UPDATE",
            "changed_by": audit_actor,
            "changed_at": changed_at.isoformat() if changed_at is not None else None,
            "notification": notif,
            "message": f"Published Roster #{roster_id} entry #{entry_id} amended and notification sent.",
        }
    except (
        RosterNotFoundError,
        RosterEntryNotFoundError,
        InvalidRosterStatusTransitionError,
        ValueError,
    ):
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if savepoint is not None and not nested_rolled_back:
            savepoint.rollback()
            nested_rolled_back = True
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        logger.exception("Database error amending published roster_id=%s", roster_id)
        raise RuntimeError("Failed to amend published roster entry.") from exc


def list_roster_notifications(
    db: Session,
    *,
    unread_only: bool = False,
    limit: int = 30,
) -> dict[str, Any]:
    """Retrieve operational notifications including unread counter."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100.")

    caller_had_transaction = db.in_transaction()
    try:
        unread_count = int(
            db.execute(
                text("SELECT COUNT(*) FROM roster_notifications WHERE is_read = FALSE")
            ).scalar_one()
        )
        where_sql = "WHERE is_read = FALSE" if unread_only else ""
        rows = (
            db.execute(
                text(
                    f"""
                    SELECT notification_id, roster_id, employee_id, severity,
                           event_type, title, message, is_read, created_at, read_at
                    FROM roster_notifications
                    {where_sql}
                    ORDER BY is_read ASC, created_at DESC, notification_id DESC
                    LIMIT :limit
                    """
                ),
                {"limit": limit},
            )
            .mappings()
            .all()
        )
        items = [
            {
                "notification_id": int(r["notification_id"]),
                "roster_id": int(r["roster_id"]) if r["roster_id"] is not None else None,
                "employee_id": int(r["employee_id"]) if r["employee_id"] is not None else None,
                "severity": r["severity"],
                "event_type": r["event_type"],
                "title": r["title"],
                "message": r["message"],
                "is_read": bool(r["is_read"]),
                "created_at": r["created_at"].isoformat() if r["created_at"] is not None else None,
                "read_at": r["read_at"].isoformat() if r["read_at"] is not None else None,
            }
            for r in rows
        ]
        return {
            "unread_count": unread_count,
            "items": items,
            "message": f"Retrieved {len(items)} notification(s).",
        }
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching roster notifications")
        raise RuntimeError("Failed to load roster notifications.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def mark_notification_read(db: Session, notification_id: int) -> dict[str, Any]:
    """Mark one notification read cleanly."""
    if notification_id <= 0:
        raise ValueError("notification_id must be positive.")
    caller_had_transaction = db.in_transaction()
    savepoint = None
    try:
        savepoint = db.begin_nested()
        row = (
            db.execute(
                text(
                    """
                    UPDATE roster_notifications
                    SET is_read = TRUE,
                        read_at = COALESCE(read_at, CURRENT_TIMESTAMP)
                    WHERE notification_id = :nid
                    RETURNING notification_id, is_read, read_at
                    """
                ),
                {"nid": notification_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise RosterNotFoundError(f"Notification #{notification_id} was not found.")
        savepoint.commit()
        if not caller_had_transaction:
            db.commit()
        return {
            "notification_id": int(row["notification_id"]),
            "is_read": bool(row["is_read"]),
            "read_at": row["read_at"].isoformat() if row["read_at"] is not None else None,
            "message": "Notification marked as read.",
        }
    except (RosterNotFoundError, ValueError):
        if savepoint is not None:
            savepoint.rollback()
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
        raise


def mark_all_notifications_read(db: Session) -> dict[str, Any]:
    """Mark all unread notifications as read."""
    caller_had_transaction = db.in_transaction()
    savepoint = db.begin_nested()
    res = db.execute(
        text(
            """
            UPDATE roster_notifications
            SET is_read = TRUE,
                read_at = CURRENT_TIMESTAMP
            WHERE is_read = FALSE
            """
        )
    )
    updated_count = int(res.rowcount or 0)
    savepoint.commit()
    if not caller_had_transaction:
        db.commit()
    return {
        "updated_count": updated_count,
        "message": f"Marked {updated_count} notification(s) as read.",
    }


# =============================================================================
# Step 7: Smart / AI-Assisted Explanations of Scheduling Conflicts
# =============================================================================


def _optional_groq_narrative(
    prompt_text: str,
    *,
    system_prompt: str | None = None,
    max_tokens: int = 450,
) -> str | None:
    """
    Generate plain-English scheduling diagnostics using Groq Cloud
    OpenAI-compatible Chat Completions when GROQ_API_KEY is configured.
    """
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        return None

    model = (os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile").strip()
    url = "https://api.groq.com/openai/v1/chat/completions"
    default_system = (
        "You are a helpful workforce scheduling advisor explaining rosters to non-technical operations managers. "
        "Write strictly in very easy-to-understand everyday English without database table names, SQL column names, or technical jargon. "
        "Keep answers concise, factual, and organized into short clearly labeled lines or bullets."
    )
    payload = json.dumps(
        {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt or default_system,
                },
                {"role": "user", "content": prompt_text},
            ],
            "temperature": 0.2,
            "max_tokens": max_tokens,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "SmartRosterSystem/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        choices = body.get("choices") or []
        msg = (choices[0].get("message") or {}) if choices else {}
        text_out = str(msg.get("content") or "").strip()
        return text_out or None
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError):
        return None


def _optional_gemini_narrative(
    prompt_text: str,
    *,
    max_tokens: int = 400,
) -> str | None:
    """
    Optionally enrich diagnostic narrative using Gemini API when GEMINI_API_KEY
    is explicitly configured in the environment. Never raises; returns None cleanly offline.
    """
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None

    model = (os.getenv("GEMINI_MODEL") or "gemini-2.0-flash").strip()
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
        f":generateContent?key={api_key}"
    )
    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt_text}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        candidates = body.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text_out = "".join(str(p.get("text") or "") for p in parts).strip()
        return text_out or None
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError):
        return None


def _optional_ai_narrative(
    prompt_text: str,
    *,
    system_prompt: str | None = None,
    max_tokens: int = 450,
) -> tuple[str | None, str]:
    """Try Groq first (GROQ_API_KEY), then Gemini (GEMINI_API_KEY), else rule_engine."""
    groq_text = _optional_groq_narrative(
        prompt_text,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
    )
    if groq_text:
        return groq_text, "groq"
    gemini_text = _optional_gemini_narrative(prompt_text, max_tokens=max_tokens)
    if gemini_text:
        return gemini_text, "gemini"
    return None, "rule_engine"


def explain_roster_conflict(
    db: Session,
    conflict_id: int,
    *,
    use_ai: bool = True,
) -> dict[str, Any]:
    """
    Inspect underlying database records for a persisted validation conflict and return
    a structured diagnostic explanation, impact assessment, ranked backup replacements,
    and actionable remediation steps (with optional Groq / Gemini narrative enhancement).
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if conflict_id <= 0:
        raise ValueError("conflict_id must be a positive integer.")

    caller_had_transaction = db.in_transaction()
    try:
        c_row = (
            db.execute(
                text(
                    """
                    SELECT
                        c.conflict_id,
                        c.validation_id,
                        c.roster_entry_id,
                        c.employee_id,
                        c.brand_id,
                        c.process_id,
                        c.conflict_date,
                        c.conflict_type,
                        c.severity,
                        c.description,
                        c.resolution_status,
                        v.roster_id,
                        e.full_name AS employee_name,
                        e.employee_code,
                        p.process_name,
                        p.process_code,
                        b.brand_name
                    FROM roster_conflicts c
                    INNER JOIN roster_validation_runs v ON v.validation_id = c.validation_id
                    LEFT JOIN employees e ON e.employee_id = c.employee_id
                    LEFT JOIN processes p ON p.process_id = c.process_id
                    LEFT JOIN brands b ON b.brand_id = c.brand_id
                    WHERE c.conflict_id = :cid
                    """
                ),
                {"cid": conflict_id},
            )
            .mappings()
            .first()
        )
        if c_row is None:
            raise RosterNotFoundError(f"Conflict #{conflict_id} was not found.")

        roster_id = int(c_row["roster_id"])
        conflict_date: date = c_row["conflict_date"]
        conflict_type = str(c_row["conflict_type"] or "")
        severity = str(c_row["severity"] or "ERROR")
        emp_id = int(c_row["employee_id"]) if c_row.get("employee_id") is not None else None
        proc_id = int(c_row["process_id"]) if c_row.get("process_id") is not None else None
        brand_id = int(c_row["brand_id"]) if c_row.get("brand_id") is not None else None
        pg_dow = _to_postgres_weekday(conflict_date)

        evidence: dict[str, Any] = {
            "conflict_date": conflict_date.isoformat(),
            "weekday_name": _WEEKDAY_LABELS[pg_dow],
        }
        actions: list[str] = []

        if emp_id is not None:
            leave_row = (
                db.execute(
                    text(
                        """
                        SELECT leave_id, start_date, end_date, leave_type, status, approved_by
                        FROM leaves
                        WHERE employee_id = :eid
                          AND start_date <= :cdate
                          AND end_date >= :cdate
                        ORDER BY (LOWER(TRIM(status)) = 'approved') DESC, leave_id DESC
                        LIMIT 1
                        """
                    ),
                    {"eid": emp_id, "cdate": conflict_date},
                )
                .mappings()
                .first()
            )
            if leave_row is not None:
                evidence["leave"] = {
                    "leave_id": int(leave_row["leave_id"]),
                    "leave_type": leave_row["leave_type"],
                    "start_date": leave_row["start_date"].isoformat(),
                    "end_date": leave_row["end_date"].isoformat(),
                    "status": leave_row["status"],
                    "approved_by": leave_row.get("approved_by"),
                }

            avail_row = (
                db.execute(
                    text(
                        """
                        SELECT availability_id, availability_type, effective_from, effective_to
                        FROM employee_availability
                        WHERE employee_id = :eid
                          AND day_of_week = :dow
                          AND effective_from <= :cdate
                          AND (effective_to IS NULL OR effective_to >= :cdate)
                        ORDER BY effective_from DESC, availability_id DESC
                        LIMIT 1
                        """
                    ),
                    {"eid": emp_id, "dow": pg_dow, "cdate": conflict_date},
                )
                .mappings()
                .first()
            )
            if avail_row is not None:
                evidence["availability"] = {
                    "availability_id": int(avail_row["availability_id"]),
                    "availability_type": avail_row["availability_type"],
                    "effective_from": avail_row["effective_from"].isoformat(),
                    "effective_to": (
                        avail_row["effective_to"].isoformat()
                        if avail_row["effective_to"] is not None
                        else None
                    ),
                }

            co_row = (
                db.execute(
                    text(
                        """
                        SELECT comp_off_id, earned_date, off_date, status, approved_by
                        FROM comp_offs
                        WHERE employee_id = :eid
                          AND off_date = :cdate
                        ORDER BY comp_off_id DESC
                        LIMIT 1
                        """
                    ),
                    {"eid": emp_id, "cdate": conflict_date},
                )
                .mappings()
                .first()
            )
            if co_row is not None:
                evidence["comp_off"] = {
                    "comp_off_id": int(co_row["comp_off_id"]),
                    "earned_date": co_row["earned_date"].isoformat(),
                    "off_date": co_row["off_date"].isoformat() if co_row["off_date"] else None,
                    "status": co_row["status"],
                }

        if brand_id is not None:
            hol_row = (
                db.execute(
                    text(
                        """
                        SELECT ph.holiday_name, hc.calendar_name
                        FROM holiday_calendar_brands hcb
                        INNER JOIN holiday_calendars hc ON hc.calendar_id = hcb.calendar_id
                        INNER JOIN public_holidays ph ON ph.calendar_id = hc.calendar_id
                        WHERE hcb.brand_id = :bid
                          AND LOWER(TRIM(COALESCE(hc.status, ''))) = 'active'
                          AND hcb.effective_from <= :cdate
                          AND (hcb.effective_to IS NULL OR hcb.effective_to >= :cdate)
                          AND ph.holiday_date = :cdate
                        LIMIT 1
                        """
                    ),
                    {"bid": brand_id, "cdate": conflict_date},
                )
                .mappings()
                .first()
            )
            if hol_row is not None:
                evidence["public_holiday"] = {
                    "holiday_name": hol_row["holiday_name"],
                    "calendar_name": hol_row["calendar_name"],
                }

        backups: list[dict[str, Any]] = []
        secondary_backups: list[dict[str, Any]] = []
        if proc_id is not None:
            try:
                bk_res = recommend_backup_employees(
                    db,
                    process_id=proc_id,
                    roster_date=conflict_date,
                    roster_id=roster_id,
                    exclude_employee_ids=[emp_id] if emp_id else None,
                    limit=5,
                )
                backups = bk_res.get("eligible_backups", [])
                secondary_backups = bk_res.get("secondary_candidates", [])
            except (ProcessNotFoundError, RosterNotFoundError, ValueError):
                backups = []

        emp_label = (
            f"{c_row['employee_name']} ({c_row['employee_code']})"
            if c_row.get("employee_name")
            else (f"Employee #{emp_id}" if emp_id else "this shift")
        )
        proc_label = c_row.get("process_name") or (
            f"Process #{proc_id}" if proc_id else "the scheduled queue"
        )

        ct_upper = conflict_type.upper()
        if "LEAVE" in ct_upper and "leave" in evidence:
            lv = evidence["leave"]
            root_cause = (
                f"{emp_label} is scheduled on {conflict_date.isoformat()} ({evidence['weekday_name']}), "
                f"which overlaps an {lv['status']} {lv['leave_type']} leave "
                f"({lv['start_date']} to {lv['end_date']}, Leave #{lv['leave_id']})."
            )
            actions.append(
                f"Change Entry #{c_row['roster_entry_id']} status from Working to Leave (or approve backup coverage)."
            )
        elif "COMP_OFF" in ct_upper or "COMP-OFF" in ct_upper:
            co = evidence.get("comp_off")
            root_cause = (
                f"{emp_label} has an approved compensatory off on {conflict_date.isoformat()}"
                + (f" (earned {co['earned_date']}, Comp-Off #{co['comp_off_id']})." if co else ".")
            )
            actions.append(
                f"Update Entry #{c_row['roster_entry_id']} to Comp-Off and assign an eligible backup."
            )
        elif "WEEKLY_OFF" in ct_upper or "AVAILABILITY" in ct_upper:
            av = evidence.get("availability")
            root_cause = (
                f"{emp_label} cannot be marked Working on {conflict_date.isoformat()} ({evidence['weekday_name']}) "
                f"because employee_availability defines this day as '{av['availability_type'] if av else 'Unavailable/Missing'}'."
            )
            actions.append(
                "Update the entry to Weekly Off or swap in an Available employee for this date."
            )
        elif "DOUBLE" in ct_upper or "DUPLICATE" in ct_upper:
            root_cause = (
                f"{emp_label} already holds another active Working assignment on {conflict_date.isoformat()}. "
                "Smart Roster enforces one Working assignment per employee per day."
            )
            actions.append("Reassign one of the overlapping shifts to an alternate team member.")
        elif "UNDERSTAFFED" in ct_upper or "SHORTAGE" in ct_upper or "INSUFFICIENT" in ct_upper:
            root_cause = (
                f"{proc_label} on {conflict_date.isoformat()} ({evidence['weekday_name']}) has fewer valid "
                f"Working employees than required by process_day_rules. Original validator note: {c_row['description']}"
            )
            actions.append(
                f"Assign backup staff to {proc_label} on {conflict_date.isoformat()} or review process_day_rules minimum_staff."
            )
        else:
            root_cause = (
                f"Conflict ({conflict_type}) flagged on {conflict_date.isoformat()} for {proc_label}: "
                f"{c_row['description']}"
            )
            actions.append("Review the cited employee eligibility rule, assignment dates, and process schedule.")

        if backups:
            top = backups[0]
            actions.append(
                f"Recommended immediate replacement: Assign {top['full_name']} ({top['employee_code']}, "
                f"Suitability {top['suitability_score']}/100, {top['monthly_working_days']} monthly shift(s))."
            )
        elif secondary_backups:
            sec = secondary_backups[0]
            actions.append(
                f"No direct queue backup free; cross-trained candidate {sec['full_name']} ({sec['employee_code']}) "
                f"is free on {conflict_date.isoformat()} if temporarily assigned to {proc_label}."
            )
        else:
            actions.append(
                "No direct or cross-process backup is unallocated on this date; consider approving overtime/cross-skilling or adjusting staffing threshold."
            )

        impact_analysis = (
            "Blocking ERROR: Roster publication quality checks treat this conflict as a violation that should be resolved before Finalising."
            if severity.upper() == "ERROR"
            else "Advisory WARNING: Indicates a staffing gap against minimum headcount or operational coverage without hard eligibility failure."
        )

        # Build plain, non-technical explanation cards alongside detailed evidence
        top_backup = backups[0] if backups else None
        backup_suggestion = (
            f"Assign {top_backup['full_name']} ({top_backup['employee_code']}) as a ready replacement — they are free on this day and ranked #1 for fairness."
            if top_backup
            else (
                f"Ask cross-trained teammate {secondary_backups[0]['full_name']} to cover temporarily, or adjust team rules for this date."
                if secondary_backups
                else "No free teammate is available on this date right now; review leave or staffing minimums for this day."
            )
        )
        if "LEAVE" in ct_upper and "leave" in evidence:
            lv = evidence["leave"]
            simple_what = f"{emp_label} is marked as working on {conflict_date.isoformat()}, even though their {lv['leave_type']} leave ({lv['start_date']} to {lv['end_date']}) is {lv['status'].lower()}."
            simple_next = f"Switch their shift on {conflict_date.isoformat()} to Leave, then use a replacement. {backup_suggestion}"
        elif "COMP_OFF" in ct_upper or "COMP-OFF" in ct_upper:
            simple_what = f"{emp_label} was scheduled to work on {conflict_date.isoformat()}, which is their approved comp-off rest day."
            simple_next = f"Update their shift to Comp-Off. {backup_suggestion}"
        elif "WEEKLY_OFF" in ct_upper or "AVAILABILITY" in ct_upper:
            av = evidence.get("availability")
            av_text = av["availability_type"] if av else "not available"
            simple_what = f"{emp_label} is scheduled to work on {conflict_date.isoformat()} ({evidence['weekday_name']}), which is set as '{av_text}' in their weekly schedule."
            simple_next = f"Give them a Weekly Off on {evidence['weekday_name']} or pick another available employee. {backup_suggestion}"
        elif "DOUBLE" in ct_upper or "DUPLICATE" in ct_upper:
            simple_what = f"{emp_label} is scheduled for more than one working shift on {conflict_date.isoformat()}."
            simple_next = f"Keep only one shift for {emp_label} on that day and move the extra shift to someone else. {backup_suggestion}"
        elif "UNDERSTAFFED" in ct_upper or "SHORTAGE" in ct_upper or "INSUFFICIENT" in ct_upper:
            simple_what = f"{proc_label} does not have enough people working on {conflict_date.isoformat()} ({evidence['weekday_name']}) to meet the daily minimum."
            simple_next = backup_suggestion
        else:
            simple_what = f"There is a scheduling mismatch for {proc_label} on {conflict_date.isoformat()}: {c_row['description']}"
            simple_next = f"Check employee availability and staffing minimums for this date. {backup_suggestion}"

        simple_why = (
            "Must be fixed before publishing or finalising because it breaks a scheduling rule."
            if severity.upper() == "ERROR"
            else "Heads-up warning: the team may be short-staffed unless another helper covers."
        )
        simple_explanation = {
            "what_happened": simple_what,
            "why_it_matters": simple_why,
            "what_to_do_next": simple_next,
        }

        llm_prompt = (
            "Explain this scheduling problem in very easy-to-understand everyday words for a manager "
            "(strictly avoid database table names, IDs unless helpful, or technical jargon).\n"
            "Format your answer into 3 short labeled lines:\n"
            "In Simple Words: <1 clear sentence saying what went wrong>\n"
            "Why It Matters: <1 short sentence on team/shift impact>\n"
            "What to Do Next: <1 clear actionable step naming any recommended replacement below>\n\n"
            f"Plain Facts:\n- Issue: {simple_what}\n- Impact: {simple_why}\n"
            f"- Suggested step: {simple_next}"
        )
        ai_narrative, mode = (
            _optional_ai_narrative(llm_prompt, max_tokens=360) if use_ai else (None, "rule_engine")
        )

        return {
            "conflict_id": conflict_id,
            "validation_id": int(c_row["validation_id"]),
            "roster_id": roster_id,
            "conflict_type": conflict_type,
            "severity": severity,
            "conflict_date": conflict_date.isoformat(),
            "generation_mode": mode,
            "ai_summary": ai_narrative,
            "simple_explanation": simple_explanation,
            "root_cause_explanation": root_cause,
            "impact_analysis": impact_analysis,
            "recommended_actions": actions,
            "evidence": evidence,
            "backup_candidates": backups,
            "secondary_candidates": secondary_backups,
            "message": f"Generated conflict diagnostic explanation for Conflict #{conflict_id}.",
        }
    except (RosterNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error explaining conflict_id=%s", conflict_id)
        raise RuntimeError("Failed to generate conflict explanation.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def explain_validation_run(db: Session, validation_id: int) -> dict[str, Any]:
    """Summarize all conflicts in a validation run and attach diagnostics (up to 25)."""
    if db is None:
        raise ValueError("Database session must not be None.")
    if validation_id <= 0:
        raise ValueError("validation_id must be a positive integer.")

    caller_had_transaction = db.in_transaction()
    try:
        run_row = (
            db.execute(
                text(
                    """
                    SELECT validation_id, roster_id, validation_status,
                           total_conflicts, error_count, warning_count, validation_scope
                    FROM roster_validation_runs
                    WHERE validation_id = :vid
                    """
                ),
                {"vid": validation_id},
            )
            .mappings()
            .first()
        )
        if run_row is None:
            raise RosterNotFoundError(f"Validation run #{validation_id} was not found.")

        conflict_ids = [
            int(cid)
            for cid in db.execute(
                text(
                    """
                    SELECT conflict_id
                    FROM roster_conflicts
                    WHERE validation_id = :vid
                    ORDER BY (UPPER(severity) = 'ERROR') DESC, conflict_date ASC, conflict_id ASC
                    LIMIT 25
                    """
                ),
                {"vid": validation_id},
            )
            .scalars()
            .all()
        ]
        explanations = [explain_roster_conflict(db, cid, use_ai=False) for cid in conflict_ids]
        by_type = Counter(exp["conflict_type"] for exp in explanations)

        executive_summary = (
            f"Validation Run #{validation_id} ({run_row['validation_status']}) reported "
            f"{run_row['error_count']} error(s) and {run_row['warning_count']} warning(s)."
            if explanations
            else f"Validation Run #{validation_id} reported 0 conflicts."
        )
        if by_type:
            top_causes = ", ".join(f"{k}: {v}" for k, v in by_type.most_common(4))
            executive_summary += f" Top conflict categories: {top_causes}."

        ai_overview = None
        mode = "rule_engine"
        if explanations:
            sample_facts = "\n".join(
                f"- [{exp['conflict_date']} | {exp['severity']}] {exp['simple_explanation']['what_happened']} "
                f"Recommended: {exp['simple_explanation']['what_to_do_next']}"
                for exp in explanations[:8]
            )
            run_prompt = (
                "Summarize these roster check results in very simple, everyday English for an operations manager "
                "(do not use database table names or technical jargon).\n"
                "Format cleanly into 3 labeled blocks:\n"
                "Overall Summary: <1-2 plain sentences>\n"
                "Main Issues Found:\n- <simple bullet>\n- <simple bullet>\n"
                "Step-by-Step Fix Plan:\n- <step 1>\n- <step 2>\n\n"
                f"Overview: {executive_summary}\nIssues:\n{sample_facts}"
            )
            ai_overview, mode = _optional_ai_narrative(run_prompt, max_tokens=480)

        return {
            "validation_id": validation_id,
            "roster_id": int(run_row["roster_id"]),
            "executive_summary": executive_summary,
            "ai_summary": ai_overview,
            "conflict_count": len(explanations),
            "explanations": explanations,
            "generation_mode": mode,
            "message": f"Explained {len(explanations)} conflict(s) for Validation Run #{validation_id}.",
        }
    except (RosterNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error explaining validation_id=%s", validation_id)
        raise RuntimeError("Failed to generate validation diagnostics.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()


def analyze_roster_plain_english(db: Session, roster_id: int) -> dict[str, Any]:
    """
    Generate an easy-to-understand plain-English health analysis and next-step guide
    for any roster (Draft, Approval, Published, Finalised, or Archived), enriched with
    Groq AI when GROQ_API_KEY is configured and always usable offline via Rule Engine.
    """
    if db is None:
        raise ValueError("Database session must not be None.")
    if roster_id <= 0:
        raise ValueError("roster_id must be a positive integer.")

    caller_had_transaction = db.in_transaction()
    try:
        summary = get_roster_summary(db=db, roster_id=roster_id)
        plan_metrics = _compute_plan_metrics_for_roster(db, roster_id)
        equity_report = get_weekly_off_equity_report(db, roster_id=roster_id)

        latest_val = (
            db.execute(
                text(
                    """
                    SELECT validation_id, validation_scope, validation_status,
                           error_count, warning_count, validated_at
                    FROM roster_validation_runs
                    WHERE roster_id = :rid
                    ORDER BY validation_id DESC
                    LIMIT 1
                    """
                ),
                {"rid": roster_id},
            )
            .mappings()
            .first()
        )

        month_num = int(summary["month"])
        year_num = int(summary["year"])
        period_label = f"{calendar.month_name[month_num]} {year_num}"
        roster_status = str(summary["roster_status"])
        total_entries = int(summary["total_entries"])
        total_required = int(summary["total_required_staff"])
        total_assigned = int(summary["total_assigned_staff"])
        total_shortage = int(summary["total_shortage"])
        coverage_pct = float(plan_metrics["coverage_pct"])
        min_days = int(plan_metrics["min_working_days"])
        max_days = int(plan_metrics["max_working_days"])
        spread = int(plan_metrics["workload_spread"])

        status_meanings = {
            "Draft": "This schedule is still a working draft — you can freely generate shifts, add backups, and edit entries.",
            "Pending Pod Approval": "This schedule has been submitted and is waiting for the Pod Lead to review and approve it.",
            "Pending Ops Approval": "Pod Lead approved this schedule; it is now waiting for final Operations Manager approval.",
            "Approved": "Both approval stages passed — you can now publish it to the team.",
            "Published": "This roster is live and visible to the team. Emergency changes are logged and notify affected staff.",
            "Finalised": "This schedule is locked as the final official record for the month.",
            "Archived": "This older version is stored for history and cannot be edited.",
        }
        status_explanation = status_meanings.get(
            roster_status,
            f"Current roster stage is {roster_status}.",
        )

        short_procs = sorted(
            [p for p in summary.get("process_breakdown", []) if int(p.get("shortage", 0)) > 0],
            key=lambda p: (-int(p.get("shortage", 0)), str(p.get("process_name", ""))),
        )
        short_days = [d for d in summary.get("daily_rosters", []) if int(d.get("shortage", 0)) > 0]

        strengths: list[str] = []
        attention_needed: list[str] = []
        next_actions: list[str] = []

        if total_entries == 0:
            headline = (
                f"Your {period_label} roster (#{roster_id}) is currently empty and ready to auto-generate."
            )
            attention_needed.append(
                f"No shifts have been saved yet, so {total_required} needed team shifts across {summary['total_operational_days']} working days are still open."
            )
            next_actions.append(
                "Go to Roster Management and click 'Auto-Generate Roster' to fill all shifts automatically in one click."
            )
            next_actions.append(
                "Optionally click 'Compare Plans' first if you want to compare Strict Rules vs Fair Rotating Offs vs Employee Preferences."
            )
        else:
            if total_shortage == 0 and total_required > 0:
                headline = (
                    f"Great news: Your {period_label} roster (#{roster_id}) has 100% staffing coverage across all {total_required} required shifts."
                )
            elif total_required == 0:
                headline = (
                    f"Your {period_label} roster (#{roster_id}) has {total_entries} saved entries (no active process staffing demand configured)."
                )
            else:
                headline = (
                    f"Your {period_label} roster (#{roster_id}) covers {coverage_pct}% of needed shifts, with {total_shortage} open gap(s) still needing coverage."
                )

            if total_shortage == 0 and total_required > 0:
                strengths.append(
                    f"Every process meets its daily minimum staffing target ({total_assigned} of {total_required} shifts covered)."
                )
            elif coverage_pct >= 90:
                strengths.append(
                    f"Most of the schedule is already filled ({coverage_pct}% coverage, {total_assigned} working assignments)."
                )

            if plan_metrics["unique_employees_scheduled"] > 0:
                if spread <= 2:
                    strengths.append(
                        f"Workload is evenly shared: team members work between {min_days} and {max_days} days this month."
                    )
                else:
                    attention_needed.append(
                        f"Some team members are working noticeably more than others ({min_days} to {max_days} working days, spread of {spread} days)."
                    )

            wknd_spread = int((equity_report.get("summary") or {}).get("weekend_shift_spread", 0))
            if wknd_spread <= 1 and plan_metrics["weekend_working_shifts"] > 0:
                strengths.append("Weekend shifts are distributed fairly across the team.")
            elif wknd_spread > 2:
                attention_needed.append(
                    f"Weekend work varies by {wknd_spread} shifts across employees — consider rotating weekend offs more evenly."
                )

            for sp in short_procs[:4]:
                attention_needed.append(
                    f"'{sp['process_name']}' is short by {sp['shortage']} staff shift(s) across {sp['operational_days']} operating day(s)."
                )
            if short_days and not short_procs:
                attention_needed.append(
                    f"{len(short_days)} day(s) have staffing shortages (earliest: {short_days[0]['date']})."
                )

        if latest_val is not None:
            err_cnt = int(latest_val["error_count"] or 0)
            warn_cnt = int(latest_val["warning_count"] or 0)
            if err_cnt == 0 and warn_cnt == 0:
                strengths.append(
                    f"The last quality check ({latest_val['validation_scope']}) passed cleanly with zero rule errors or warnings."
                )
            else:
                attention_needed.append(
                    f"The latest {latest_val['validation_scope'].lower()} check found {err_cnt} rule error(s) and {warn_cnt} warning(s)."
                )
                if roster_status == "Draft":
                    next_actions.append(
                        "Open Roster Validation and click 'AI Diagnose Run' to see exact plain-English fixes and top replacement candidates."
                    )
        elif total_entries > 0 and roster_status == "Draft":
            next_actions.append(
                "Run Monthly Validation in the Roster Validation page to verify there are no leave, weekly-off, or understaffing issues."
            )

        if short_procs and total_entries > 0 and roster_status == "Draft":
            sample_date = short_days[0]["date"] if short_days else f"{year_num:04d}-{month_num:02d}-01"
            next_actions.append(
                f"Use 'Find Backups' on Roster Management (for example on {sample_date}) to slot in the fairest available teammates."
            )

        if roster_status == "Draft" and total_entries > 0:
            next_actions.append(
                "When coverage and validation look good, click 'Submit Approval' (for Pod Lead -> Ops Manager review) or 'Publish Roster'."
            )
        elif roster_status == "Pending Pod Approval":
            next_actions.append("Wait for or complete the Pod Lead Review on Roster Management.")
        elif roster_status == "Pending Ops Approval":
            next_actions.append("Complete the Operations Manager Review on Roster Management.")
        elif roster_status == "Approved":
            next_actions.append("Click 'Publish Approved Roster' to release the schedule to the team.")
        elif roster_status == "Published":
            next_actions.append(
                "Download CSV / Excel / Google Sheets for distribution, amend specific shifts if urgent leaves arise, or click 'Finalise Roster' once the month closes."
            )

        if not strengths:
            strengths.append("The roster record is active and properly tracked in version history.")

        prompt_facts = (
            f"Roster #{roster_id} for {period_label}, currently '{roster_status}'.\n"
            f"Headline: {headline}\n"
            f"Coverage: {coverage_pct}% ({total_assigned}/{total_required} shifts filled, {total_shortage} gaps).\n"
            f"Team spread: {min_days} to {max_days} working days across {plan_metrics['unique_employees_scheduled']} employees.\n"
            f"What works well: {'; '.join(strengths)}\n"
            f"What needs attention: {'; '.join(attention_needed) if attention_needed else 'No issues detected.'}\n"
            f"Next steps: {'; '.join(next_actions)}"
        )
        ai_prompt = (
            "Write a friendly, super easy-to-read manager briefing about this monthly schedule. "
            "Use everyday words only — no technical terms or database names.\n"
            "Format clearly into 3 short sections:\n"
            "What Looks Good:\n- <simple bullet>\n"
            "What Needs Your Attention:\n- <simple bullet or say 'Everything looks balanced and ready!'>\n"
            "Easy Next Steps:\n- <step 1>\n- <step 2>\n\n"
            f"Schedule Facts:\n{prompt_facts}"
        )
        ai_summary, mode = _optional_ai_narrative(ai_prompt, max_tokens=500)

        return {
            "roster_id": roster_id,
            "period_label": period_label,
            "month": month_num,
            "year": year_num,
            "roster_status": roster_status,
            "generation_mode": mode,
            "headline": headline,
            "status_explanation": status_explanation,
            "ai_summary": ai_summary,
            "strengths": strengths,
            "attention_needed": attention_needed,
            "step_by_step_next_actions": next_actions,
            "metrics": {
                "coverage_pct": coverage_pct,
                "total_entries": total_entries,
                "total_required_staff": total_required,
                "total_assigned_staff": total_assigned,
                "total_shortage": total_shortage,
                "unique_employees_scheduled": plan_metrics["unique_employees_scheduled"],
                "min_working_days": min_days,
                "max_working_days": max_days,
                "workload_spread": spread,
                "weekend_shift_spread": int((equity_report.get("summary") or {}).get("weekend_shift_spread", 0)),
                "latest_validation_errors": int(latest_val["error_count"]) if latest_val else None,
                "latest_validation_warnings": int(latest_val["warning_count"]) if latest_val else None,
            },
            "message": f"Generated plain-English analysis for Roster #{roster_id}.",
        }
    except (RosterNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error analyzing roster_id=%s", roster_id)
        raise RuntimeError("Failed to generate plain-English roster analysis.") from exc
    finally:
        if not caller_had_transaction and db.in_transaction():
            db.rollback()
