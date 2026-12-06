from datetime import date, time
import logging
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.roster_service import (
    DraftRosterRequiredError,
    DuplicateDraftRosterError,
    DuplicateRosterEntryError,
    InvalidRosterStatusTransitionError,
    ProcessNotFoundError,
    RosterAlreadyPopulatedError,
    RosterEntryNotFoundError,
    RosterEntryReferencedByConflictError,
    RosterNotFoundError,
    commit_generated_monthly_roster,
    create_roster,
    create_roster_entry,
    delete_roster_entry,
    export_roster_data,
    finalise_roster,
    generate_monthly_roster,
    get_eligible_employees,
    get_required_staff,
    get_roster_entries,
    get_roster_summary,
    list_roster_audit_history,
    list_rosters,
    publish_roster,
    update_roster_entry,
    validate_daily_roster,
    validate_monthly_roster,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/roster",
    tags=["Roster Eligibility"],
)

rosters_router = APIRouter(
    prefix="/api/rosters",
    tags=["Rosters Lifecycle & Summary"],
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
    rotating_rest_employee_ids: list[int] = Field(default_factory=list)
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
    weekly_off_mode: str = "strict_rules"
    use_preferences: bool = False
    preference_fit_pct: float | None = None
    weekly_off_equity: dict[str, Any] | None = None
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


class DailyValidationSummaryOut(BaseModel):
    validation_date: str
    validation_status: str
    total_entries: int
    valid_entries: int
    invalid_entries: int
    error_count: int
    warning_count: int
    total_conflicts: int
    process_staffing: list[ProcessStaffingValidationOut]


class MonthlyValidationResponse(BaseModel):
    validation_id: int
    roster_id: int
    validation_scope: str
    validation_date: None = None
    month: int
    year: int
    validation_status: str
    validated_by: str | None
    validated_at: str | None
    total_days: int
    total_entries: int
    valid_entries: int
    invalid_entries: int
    error_count: int
    warning_count: int
    total_conflicts: int
    daily_summary: list[DailyValidationSummaryOut]
    conflicts: list[RosterConflictOut]
    message: str


class RosterEntryCreateRequest(BaseModel):
    roster_id: int = Field(..., gt=0, description="Target Draft roster ID")
    employee_id: int = Field(..., gt=0, description="Target Active employee ID")
    assignment_id: int = Field(..., gt=0, description="Target Active assignment ID")
    roster_date: date = Field(..., description="Target roster date (YYYY-MM-DD)")
    schedule_status: str = Field(
        ...,
        min_length=1,
        max_length=30,
        description="Schedule status: Working, Weekly Off, Leave, Comp-Off, or Public Holiday Off",
    )
    shift_start: time | None = Field(
        default=None,
        description="Optional shift start time (HH:MM or HH:MM:SS)",
    )
    shift_end: time | None = Field(
        default=None,
        description="Optional shift end time (HH:MM or HH:MM:SS)",
    )
    changed_by: str | None = Field(
        default=None,
        max_length=100,
        description="Optional identifier of manager creating this entry",
    )


class _RosterEntryMutationResponse(BaseModel):
    entry_id: int
    roster_id: int
    employee_id: int
    assignment_id: int
    roster_date: str
    schedule_status: str
    shift_start: str | None
    shift_end: str | None
    is_manual_change: bool
    created_at: str | None
    audit_id: int
    change_action: str
    changed_by: str | None
    changed_at: str | None
    message: str


class RosterEntryCreateResponse(_RosterEntryMutationResponse):
    pass


class RosterEntryUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int | None = Field(
        default=None,
        gt=0,
        description="Updated Active employee ID",
    )
    assignment_id: int | None = Field(
        default=None,
        gt=0,
        description="Updated Active assignment ID",
    )
    roster_date: date | None = Field(
        default=None,
        description="Updated roster date (YYYY-MM-DD)",
    )
    schedule_status: str | None = Field(
        default=None,
        min_length=1,
        max_length=30,
        description="Updated schedule status: Working, Weekly Off, Leave, Comp-Off, or Public Holiday Off",
    )
    shift_start: time | None = Field(
        default=None,
        description="Updated shift start time (HH:MM or HH:MM:SS), or null to clear",
    )
    shift_end: time | None = Field(
        default=None,
        description="Updated shift end time (HH:MM or HH:MM:SS), or null to clear",
    )
    changed_by: str | None = Field(
        default=None,
        max_length=100,
        description="Optional identifier of manager updating this entry",
    )

    @model_validator(mode="after")
    def validate_patch_payload(self) -> "RosterEntryUpdateRequest":
        for field_name in (
            "employee_id",
            "assignment_id",
            "roster_date",
            "schedule_status",
        ):
            if (
                field_name in self.model_fields_set
                and getattr(self, field_name) is None
            ):
                raise ValueError(f"{field_name} cannot be null when provided.")

        updatable_fields = {
            "employee_id",
            "assignment_id",
            "roster_date",
            "schedule_status",
            "shift_start",
            "shift_end",
        }
        if not (self.model_fields_set & updatable_fields):
            raise ValueError(
                "At least one roster entry field must be provided to update."
            )
        return self


class RosterEntryUpdateResponse(_RosterEntryMutationResponse):
    pass


class RosterEntryDeleteResponse(BaseModel):
    entry_id: int
    roster_id: int
    audit_id: int
    change_action: str
    changed_by: str | None
    changed_at: str | None
    message: str


class RosterEntryEmployeeOut(BaseModel):
    employee_id: int
    employee_code: str
    full_name: str
    status: str | None


class RosterEntryAssignmentOut(BaseModel):
    assignment_id: int
    start_date: str
    end_date: str | None
    status: str | None


class RosterEntryProcessOut(BaseModel):
    process_id: int
    process_code: str
    process_name: str
    status: str | None


class RosterEntryBrandOut(BaseModel):
    brand_id: int
    brand_code: str
    brand_name: str
    status: str | None


class RosterEntryOut(BaseModel):
    entry_id: int
    roster_id: int
    roster_date: str
    schedule_status: str
    shift_start: str | None
    shift_end: str | None
    is_manual_change: bool
    created_at: str | None
    employee: RosterEntryEmployeeOut
    assignment: RosterEntryAssignmentOut
    process: RosterEntryProcessOut
    brand: RosterEntryBrandOut


class RosterEntriesListResponse(BaseModel):
    roster_id: int
    month: int
    year: int
    version: int
    roster_status: str | None
    page: int
    page_size: int
    total_count: int
    total_pages: int
    has_next: bool
    has_previous: bool
    entries: list[RosterEntryOut]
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
    weekly_off_mode: Literal["strict_rules", "fair_rotating"] = Query(
        default="strict_rules",
        description="Weekly off handling: 'strict_rules' or 'fair_rotating'",
    ),
    weekly_offs_per_week: int = Query(
        default=1,
        ge=1,
        le=2,
        description="Target rotating weekly offs per employee per week (1 or 2)",
    ),
    use_preferences: bool = Query(
        default=False,
        description="Apply saved employee scheduling preferences as soft ranking weights",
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
            weekly_off_mode=weekly_off_mode,
            weekly_offs_per_week=weekly_offs_per_week,
            use_preferences=use_preferences,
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


@router.post(
    "/validate-monthly",
    response_model=MonthlyValidationResponse,
    summary="Validate a Draft roster across an entire month and persist one MONTHLY validation run",
)
def run_monthly_validation(
    roster_id: int = Query(..., gt=0, description="Target Draft roster ID"),
    validated_by: str | None = Query(
        default=None,
        max_length=100,
        description="Optional identifier of the user or system initiating validation",
    ),
    db: Session = Depends(get_db),
):
    """
    Endpoint for Module 5 (Monthly Roster Validation).
    Evaluates every calendar day of the target Draft roster's month and persists
    a single MONTHLY validation run (validation_date=NULL) with all daily conflicts.
    """
    try:
        return validate_monthly_roster(
            db=db,
            roster_id=roster_id,
            validated_by=validated_by,
        )
    except (ProcessNotFoundError, RosterNotFoundError, RosterEntryNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in /api/roster/validate-monthly")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while validating monthly roster.",
        ) from exc


@router.post(
    "/entries",
    response_model=RosterEntryCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Manually add a roster entry to a Draft roster",
)
def add_manual_roster_entry(
    payload: RosterEntryCreateRequest,
    db: Session = Depends(get_db),
):
    """
    Endpoint for Module 6 Phase 1 (Add Manual Roster Entry).
    Validates eligibility/operating/non-working rules, inserts a manual
    roster_entries record, and records a CREATE audit row atomically.
    """
    try:
        return create_roster_entry(
            db=db,
            roster_id=payload.roster_id,
            employee_id=payload.employee_id,
            assignment_id=payload.assignment_id,
            roster_date=payload.roster_date,
            schedule_status=payload.schedule_status,
            shift_start=payload.shift_start,
            shift_end=payload.shift_end,
            changed_by=payload.changed_by,
        )
    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        LookupError,
    ) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateRosterEntryError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in /api/roster/entries")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while creating roster entry.",
        ) from exc


