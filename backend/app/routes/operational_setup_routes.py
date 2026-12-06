from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.master_data_routes import _PaginatedListResponse, _handle_master_exception
from app.services.operational_setup_service import (
    create_comp_off,
    create_employee_availability,
    create_holiday_calendar,
    create_holiday_calendar_brand,
    create_leave,
    create_process_rule,
    create_public_holiday,
    delete_comp_off,
    delete_employee_availability,
    delete_holiday_calendar,
    delete_holiday_calendar_brand,
    delete_leave,
    delete_process_rule,
    delete_public_holiday,
    get_comp_off_by_id,
    get_employee_availability_by_id,
    get_holiday_calendar_brand_by_id,
    get_holiday_calendar_by_id,
    get_leave_by_id,
    get_process_rule_by_id,
    get_public_holiday_by_id,
    list_comp_offs,
    list_employee_availability,
    list_holiday_calendar_brands,
    list_holiday_calendars,
    list_leaves,
    list_process_rules,
    list_public_holidays,
    setup_employee_weekly_availability,
    update_comp_off,
    update_employee_availability,
    update_holiday_calendar,
    update_holiday_calendar_brand,
    update_leave,
    update_process_rule,
    update_public_holiday,
)


def _validate_patch_model(
    model: BaseModel, non_null_fields: tuple[str, ...], entity_label: str
) -> None:
    for field_name in non_null_fields:
        if field_name in model.model_fields_set and getattr(model, field_name) is None:
            raise ValueError(f"{field_name} cannot be null.")
    if not model.model_fields_set:
        raise ValueError(f"At least one {entity_label} field must be provided to update.")


# =============================================================================
# Availability Schemas
# =============================================================================


class AvailabilityOut(BaseModel):
    availability_id: int
    employee_id: int
    employee_code: str | None
    employee_name: str | None
    employee_status: str | None
    day_of_week: int
    weekday_name: str
    availability_type: str
    effective_from: str | None
    effective_to: str | None
    created_at: str | None


class AvailabilityListResponse(_PaginatedListResponse):
    items: list[AvailabilityOut]


class AvailabilityCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int = Field(..., gt=0)
    day_of_week: int = Field(..., ge=0, le=6)
    availability_type: str = Field(..., min_length=1, max_length=30)
    effective_from: date = Field(...)
    effective_to: date | None = Field(default=None)


class AvailabilityWeeklyDayItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day_of_week: int = Field(..., ge=0, le=6)
    availability_type: str = Field(..., min_length=1, max_length=30)


class AvailabilityWeeklySetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int = Field(..., gt=0)
    effective_from: date = Field(...)
    effective_to: date | None = Field(default=None)
    days: list[AvailabilityWeeklyDayItem] = Field(..., min_length=1, max_length=7)


class AvailabilityWeeklySetupResponse(BaseModel):
    employee_id: int
    employee_name: str
    created_count: int
    items: list[AvailabilityOut]
    auto_regeneration: dict[str, Any] | None = None
    message: str


class AvailabilityUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int | None = Field(default=None, gt=0)
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    availability_type: str | None = Field(default=None, min_length=1, max_length=30)
    effective_from: date | None = Field(default=None)
    effective_to: date | None = Field(default=None)

    @model_validator(mode="after")
    def validate_patch(self) -> "AvailabilityUpdateRequest":
        _validate_patch_model(
            self,
            ("employee_id", "day_of_week", "availability_type", "effective_from"),
            "availability",
        )
        return self


class AvailabilityMutationResponse(AvailabilityOut):
    auto_regeneration: dict[str, Any] | None = None
    message: str


class AvailabilityDeleteResponse(BaseModel):
    availability_id: int
    message: str


# =============================================================================
# Leave Schemas
# =============================================================================


class LeaveOut(BaseModel):
    leave_id: int
    employee_id: int
    employee_code: str | None
    employee_name: str | None
    employee_status: str | None
    start_date: str | None
    end_date: str | None
    days_count: int
    leave_type: str
    reason: str | None
    status: str
    approved_by: str | None
    created_at: str | None


class LeaveListResponse(_PaginatedListResponse):
    items: list[LeaveOut]


class LeaveCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int = Field(..., gt=0)
    start_date: date = Field(...)
    end_date: date = Field(...)
    leave_type: str = Field(..., min_length=1, max_length=30)
    reason: str | None = Field(default=None)
    status: str | None = Field(default="Pending", max_length=20)
    approved_by: str | None = Field(default=None, max_length=100)


class LeaveUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int | None = Field(default=None, gt=0)
    start_date: date | None = Field(default=None)
    end_date: date | None = Field(default=None)
    leave_type: str | None = Field(default=None, min_length=1, max_length=30)
    reason: str | None = Field(default=None)
    status: str | None = Field(default=None, min_length=1, max_length=20)
    approved_by: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_patch(self) -> "LeaveUpdateRequest":
        _validate_patch_model(
            self,
            ("employee_id", "start_date", "end_date", "leave_type", "status"),
            "leave",
        )
        return self


class LeaveMutationResponse(LeaveOut):
    auto_regeneration: dict[str, Any] | None = None
    message: str


class LeaveDeleteResponse(BaseModel):
    leave_id: int
    message: str


# =============================================================================
# Comp-Off Schemas
# =============================================================================


class CompOffOut(BaseModel):
    comp_off_id: int
    employee_id: int
    employee_code: str | None
    employee_name: str | None
    employee_status: str | None
    earned_date: str | None
    off_date: str | None
    status: str
    approved_by: str | None
    created_at: str | None


class CompOffListResponse(_PaginatedListResponse):
    items: list[CompOffOut]


class CompOffCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int = Field(..., gt=0)
    earned_date: date = Field(...)
    off_date: date | None = Field(default=None)
    status: str | None = Field(default="Pending", max_length=20)
    approved_by: str | None = Field(default=None, max_length=100)


class CompOffUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int | None = Field(default=None, gt=0)
    earned_date: date | None = Field(default=None)
    off_date: date | None = Field(default=None)
    status: str | None = Field(default=None, min_length=1, max_length=20)
    approved_by: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_patch(self) -> "CompOffUpdateRequest":
        _validate_patch_model(
            self, ("employee_id", "earned_date", "status"), "comp-off"
        )
        return self


class CompOffMutationResponse(CompOffOut):
    auto_regeneration: dict[str, Any] | None = None
    message: str


class CompOffDeleteResponse(BaseModel):
    comp_off_id: int
    message: str


# =============================================================================
# Holiday Calendar, Public Holiday & Brand Link Schemas
# =============================================================================


class CalendarAssignedBrandOut(BaseModel):
    id: int
    brand_id: int
    brand_code: str | None
    brand_name: str | None
    brand_status: str | None
    effective_from: str | None
    effective_to: str | None


class HolidayCalendarOut(BaseModel):
    calendar_id: int
    calendar_name: str
    description: str | None
    status: str
    created_at: str | None
    holiday_count: int
    brand_assignment_count: int
    assigned_brands: list[CalendarAssignedBrandOut]


class HolidayCalendarHolidayItem(BaseModel):
    holiday_id: int
    calendar_id: int
    holiday_name: str
    holiday_date: str | None
    description: str | None
    created_at: str | None


class HolidayCalendarDetailOut(HolidayCalendarOut):
    holidays: list[HolidayCalendarHolidayItem]


class HolidayCalendarListResponse(_PaginatedListResponse):
    items: list[HolidayCalendarOut]


class HolidayCalendarCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calendar_name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(default=None)
    status: str | None = Field(default="Active", max_length=20)


class HolidayCalendarUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calendar_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None)
    status: str | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_patch(self) -> "HolidayCalendarUpdateRequest":
        _validate_patch_model(
            self, ("calendar_name", "status"), "holiday calendar"
        )
        return self


class HolidayCalendarMutationResponse(HolidayCalendarOut):
    message: str


class HolidayCalendarDeleteResponse(BaseModel):
    calendar_id: int
    message: str


class PublicHolidayOut(BaseModel):
    holiday_id: int
    calendar_id: int
    calendar_name: str | None
    calendar_status: str | None
    holiday_name: str
    holiday_date: str | None
    description: str | None
    created_at: str | None
    assigned_brands: list[CalendarAssignedBrandOut]


class PublicHolidayListResponse(_PaginatedListResponse):
    items: list[PublicHolidayOut]


class PublicHolidayCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calendar_id: int = Field(..., gt=0)
    holiday_name: str = Field(..., min_length=1, max_length=100)
    holiday_date: date = Field(...)
    description: str | None = Field(default=None)


class PublicHolidayUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calendar_id: int | None = Field(default=None, gt=0)
    holiday_name: str | None = Field(default=None, min_length=1, max_length=100)
    holiday_date: date | None = Field(default=None)
    description: str | None = Field(default=None)

    @model_validator(mode="after")
    def validate_patch(self) -> "PublicHolidayUpdateRequest":
        _validate_patch_model(
            self,
            ("calendar_id", "holiday_name", "holiday_date"),
            "public holiday",
        )
        return self


class PublicHolidayMutationResponse(PublicHolidayOut):
    message: str


class PublicHolidayDeleteResponse(BaseModel):
    holiday_id: int
    message: str


class HolidayCalendarBrandOut(BaseModel):
    id: int
    calendar_id: int
    calendar_name: str | None
    calendar_status: str | None
    brand_id: int
    brand_code: str | None
    brand_name: str | None
    brand_status: str | None
    effective_from: str | None
    effective_to: str | None


class HolidayCalendarBrandListResponse(_PaginatedListResponse):
    items: list[HolidayCalendarBrandOut]


class HolidayCalendarBrandCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calendar_id: int = Field(..., gt=0)
    brand_id: int = Field(..., gt=0)
    effective_from: date = Field(...)
    effective_to: date | None = Field(default=None)


class HolidayCalendarBrandUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calendar_id: int | None = Field(default=None, gt=0)
    brand_id: int | None = Field(default=None, gt=0)
    effective_from: date | None = Field(default=None)
    effective_to: date | None = Field(default=None)

    @model_validator(mode="after")
    def validate_patch(self) -> "HolidayCalendarBrandUpdateRequest":
        _validate_patch_model(
            self,
            ("calendar_id", "brand_id", "effective_from"),
            "brand calendar assignment",
        )
        return self


class HolidayCalendarBrandMutationResponse(HolidayCalendarBrandOut):
    message: str


class HolidayCalendarBrandDeleteResponse(BaseModel):
    id: int
    message: str


# =============================================================================
# Process Staffing Rule & Day Rule Schemas
# =============================================================================


class ProcessDayRuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day_of_week: int = Field(..., ge=0, le=6)
    is_operational: bool = Field(default=True)
    minimum_staff: int = Field(default=0, ge=0)


class ProcessDayRuleOut(BaseModel):
    day_rule_id: int
    rule_id: int
    day_of_week: int
    weekday_name: str
    is_operational: bool
    minimum_staff: int


class ProcessRuleOut(BaseModel):
    rule_id: int
    process_id: int
    process_code: str | None
    process_name: str | None
    process_status: str | None
    brand_id: int | None
    brand_code: str | None
    brand_name: str | None
    operating_type: str
    effective_from: str | None
    effective_to: str | None
    created_at: str | None
    operational_days_count: int
    day_rules: list[ProcessDayRuleOut]


class ProcessRuleListResponse(_PaginatedListResponse):
    items: list[ProcessRuleOut]


class ProcessRuleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    process_id: int = Field(..., gt=0)
    operating_type: str | None = Field(default="Weekly", min_length=1, max_length=30)
    effective_from: date = Field(...)
    effective_to: date | None = Field(default=None)
    day_rules: list[ProcessDayRuleIn] | None = Field(default=None, max_length=7)


class ProcessRuleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    process_id: int | None = Field(default=None, gt=0)
    operating_type: str | None = Field(default=None, min_length=1, max_length=30)
    effective_from: date | None = Field(default=None)
    effective_to: date | None = Field(default=None)
    day_rules: list[ProcessDayRuleIn] | None = Field(default=None, max_length=7)

    @model_validator(mode="after")
    def validate_patch(self) -> "ProcessRuleUpdateRequest":
        _validate_patch_model(
            self,
            ("process_id", "operating_type", "effective_from", "day_rules"),
            "process staffing rule",
        )
        return self


class ProcessRuleMutationResponse(ProcessRuleOut):
    message: str


class ProcessRuleDeleteResponse(BaseModel):
    rule_id: int
    message: str


# =============================================================================
# Routers & Endpoints
# =============================================================================

