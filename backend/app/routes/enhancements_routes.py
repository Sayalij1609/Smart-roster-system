from datetime import date, time
import logging
import os
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.roster_enhancements_service import (
    PreferenceResourceNotFoundError,
    amend_published_roster_entry,
    analyze_roster_plain_english,
    balance_team_weekly_offs,
    compare_monthly_allocation_strategies,
    compare_rosters,
    delete_employee_preference,
    explain_roster_conflict,
    explain_validation_run,
    get_employee_preference,
    get_weekly_off_equity_report,
    list_employee_preferences,
    list_roster_approvals,
    list_roster_notifications,
    mark_all_notifications_read,
    mark_notification_read,
    recommend_backup_employees,
    review_roster_approval_stage,
    submit_roster_for_approval,
    upsert_employee_preference,
)
from app.services.roster_service import (
    DraftRosterRequiredError,
    InvalidRosterStatusTransitionError,
    ProcessNotFoundError,
    RosterEntryNotFoundError,
    RosterNotFoundError,
)

logger = logging.getLogger(__name__)

enhancements_roster_router = APIRouter(
    prefix="/api/roster",
    tags=["Smart Roster Enhancements"],
)

enhancements_rosters_router = APIRouter(
    prefix="/api/rosters",
    tags=["Smart Roster Plans & Approvals"],
)

enhancements_operational_router = APIRouter(
    prefix="/api/operational",
    tags=["Smart Operational Enhancements"],
)

enhancements_preferences_router = APIRouter(
    prefix="/api/preferences",
    tags=["Employee Scheduling Preferences"],
)

enhancements_employee_prefs_router = APIRouter(
    prefix="/api/employees",
    tags=["Employee Scheduling Preferences"],
)

enhancements_notifications_router = APIRouter(
    prefix="/api/notifications",
    tags=["Published Roster Notifications"],
)


class SubmitApprovalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submitted_by: str | None = Field(default=None, max_length=100)
    comments: str | None = Field(default=None, max_length=1000)


class ApprovalDecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["Approved", "Rejected"]
    reviewer_name: str | None = Field(default=None, max_length=100)
    comments: str | None = Field(default=None, max_length=1000)


class PublishedAmendBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_id: int = Field(..., gt=0)
    reason: str = Field(..., min_length=1, max_length=500)
    new_employee_id: int | None = Field(default=None, gt=0)
    new_assignment_id: int | None = Field(default=None, gt=0)
    new_schedule_status: str | None = Field(default=None, max_length=30)
    shift_start: time | None = None
    shift_end: time | None = None
    changed_by: str | None = Field(default=None, max_length=100)


class FairWeeklyOffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_from: date
    pod_id: int | None = Field(default=None, gt=0)
    process_id: int | None = Field(default=None, gt=0)
    weekly_offs_per_week: int = Field(default=1, ge=1, le=2)
    apply: bool = False


class PreferenceUpsertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preferred_process_id: int | None = Field(default=None, gt=0)
    preferred_shift_start: time | None = None
    preferred_shift_end: time | None = None
    preferred_off_days: list[int] = Field(default_factory=list)
    avoid_days: list[int] = Field(default_factory=list)
    max_consecutive_days: int = Field(default=5, ge=1, le=7)
    notes: str | None = Field(default=None, max_length=1000)


class PreferenceCreateBody(PreferenceUpsertBody):
    employee_id: int = Field(..., gt=0)