@router.patch(
    "/entries/{entry_id}",
    response_model=RosterEntryUpdateResponse,
    status_code=status.HTTP_200_OK,
    summary="Update an existing manual or generated entry on a Draft roster",
)
def update_manual_roster_entry(
    payload: RosterEntryUpdateRequest,
    entry_id: int = Path(..., gt=0, description="Target roster entry ID"),
    db: Session = Depends(get_db),
):
    """
    Endpoint for Module 6 Phase 2 (Update Existing Roster Entry).
    Supports partial updates via model_fields_set, validates the complete
    target entry, updates roster_entries, and records an UPDATE audit row atomically.
    """
    try:
        update_kwargs = {
            field_name: getattr(payload, field_name)
            for field_name in payload.model_fields_set
        }
        return update_roster_entry(db=db, entry_id=entry_id, **update_kwargs)
    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        LookupError,
    ) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateRosterEntryError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in /api/roster/entries/%s", entry_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while updating roster entry.",
        ) from exc


@router.delete(
    "/entries/{entry_id}",
    response_model=RosterEntryDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete an existing entry from a Draft roster",
)
def delete_manual_roster_entry(
    entry_id: int = Path(..., gt=0, description="Target roster entry ID"),
    changed_by: str | None = Query(
        default=None,
        max_length=100,
        description="Optional identifier of manager deleting this entry",
    ),
    db: Session = Depends(get_db),
):
    """
    Endpoint for Module 6 Phase 3 (Delete Roster Entry).
    Locks the target entry, verifies Draft status and absence of referencing
    validation conflicts, records a DELETE audit row, and deletes the entry atomically.
    """
    try:
        return delete_roster_entry(
            db=db,
            entry_id=entry_id,
            changed_by=changed_by,
        )
    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        LookupError,
    ) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RosterEntryReferencedByConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in DELETE /api/roster/entries/%s", entry_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while deleting roster entry.",
        ) from exc