availability_router = APIRouter(
    prefix="/api/employee-availability", tags=["Employee Availability"]
)
leaves_router = APIRouter(prefix="/api/leaves", tags=["Leaves"])
comp_offs_router = APIRouter(prefix="/api/comp-offs", tags=["Comp-Offs"])
holiday_calendars_router = APIRouter(
    prefix="/api/holiday-calendars", tags=["Holiday Calendars"]
)
public_holidays_router = APIRouter(
    prefix="/api/public-holidays", tags=["Public Holidays"]
)
holiday_calendar_brands_router = APIRouter(
    prefix="/api/holiday-calendar-brands", tags=["Holiday Calendar Brands"]
)
process_rules_router = APIRouter(
    prefix="/api/process-rules", tags=["Process Staffing Rules"]
)


# --- Employee Availability Endpoints ---


@availability_router.get("", response_model=AvailabilityListResponse)
def get_availability_list_endpoint(
    search: str | None = Query(default=None),
    employee_id: int | None = Query(default=None, gt=0),
    day_of_week: int | None = Query(default=None, ge=0, le=6),
    availability_type: str | None = Query(default=None),
    active_on: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_employee_availability(
            db,
            search=search,
            employee_id=employee_id,
            day_of_week=day_of_week,
            availability_type=availability_type,
            active_on=active_on,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing employee availability") from exc


@availability_router.get("/{availability_id}", response_model=AvailabilityOut)
def get_availability_detail_endpoint(
    availability_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_employee_availability_by_id(db, availability_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "fetching employee availability") from exc


@availability_router.post(
    "", response_model=AvailabilityMutationResponse, status_code=status.HTTP_201_CREATED
)
def create_availability_endpoint(
    payload: AvailabilityCreateRequest,
    auto_regenerate: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return create_employee_availability(
            db, **payload.model_dump(), auto_regenerate=auto_regenerate
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "creating employee availability") from exc


@availability_router.post(
    "/weekly-setup",
    response_model=AvailabilityWeeklySetupResponse,
    status_code=status.HTTP_201_CREATED,
)
def setup_weekly_availability_endpoint(
    payload: AvailabilityWeeklySetupRequest,
    auto_regenerate: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return setup_employee_weekly_availability(
            db, **payload.model_dump(), auto_regenerate=auto_regenerate
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "setting up weekly employee availability") from exc


@availability_router.patch("/{availability_id}", response_model=AvailabilityMutationResponse)
def update_availability_endpoint(
    payload: AvailabilityUpdateRequest,
    availability_id: int = Path(..., gt=0),
    auto_regenerate: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        updates = payload.model_dump(exclude_unset=True)
        return update_employee_availability(
            db, availability_id, auto_regenerate=auto_regenerate, **updates
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "updating employee availability") from exc


@availability_router.delete("/{availability_id}", response_model=AvailabilityDeleteResponse)
def delete_availability_endpoint(
    availability_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return delete_employee_availability(db, availability_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting employee availability") from exc


# --- Leaves Endpoints ---


@leaves_router.get("", response_model=LeaveListResponse)
def get_leaves_list_endpoint(
    search: str | None = Query(default=None),
    employee_id: int | None = Query(default=None, gt=0),
    status_filter: str | None = Query(default=None, alias="status"),
    leave_type: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_leaves(
            db,
            search=search,
            employee_id=employee_id,
            status=status_filter,
            leave_type=leave_type,
            start_date=start_date,
            end_date=end_date,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing leaves") from exc


@leaves_router.get("/{leave_id}", response_model=LeaveOut)
def get_leave_detail_endpoint(
    leave_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_leave_by_id(db, leave_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "fetching leave request") from exc


@leaves_router.post(
    "", response_model=LeaveMutationResponse, status_code=status.HTTP_201_CREATED
)
def create_leave_endpoint(
    payload: LeaveCreateRequest,
    auto_regenerate: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return create_leave(db, **payload.model_dump(), auto_regenerate=auto_regenerate)
    except Exception as exc:
        raise _handle_master_exception(exc, "creating leave request") from exc


@leaves_router.patch("/{leave_id}", response_model=LeaveMutationResponse)
def update_leave_endpoint(
    payload: LeaveUpdateRequest,
    leave_id: int = Path(..., gt=0),
    auto_regenerate: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        updates = payload.model_dump(exclude_unset=True)
        return update_leave(db, leave_id, auto_regenerate=auto_regenerate, **updates)
    except Exception as exc:
        raise _handle_master_exception(exc, "updating leave request") from exc


@leaves_router.delete("/{leave_id}", response_model=LeaveDeleteResponse)
def delete_leave_endpoint(
    leave_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return delete_leave(db, leave_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting leave request") from exc


# --- Comp-Offs Endpoints ---


@comp_offs_router.get("", response_model=CompOffListResponse)
def get_comp_offs_list_endpoint(
    search: str | None = Query(default=None),
    employee_id: int | None = Query(default=None, gt=0),
    status_filter: str | None = Query(default=None, alias="status"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_comp_offs(
            db,
            search=search,
            employee_id=employee_id,
            status=status_filter,
            start_date=start_date,
            end_date=end_date,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing comp-offs") from exc


@comp_offs_router.get("/{comp_off_id}", response_model=CompOffOut)
def get_comp_off_detail_endpoint(
    comp_off_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_comp_off_by_id(db, comp_off_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "fetching comp-off") from exc


@comp_offs_router.post(
    "", response_model=CompOffMutationResponse, status_code=status.HTTP_201_CREATED
)
def create_comp_off_endpoint(
    payload: CompOffCreateRequest,
    auto_regenerate: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return create_comp_off(db, **payload.model_dump(), auto_regenerate=auto_regenerate)
    except Exception as exc:
        raise _handle_master_exception(exc, "creating comp-off") from exc


@comp_offs_router.patch("/{comp_off_id}", response_model=CompOffMutationResponse)
def update_comp_off_endpoint(
    payload: CompOffUpdateRequest,
    comp_off_id: int = Path(..., gt=0),
    auto_regenerate: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        updates = payload.model_dump(exclude_unset=True)
        return update_comp_off(db, comp_off_id, auto_regenerate=auto_regenerate, **updates)
    except Exception as exc:
        raise _handle_master_exception(exc, "updating comp-off") from exc


@comp_offs_router.delete("/{comp_off_id}", response_model=CompOffDeleteResponse)
def delete_comp_off_endpoint(
    comp_off_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return delete_comp_off(db, comp_off_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting comp-off") from exc


# --- Holiday Calendars Endpoints ---


@holiday_calendars_router.get("", response_model=HolidayCalendarListResponse)
def get_holiday_calendars_endpoint(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    brand_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_holiday_calendars(
            db,
            search=search,
            status=status_filter,
            brand_id=brand_id,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing holiday calendars") from exc


@holiday_calendars_router.get("/{calendar_id}", response_model=HolidayCalendarDetailOut)
def get_holiday_calendar_detail_endpoint(
    calendar_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_holiday_calendar_by_id(db, calendar_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "fetching holiday calendar") from exc


@holiday_calendars_router.post(
    "", response_model=HolidayCalendarMutationResponse, status_code=status.HTTP_201_CREATED
)
def create_holiday_calendar_endpoint(
    payload: HolidayCalendarCreateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return create_holiday_calendar(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "creating holiday calendar") from exc


@holiday_calendars_router.patch("/{calendar_id}", response_model=HolidayCalendarMutationResponse)
def update_holiday_calendar_endpoint(
    payload: HolidayCalendarUpdateRequest,
    calendar_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        updates = payload.model_dump(exclude_unset=True)
        return update_holiday_calendar(db, calendar_id, **updates)
    except Exception as exc:
        raise _handle_master_exception(exc, "updating holiday calendar") from exc


@holiday_calendars_router.delete("/{calendar_id}", response_model=HolidayCalendarDeleteResponse)
def delete_holiday_calendar_endpoint(
    calendar_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return delete_holiday_calendar(db, calendar_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting holiday calendar") from exc


# --- Public Holidays Endpoints ---


@public_holidays_router.get("", response_model=PublicHolidayListResponse)
def get_public_holidays_endpoint(
    search: str | None = Query(default=None),
    calendar_id: int | None = Query(default=None, gt=0),
    brand_id: int | None = Query(default=None, gt=0),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_public_holidays(
            db,
            search=search,
            calendar_id=calendar_id,
            brand_id=brand_id,
            start_date=start_date,
            end_date=end_date,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing public holidays") from exc


@public_holidays_router.get("/{holiday_id}", response_model=PublicHolidayOut)
def get_public_holiday_detail_endpoint(
    holiday_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_public_holiday_by_id(db, holiday_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "fetching public holiday") from exc


@public_holidays_router.post(
    "", response_model=PublicHolidayMutationResponse, status_code=status.HTTP_201_CREATED
)
def create_public_holiday_endpoint(
    payload: PublicHolidayCreateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return create_public_holiday(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "creating public holiday") from exc


@public_holidays_router.patch("/{holiday_id}", response_model=PublicHolidayMutationResponse)
def update_public_holiday_endpoint(
    payload: PublicHolidayUpdateRequest,
    holiday_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        updates = payload.model_dump(exclude_unset=True)
        return update_public_holiday(db, holiday_id, **updates)
    except Exception as exc:
        raise _handle_master_exception(exc, "updating public holiday") from exc


@public_holidays_router.delete("/{holiday_id}", response_model=PublicHolidayDeleteResponse)
def delete_public_holiday_endpoint(
    holiday_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return delete_public_holiday(db, holiday_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting public holiday") from exc


# --- Holiday Calendar Brand Assignments Endpoints ---


@holiday_calendar_brands_router.get("", response_model=HolidayCalendarBrandListResponse)
def get_holiday_calendar_brands_endpoint(
    calendar_id: int | None = Query(default=None, gt=0),
    brand_id: int | None = Query(default=None, gt=0),
    active_on: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_holiday_calendar_brands(
            db,
            calendar_id=calendar_id,
            brand_id=brand_id,
            active_on=active_on,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing brand holiday calendar assignments") from exc


@holiday_calendar_brands_router.get("/{link_id}", response_model=HolidayCalendarBrandOut)
def get_holiday_calendar_brand_detail_endpoint(
    link_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_holiday_calendar_brand_by_id(db, link_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "fetching brand holiday calendar assignment") from exc


@holiday_calendar_brands_router.post(
    "",
    response_model=HolidayCalendarBrandMutationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_holiday_calendar_brand_endpoint(
    payload: HolidayCalendarBrandCreateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return create_holiday_calendar_brand(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "assigning holiday calendar to brand") from exc


@holiday_calendar_brands_router.patch(
    "/{link_id}", response_model=HolidayCalendarBrandMutationResponse
)
def update_holiday_calendar_brand_endpoint(
    payload: HolidayCalendarBrandUpdateRequest,
    link_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        updates = payload.model_dump(exclude_unset=True)
        return update_holiday_calendar_brand(db, link_id, **updates)
    except Exception as exc:
        raise _handle_master_exception(exc, "updating brand holiday calendar assignment") from exc


@holiday_calendar_brands_router.delete(
    "/{link_id}", response_model=HolidayCalendarBrandDeleteResponse
)
def delete_holiday_calendar_brand_endpoint(
    link_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return delete_holiday_calendar_brand(db, link_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting brand holiday calendar assignment") from exc


# --- Process Staffing Rules Endpoints ---


@process_rules_router.get("", response_model=ProcessRuleListResponse)
def get_process_rules_list_endpoint(
    search: str | None = Query(default=None),
    process_id: int | None = Query(default=None, gt=0),
    brand_id: int | None = Query(default=None, gt=0),
    active_on: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return list_process_rules(
            db,
            search=search,
            process_id=process_id,
            brand_id=brand_id,
            active_on=active_on,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing process staffing rules") from exc


@process_rules_router.get("/{rule_id}", response_model=ProcessRuleOut)
def get_process_rule_detail_endpoint(
    rule_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return get_process_rule_by_id(db, rule_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "fetching process staffing rule") from exc


@process_rules_router.post(
    "", response_model=ProcessRuleMutationResponse, status_code=status.HTTP_201_CREATED
)
def create_process_rule_endpoint(
    payload: ProcessRuleCreateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return create_process_rule(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "creating process staffing rule") from exc


@process_rules_router.patch("/{rule_id}", response_model=ProcessRuleMutationResponse)
def update_process_rule_endpoint(
    payload: ProcessRuleUpdateRequest,
    rule_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        updates = payload.model_dump(exclude_unset=True)
        return update_process_rule(db, rule_id, **updates)
    except Exception as exc:
        raise _handle_master_exception(exc, "updating process staffing rule") from exc


@process_rules_router.delete("/{rule_id}", response_model=ProcessRuleDeleteResponse)
def delete_process_rule_endpoint(
    rule_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return delete_process_rule(db, rule_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting process staffing rule") from exc
