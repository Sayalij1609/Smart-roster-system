from datetime import date
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.roster_service import (
    ProcessNotFoundError,
    RosterEntryNotFoundError,
    RosterNotFoundError,
    get_eligible_employees,
    get_required_staff,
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