@router.get(
    "/entries",
    response_model=RosterEntriesListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve paginated roster entries with optional filters",
)
def list_roster_entries(
    roster_id: int = Query(..., gt=0, description="Target roster ID"),
    roster_date: date | None = Query(
        default=None,
        description="Optional exact roster date (YYYY-MM-DD)",
    ),
    start_date: date | None = Query(
        default=None,
        description="Optional inclusive start date (YYYY-MM-DD)",
    ),
    end_date: date | None = Query(
        default=None,
        description="Optional inclusive end date (YYYY-MM-DD)",
    ),
    employee_id: int | None = Query(
        default=None,
        gt=0,
        description="Optional employee ID filter",
    ),
    process_id: int | None = Query(
        default=None,
        gt=0,
        description="Optional process ID filter",
    ),
    brand_id: int | None = Query(
        default=None,
        gt=0,
        description="Optional brand ID filter",
    ),
    schedule_status: str | None = Query(
        default=None,
        min_length=1,
        max_length=30,
        description="Optional schedule status filter",
    ),
    page: int = Query(default=1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(
        default=50,
        ge=1,
        le=200,
        description="Number of entries per page (1-200)",
    ),
    db: Session = Depends(get_db),
):
    """
    Endpoint for Module 6 Phase 4 (Retrieve Roster Entries).
    Returns read-only paginated entries joined with employee, assignment,
    process, and brand metadata for any roster status.
    """
    try:
        return get_roster_entries(
            db=db,
            roster_id=roster_id,
            roster_date=roster_date,
            start_date=start_date,
            end_date=end_date,
            employee_id=employee_id,
            process_id=process_id,
            brand_id=brand_id,
            schedule_status=schedule_status,
            page=page,
            page_size=page_size,
        )
    except (
        ProcessNotFoundError,
        RosterNotFoundError,
        RosterEntryNotFoundError,
        LookupError,
    ) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/roster/entries")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while retrieving roster entries.",
        ) from exc


