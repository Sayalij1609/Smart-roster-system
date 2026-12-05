from datetime import date
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.roster_service import (
    DraftRosterRequiredError,
    ProcessNotFoundError,
    RosterAlreadyPopulatedError,
    RosterEntryNotFoundError,
    RosterNotFoundError,
    generate_monthly_roster,
    get_eligible_employees,
    get_required_staff,
    validate_daily_roster,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/roster",
    tags=["Roster Eligibility"],
)


class EligibleEmployeeOut(BaseModel):
    employee_id: int
    employee_code: str
    full_name: str
    assignment_id: int


class ExcludedEmployeeOut(BaseModel):
    employee_id: int
    employee_code: str
    full_name: str
    exclusion_reason: str


class EligibleEmployeesResponse(BaseModel):
    process_id: int
    roster_id: int | None
    roster_date: str
    check_mode: str
    required_staff: int
    eligible_count: int
    eligible_employees: list[EligibleEmployeeOut]
    excluded_employees: list[ExcludedEmployeeOut]
    process_operational: bool
    is_public_holiday: bool
    holiday_name: str | None
    message: str


class RequiredStaffResponse(BaseModel):
    process_id: int
    roster_date: str
    rule_id: int | None
    day_rule_id: int | None
    process_operational: bool
    required_staff: int
    message: str


class MonthlyAssignedEmployeeOut(BaseModel):
    employee_id: int
    employee_name: str
    assignment_id: int


class MonthlyProcessAllocationOut(BaseModel):
    process_id: int
    process_name: str | None
    required_staff: int
    assigned_staff: int
    shortage: int
    assigned_employees: list[MonthlyAssignedEmployeeOut]


class DailyRosterPreviewOut(BaseModel):
    date: str
    is_operational_day: bool
    total_required_staff: int
    total_assigned_staff: int
    total_shortage: int
    processes: list[MonthlyProcessAllocationOut]


class MonthlyRosterPreviewResponse(BaseModel):
    roster_id: int
    month: int
    year: int
    total_days: int
    total_operational_days: int
    total_processes: int
    total_process_days: int
    total_required_staff: int
    total_assigned_staff: int
    total_shortage: int
    is_fully_staffed: bool
    daily_rosters: list[DailyRosterPreviewOut]
    message: str


class RosterConflictOut(BaseModel):
    conflict_id: int
    validation_id: int
    roster_entry_id: int | None
    employee_id: int | None
    brand_id: int | None
    process_id: int | None
    conflict_date: str
    conflict_type: str
    severity: str
    description: str
    resolution_status: str


class ProcessStaffingValidationOut(BaseModel):
    process_id: int
    process_name: str
    brand_id: int
    required_staff: int
    assigned_valid_staff: int
    shortage: int
    is_sufficient: bool


class DailyValidationResponse(BaseModel):
    validation_id: int
    roster_id: int
    validation_scope: str
    validation_date: str
    validation_status: str
    validated_by: str | None
    validated_at: str | None
    total_entries: int
    valid_entries: int
    invalid_entries: int
    error_count: int
    warning_count: int
    total_conflicts: int
    process_staffing: list[ProcessStaffingValidationOut]
    conflicts: list[RosterConflictOut]
    message: str


@router.get(
    "/eligible-employees",
    response_model=EligibleEmployeesResponse,
    summary="Temporary endpoint to check employee eligibility for a process and date",
)
def read_eligible_employees(
    process_id: int = Query(..., gt=0, description="Target process ID"),
    roster_date: date = Query(..., description="Target roster date (YYYY-MM-DD)"),
    roster_id: int | None = Query(
        default=None,
        gt=0,
        description="Optional target roster ID being generated or validated",
    ),
    check_mode: Literal["allocation", "validation"] = Query(
        default="allocation",
        description="Eligibility mode: 'allocation' (new entry) or 'validation' (existing entry)",
    ),
    exclude_entry_id: int | None = Query(
        default=None,
        gt=0,
        description="Optional existing roster_entries.entry_id to ignore during validation",
    ),
    db: Session = Depends(get_db),
):
    """
    Temporary testing endpoint for Module 1 (Employee Eligibility Checking).
    Delegates all eligibility checks to get_eligible_employees().
    """
    try:
        return get_eligible_employees(
            db=db,
            process_id=process_id,
            roster_date=roster_date,
            roster_id=roster_id,
            check_mode=check_mode,
            exclude_entry_id=exclude_entry_id,
        )
    except (ProcessNotFoundError, RosterNotFoundError, RosterEntryNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in /api/roster/eligible-employees")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while evaluating employee eligibility.",
        ) from exc


@router.get(
    "/required-staff",
    response_model=RequiredStaffResponse,
    summary="Calculate required staffing count for a process and date",
)
def read_required_staff(
    process_id: int = Query(..., gt=0, description="Target process ID"),
    roster_date: date = Query(..., description="Target roster date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    """
    Endpoint for Module 2 (Required Staffing Calculation).
    Delegates required staff calculation to get_required_staff().
    """
    try:
        return get_required_staff(
            db=db,
            process_id=process_id,
            roster_date=roster_date,
        )
    except ProcessNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in /api/roster/required-staff")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while calculating required staff.",
        ) from exc


@router.get(
    "/monthly-preview",
    response_model=MonthlyRosterPreviewResponse,
    summary="Generate a read-only monthly roster preview",
)
def read_monthly_preview(
    month: int = Query(..., ge=1, le=12, description="Target month (1-12)"),
    year: int = Query(
        ...,
        ge=2000,
        le=2100,
        description="Target calendar year (2000-2100)",
    ),
    roster_id: int | None = Query(
        default=None,
        gt=0,
        description="Optional target Draft roster ID",
    ),
    db: Session = Depends(get_db),
):
    """
    Endpoint for Module 4 (Monthly Roster Generation).
    Generates a read-only monthly roster preview for an empty Draft roster.
    """
    try:
        return generate_monthly_roster(
            db=db,
            month=month,
            year=year,
            roster_id=roster_id,
        )
    except (ProcessNotFoundError, RosterNotFoundError, RosterEntryNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RosterAlreadyPopulatedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in /api/roster/monthly-preview")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while generating monthly roster preview.",
        ) from exc


@router.post(
    "/validate-daily",
    response_model=DailyValidationResponse,
    summary="Validate a Draft roster for a single date and persist the validation run",
)
def run_daily_validation(
    roster_id: int = Query(..., gt=0, description="Target Draft roster ID"),
    roster_date: date = Query(..., description="Target roster date (YYYY-MM-DD)"),
    validated_by: str | None = Query(
        default=None,
        max_length=100,
        description="Optional identifier of the user or system initiating validation",
    ),
    db: Session = Depends(get_db),
):
    """
    Endpoint for Module 5 (Daily Roster Validation).
    Evaluates all roster entries and operational process staffing on roster_date,
    persisting a DAILY validation run and all resulting conflicts in one transaction.
    """
    try:
        return validate_daily_roster(
            db=db,
            roster_id=roster_id,
            roster_date=roster_date,
            validated_by=validated_by,
        )
    except (ProcessNotFoundError, RosterNotFoundError, RosterEntryNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in /api/roster/validate-daily")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while validating daily roster.",
        ) from exc