@enhancements_roster_router.get(
    "/backups",
    status_code=status.HTTP_200_OK,
    summary="Recommend ranked backup staff for a process and date",
)
def get_backup_recommendations_endpoint(
    process_id: int = Query(..., gt=0),
    roster_date: date = Query(...),
    roster_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=10, ge=1, le=50),
    exclude_employee_id: list[int] | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return recommend_backup_employees(
            db,
            process_id=process_id,
            roster_date=roster_date,
            roster_id=roster_id,
            exclude_employee_ids=exclude_employee_id,
            limit=limit,
        )
    except (ProcessNotFoundError, RosterNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/roster/backups")
        raise HTTPException(
            status_code=500,
            detail="Internal server error computing backup recommendations.",
        ) from exc


@enhancements_rosters_router.get(
    "/compare",
    status_code=status.HTTP_200_OK,
    summary="Compare two saved rosters side-by-side",
)
def compare_saved_rosters_endpoint(
    left_roster_id: int = Query(..., gt=0),
    right_roster_id: int = Query(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return compare_rosters(
            db,
            left_roster_id=left_roster_id,
            right_roster_id=right_roster_id,
        )
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/rosters/compare")
        raise HTTPException(
            status_code=500,
            detail="Internal server error comparing rosters.",
        ) from exc


@enhancements_roster_router.get(
    "/compare-strategies",
    status_code=status.HTTP_200_OK,
    summary="Simulate and compare alternative monthly scheduling strategies in memory",
)
def compare_strategies_endpoint(
    roster_id: int | None = Query(default=None, gt=0),
    month: int | None = Query(default=None, ge=1, le=12),
    year: int | None = Query(default=None, ge=2000, le=2100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return compare_monthly_allocation_strategies(
            db,
            roster_id=roster_id,
            month=month,
            year=year,
        )
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/roster/compare-strategies")
        raise HTTPException(
            status_code=500,
            detail="Internal server error comparing scheduling strategies.",
        ) from exc


@enhancements_rosters_router.get(
    "/{roster_id}/weekly-off-equity",
    status_code=status.HTTP_200_OK,
    summary="Inspect weekly-off and weekend shift fairness equity for a roster",
)
def get_weekly_off_equity_endpoint(
    roster_id: int = Path(..., gt=0),
    process_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_weekly_off_equity_report(db, roster_id=roster_id, process_id=process_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/rosters/%s/weekly-off-equity", roster_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error analyzing weekly off equity.",
        ) from exc


@enhancements_operational_router.post(
    "/availability/fair-weekly-offs",
    status_code=status.HTTP_200_OK,
    summary="Preview or apply fair round-robin weekly-off rules across active employees",
)
def balance_weekly_offs_endpoint(
    payload: FairWeeklyOffRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return balance_team_weekly_offs(
            db,
            effective_from=payload.effective_from,
            pod_id=payload.pod_id,
            process_id=payload.process_id,
            weekly_offs_per_week=payload.weekly_offs_per_week,
            apply=payload.apply,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in POST /api/operational/availability/fair-weekly-offs")
        raise HTTPException(
            status_code=500,
            detail="Internal server error balancing weekly offs.",
        ) from exc


@enhancements_preferences_router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List saved employee scheduling preferences",
)
def list_preferences_endpoint(
    search: str | None = Query(default=None),
    employee_id: int | None = Query(default=None, gt=0),
    preferred_process_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_employee_preferences(
            db,
            search=search,
            employee_id=employee_id,
            preferred_process_id=preferred_process_id,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/preferences")
        raise HTTPException(status_code=500, detail="Internal server error listing preferences.") from exc


@enhancements_preferences_router.post(
    "",
    status_code=status.HTTP_200_OK,
    summary="Create or update employee scheduling preferences",
)
def upsert_preference_root_endpoint(
    payload: PreferenceCreateBody,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return upsert_employee_preference(db, **payload.model_dump())
    except PreferenceResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in POST /api/preferences")
        raise HTTPException(status_code=500, detail="Internal server error saving preference.") from exc


@enhancements_employee_prefs_router.get(
    "/{employee_id}/preferences",
    status_code=status.HTTP_200_OK,
    summary="Fetch scheduling preferences for one employee",
)
def get_employee_preference_endpoint(
    employee_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_employee_preference(db, employee_id=employee_id)
    except PreferenceResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/employees/%s/preferences", employee_id)
        raise HTTPException(status_code=500, detail="Internal server error fetching preference.") from exc


@enhancements_employee_prefs_router.put(
    "/{employee_id}/preferences",
    status_code=status.HTTP_200_OK,
    summary="Upsert scheduling preferences for one employee",
)
def put_employee_preference_endpoint(
    payload: PreferenceUpsertBody,
    employee_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return upsert_employee_preference(db, employee_id=employee_id, **payload.model_dump())
    except PreferenceResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in PUT /api/employees/%s/preferences", employee_id)
        raise HTTPException(status_code=500, detail="Internal server error saving preference.") from exc


@enhancements_employee_prefs_router.delete(
    "/{employee_id}/preferences",
    status_code=status.HTTP_200_OK,
    summary="Delete scheduling preferences for one employee",
)
def delete_employee_preference_endpoint(
    employee_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return delete_employee_preference(db, employee_id=employee_id)
    except PreferenceResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in DELETE /api/employees/%s/preferences", employee_id)
        raise HTTPException(status_code=500, detail="Internal server error deleting preference.") from exc


@enhancements_rosters_router.get(
    "/{roster_id}/approvals",
    status_code=status.HTTP_200_OK,
    summary="List approval workflow stages and decisions for a roster",
)
def get_roster_approvals_endpoint(
    roster_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_roster_approvals(db, roster_id=roster_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@enhancements_rosters_router.post(
    "/{roster_id}/submit-approval",
    status_code=status.HTTP_200_OK,
    summary="Submit a Draft roster for Pod Lead approval",
)
def submit_roster_approval_endpoint(
    roster_id: int = Path(..., gt=0),
    payload: SubmitApprovalBody | None = Body(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return submit_roster_for_approval(
            db,
            roster_id=roster_id,
            submitted_by=payload.submitted_by if payload else None,
            comments=payload.comments if payload else None,
        )
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidRosterStatusTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@enhancements_rosters_router.post(
    "/{roster_id}/pod-approve",
    status_code=status.HTTP_200_OK,
    summary="Pod Lead approve/reject Pending Pod Approval roster",
)
def pod_review_endpoint(
    payload: ApprovalDecisionBody,
    roster_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return review_roster_approval_stage(
            db,
            roster_id=roster_id,
            stage="Pod Lead",
            decision=payload.decision,
            reviewer_name=payload.reviewer_name,
            comments=payload.comments,
        )
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidRosterStatusTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@enhancements_rosters_router.post(
    "/{roster_id}/ops-approve",
    status_code=status.HTTP_200_OK,
    summary="Operations Manager approve/reject Pending Ops Approval roster",
)
def ops_review_endpoint(
    payload: ApprovalDecisionBody,
    roster_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return review_roster_approval_stage(
            db,
            roster_id=roster_id,
            stage="Operations Manager",
            decision=payload.decision,
            reviewer_name=payload.reviewer_name,
            comments=payload.comments,
        )
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidRosterStatusTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@enhancements_rosters_router.post(
    "/{roster_id}/amend",
    status_code=status.HTTP_200_OK,
    summary="Emergency amendment on a Published roster entry with audit & notifications",
)
def amend_published_roster_endpoint(
    payload: PublishedAmendBody,
    roster_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return amend_published_roster_entry(db, roster_id=roster_id, **payload.model_dump())
    except (RosterNotFoundError, RosterEntryNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidRosterStatusTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@enhancements_notifications_router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List published roster change & approval notifications",
)
def list_notifications_endpoint(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_roster_notifications(db, unread_only=unread_only, limit=limit)


@enhancements_notifications_router.patch(
    "/{notification_id}/read",
    status_code=status.HTTP_200_OK,
    summary="Mark one notification as read",
)
def mark_notification_read_endpoint(
    notification_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return mark_notification_read(db, notification_id=notification_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@enhancements_notifications_router.post(
    "/mark-all-read",
    status_code=status.HTTP_200_OK,
    summary="Mark all unread notifications as read",
)
def mark_all_notifications_read_endpoint(
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return mark_all_notifications_read(db)


@enhancements_roster_router.get(
    "/conflicts/{conflict_id}/explain",
    status_code=status.HTTP_200_OK,
    summary="Explain the root cause of a validation conflict and suggest backup fixes",
)
def explain_conflict_endpoint(
    conflict_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return explain_roster_conflict(db, conflict_id=conflict_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@enhancements_roster_router.post(
    "/validation/{validation_id}/explain",
    status_code=status.HTTP_200_OK,
    summary="Generate structured root-cause diagnostics across a validation run",
)
def explain_validation_run_endpoint(
    validation_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return explain_validation_run(db, validation_id=validation_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@enhancements_rosters_router.get(
    "/{roster_id}/ai-analysis",
    status_code=status.HTTP_200_OK,
    summary="Generate an easy-to-understand plain-English health summary and action plan for a roster",
)
def get_roster_ai_analysis_endpoint(
    roster_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return analyze_roster_plain_english(db, roster_id=roster_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/rosters/%s/ai-analysis", roster_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error generating roster analysis.",
        ) from exc


@enhancements_roster_router.get(
    "/ai-status",
    status_code=status.HTTP_200_OK,
    summary="Report whether Groq or Gemini conflict diagnostic narrative AI is configured",
)
def get_ai_status_endpoint() -> dict[str, Any]:
    groq_set = bool((os.getenv("GROQ_API_KEY") or "").strip())
    gemini_set = bool((os.getenv("GEMINI_API_KEY") or "").strip())
    if groq_set:
        provider = "groq"
        model = (os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile").strip()
    elif gemini_set:
        provider = "gemini"
        model = (os.getenv("GEMINI_MODEL") or "gemini-2.0-flash").strip()
    else:
        provider = "rule_engine"
        model = "deterministic-diagnostics"
    return {
        "ai_configured": groq_set or gemini_set,
        "groq_configured": groq_set,
        "gemini_configured": gemini_set,
        "provider": provider,
        "model": model,
    }