# =============================================================================
# Phase 5: Roster Lifecycle & Dashboard Summary Schemas and Endpoints
# =============================================================================


class RosterMetadataOut(BaseModel):
    roster_id: int
    month: int
    year: int
    version: int
    roster_status: str
    created_at: str | None
    updated_at: str | None
    generated_at: str | None
    created_by: str | None
    entry_count: int


class RostersListResponse(BaseModel):
    page: int
    page_size: int
    total_count: int
    total_pages: int
    has_next: bool
    has_previous: bool
    rosters: list[RosterMetadataOut]
    message: str


class RosterCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int = Field(..., ge=1, le=12, description="Target month (1-12)")
    year: int = Field(..., ge=2000, le=2100, description="Target year (2000-2100)")
    created_by: str | None = Field(
        default=None,
        max_length=100,
        description="Optional creator identifier",
    )


class RosterCreateResponse(RosterMetadataOut):
    message: str


class RosterStatusTransitionResponse(RosterMetadataOut):
    previous_status: str
    message: str


class RosterGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shift_start: time | None = Field(
        default=None,
        description="Optional shift start time (HH:MM or HH:MM:SS) applied to generated entries",
    )
    shift_end: time | None = Field(
        default=None,
        description="Optional shift end time (HH:MM or HH:MM:SS) applied to generated entries",
    )
    changed_by: str | None = Field(
        default=None,
        max_length=100,
        description="Optional operator name recorded in roster_entry_audit",
    )
    weekly_off_mode: Literal["strict_rules", "fair_rotating"] = Field(
        default="strict_rules",
        description="Weekly off policy: 'strict_rules' or 'fair_rotating'",
    )
    weekly_offs_per_week: int = Field(
        default=1,
        ge=1,
        le=2,
        description="Target rotating weekly offs per employee per week (1 or 2)",
    )
    use_preferences: bool = Field(
        default=False,
        description="Apply soft employee scheduling preferences during generation",
    )

    @model_validator(mode="after")
    def validate_shift_window(self) -> "RosterGenerateRequest":
        if (
            self.shift_start is not None
            and self.shift_end is not None
            and self.shift_end <= self.shift_start
        ):
            raise ValueError("shift_end must be greater than shift_start.")
        return self


class GeneratedShortageOut(BaseModel):
    date: str
    process_id: int
    process_name: str | None
    required_staff: int
    assigned_staff: int
    shortage: int


class RosterGenerateResponse(RosterMetadataOut):
    created_entries_count: int
    shift_start: str | None
    shift_end: str | None
    changed_by: str | None
    total_days: int
    total_operational_days: int
    total_processes: int
    total_process_days: int
    total_required_staff: int
    total_assigned_staff: int
    total_shortage: int
    is_fully_staffed: bool
    weekly_off_mode: str = "strict_rules"
    use_preferences: bool = False
    preference_fit_pct: float | None = None
    weekly_off_equity: dict[str, Any] | None = None
    shortages: list[GeneratedShortageOut]
    message: str


class SummaryAssignedEmployeeOut(BaseModel):
    employee_id: int
    employee_code: str
    employee_name: str
    assignment_id: int


class SummaryProcessStaffingOut(BaseModel):
    process_id: int
    process_name: str | None
    required_staff: int
    assigned_staff: int
    shortage: int
    assigned_employees: list[SummaryAssignedEmployeeOut]


class SummaryDailyBreakdownOut(BaseModel):
    date: str
    is_operational_day: bool
    total_required_staff: int
    total_assigned_staff: int
    total_shortage: int
    total_entries: int
    processes: list[SummaryProcessStaffingOut]


class SummaryProcessBreakdownOut(BaseModel):
    process_id: int
    process_code: str
    process_name: str
    brand_id: int
    operational_days: int
    fully_staffed_days: int
    required_staff: int
    assigned_staff: int
    shortage: int
    is_fully_staffed: bool


class RosterDashboardSummaryResponse(RosterMetadataOut):
    total_days: int
    total_operational_days: int
    total_processes: int
    total_process_days: int
    total_entries: int
    total_working_entries: int
    total_required_staff: int
    total_assigned_staff: int
    total_shortage: int
    fully_staffed_process_days: int
    is_fully_staffed: bool
    daily_rosters: list[SummaryDailyBreakdownOut]
    process_breakdown: list[SummaryProcessBreakdownOut]
    message: str


class AuditHistoryItemOut(BaseModel):
    audit_id: int
    roster_id: int
    roster_month: int
    roster_year: int
    roster_version: int
    roster_status: str
    entry_id: int | None
    change_action: str
    old_values: dict[str, Any] | None
    new_values: dict[str, Any] | None
    changed_by: str | None
    changed_at: str | None


class AuditHistoryListResponse(BaseModel):
    page: int
    page_size: int
    total_count: int
    total_pages: int
    has_next: bool
    has_previous: bool
    items: list[AuditHistoryItemOut]
    message: str


@router.get(
    "/audit-history",
    response_model=AuditHistoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve paginated audit trail from roster_entry_audit",
)
def read_audit_history(
    roster_id: int | None = Query(default=None, gt=0, description="Optional roster ID filter"),
    entry_id: int | None = Query(default=None, gt=0, description="Optional entry ID filter"),
    change_action: str | None = Query(
        default=None,
        min_length=1,
        max_length=20,
        description="Optional action filter: CREATE, UPDATE, or DELETE",
    ),
    changed_by: str | None = Query(default=None, max_length=100, description="Optional actor filter"),
    start_date: date | None = Query(default=None, description="Optional start date (YYYY-MM-DD)"),
    end_date: date | None = Query(default=None, description="Optional end date (YYYY-MM-DD)"),
    page: int = Query(default=1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(default=50, ge=1, le=200, description="Items per page (1-200)"),
    db: Session = Depends(get_db),
):
    try:
        return list_roster_audit_history(
            db=db,
            roster_id=roster_id,
            entry_id=entry_id,
            change_action=change_action,
            changed_by=changed_by,
            start_date=start_date,
            end_date=end_date,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/roster/audit-history")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while retrieving audit history.",
        ) from exc


@rosters_router.get(
    "",
    response_model=RostersListResponse,
    status_code=status.HTTP_200_OK,
    summary="List existing rosters with optional month, year, status filters and pagination",
)
def read_rosters_list(
    month: int | None = Query(default=None, ge=1, le=12, description="Optional month (1-12)"),
    year: int | None = Query(default=None, ge=2000, le=2100, description="Optional year (2000-2100)"),
    roster_status: str | None = Query(
        default=None,
        min_length=1,
        max_length=30,
        description="Optional status filter (Draft, Published, Finalised, Archived)",
    ),
    page: int = Query(default=1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(default=50, ge=1, le=200, description="Items per page (1-200)"),
    db: Session = Depends(get_db),
):
    try:
        return list_rosters(
            db=db,
            month=month,
            year=year,
            roster_status=roster_status,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/rosters")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while listing rosters.",
        ) from exc


@rosters_router.post(
    "",
    response_model=RosterCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new Draft roster for a month and year",
)
def create_draft_roster(
    payload: RosterCreateRequest,
    db: Session = Depends(get_db),
):
    try:
        return create_roster(
            db=db,
            month=payload.month,
            year=payload.year,
            created_by=payload.created_by,
        )
    except DuplicateDraftRosterError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in POST /api/rosters")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while creating Draft roster.",
        ) from exc


@rosters_router.post(
    "/{roster_id}/generate",
    response_model=RosterGenerateResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate and save monthly roster entries for an empty Draft roster",
)
def generate_and_save_roster_endpoint(
    roster_id: int = Path(..., gt=0, description="Target empty Draft roster ID"),
    payload: RosterGenerateRequest | None = Body(default=None),
    db: Session = Depends(get_db),
):
    try:
        return commit_generated_monthly_roster(
            db=db,
            roster_id=roster_id,
            shift_start=payload.shift_start if payload is not None else None,
            shift_end=payload.shift_end if payload is not None else None,
            changed_by=payload.changed_by if payload is not None else None,
            weekly_off_mode=payload.weekly_off_mode if payload is not None else "strict_rules",
            weekly_offs_per_week=payload.weekly_offs_per_week if payload is not None else 1,
            use_preferences=payload.use_preferences if payload is not None else False,
        )
    except (ProcessNotFoundError, RosterNotFoundError, RosterEntryNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (RosterAlreadyPopulatedError, DuplicateRosterEntryError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (DraftRosterRequiredError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in POST /api/rosters/%s/generate", roster_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while generating and saving roster entries.",
        ) from exc


@rosters_router.post(
    "/{roster_id}/publish",
    response_model=RosterStatusTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Publish an existing Draft roster (Draft -> Published)",
)
def publish_roster_endpoint(
    roster_id: int = Path(..., gt=0, description="Target roster ID"),
    db: Session = Depends(get_db),
):
    try:
        return publish_roster(db=db, roster_id=roster_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidRosterStatusTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in POST /api/rosters/%s/publish", roster_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while publishing roster.",
        ) from exc


@rosters_router.post(
    "/{roster_id}/finalise",
    response_model=RosterStatusTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Finalise an existing Published roster (Published -> Finalised)",
)
def finalise_roster_endpoint(
    roster_id: int = Path(..., gt=0, description="Target roster ID"),
    db: Session = Depends(get_db),
):
    try:
        return finalise_roster(db=db, roster_id=roster_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidRosterStatusTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in POST /api/rosters/%s/finalise", roster_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while finalising roster.",
        ) from exc


@rosters_router.get(
    "/{roster_id}/summary",
    response_model=RosterDashboardSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve read-only dashboard staffing summary and daily/process breakdowns for any roster",
)
def read_roster_dashboard_summary(
    roster_id: int = Path(..., gt=0, description="Target roster ID"),
    db: Session = Depends(get_db),
):
    try:
        return get_roster_summary(db=db, roster_id=roster_id)
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/rosters/%s/summary", roster_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while retrieving roster summary.",
        ) from exc


@rosters_router.get(
    "/{roster_id}/export",
    status_code=status.HTTP_200_OK,
    summary="Export filtered roster entries to CSV, Excel (.xlsx), or TSV for Google Sheets",
)
def export_roster_endpoint(
    roster_id: int = Path(..., gt=0, description="Target roster ID"),
    export_format: Literal["csv", "xlsx", "tsv"] = Query(
        default="csv",
        alias="format",
        description="Output format: csv, xlsx, or tsv",
    ),
    roster_date: date | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    employee_id: int | None = Query(default=None, gt=0),
    process_id: int | None = Query(default=None, gt=0),
    brand_id: int | None = Query(default=None, gt=0),
    schedule_status: str | None = Query(default=None),
    include_summary: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    try:
        exported = export_roster_data(
            db=db,
            roster_id=roster_id,
            export_format=export_format,
            roster_date=roster_date,
            start_date=start_date,
            end_date=end_date,
            employee_id=employee_id,
            process_id=process_id,
            brand_id=brand_id,
            schedule_status=schedule_status,
            include_summary=include_summary,
        )
        headers = {
            "Content-Disposition": f'attachment; filename="{exported["filename"]}"',
            "X-Export-Row-Count": str(exported["row_count"]),
        }
        return Response(
            content=exported["content"],
            media_type=exported["media_type"],
            headers=headers,
        )
    except RosterNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error in GET /api/rosters/%s/export", roster_id)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while exporting roster data.",
        ) from exc