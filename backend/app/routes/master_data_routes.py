from datetime import date
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.master_data_service import (
    MasterDataConflictError,
    MasterDataNotFoundError,
    create_brand,
    create_employee,
    create_employee_assignment,
    create_pod,
    create_process,
    delete_brand,
    delete_employee,
    delete_employee_assignment,
    delete_pod,
    delete_process,
    get_brand_by_id,
    get_employee_assignment_by_id,
    get_employee_by_id,
    get_pod_by_id,
    get_process_by_id,
    list_brands,
    list_employee_assignments,
    list_employees,
    list_pods,
    list_processes,
    update_brand,
    update_employee,
    update_employee_assignment,
    update_pod,
    update_process,
)

logger = logging.getLogger(__name__)


def _handle_master_exception(exc: Exception, op_label: str) -> HTTPException:
    if isinstance(exc, MasterDataNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, MasterDataConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    logger.exception("Unexpected error during %s", op_label)
    return HTTPException(status_code=500, detail=f"Internal server error while {op_label}.")


# =============================================================================
# Shared Pagination Base & Schemas
# =============================================================================


class _PaginatedListResponse(BaseModel):
    page: int
    page_size: int
    total_count: int
    total_pages: int
    has_next: bool
    has_previous: bool
    message: str


# --- Pods Schemas ---
class PodOut(BaseModel):
    pod_id: int
    pod_name: str
    description: str | None
    status: str
    created_at: str | None
    member_count: int


class PodMemberSummaryOut(BaseModel):
    employee_id: int
    employee_code: str
    full_name: str
    status: str


class PodDetailOut(PodOut):
    members: list[PodMemberSummaryOut]


class PodListResponse(_PaginatedListResponse):
    items: list[PodOut]


class PodCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pod_name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(default=None)
    status: str | None = Field(default="Active", max_length=20)


class PodUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pod_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None)
    status: str | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_non_empty(self) -> "PodUpdateRequest":
        if "pod_name" in self.model_fields_set and self.pod_name is None:
            raise ValueError("pod_name cannot be null.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status cannot be null.")
        if not self.model_fields_set:
            raise ValueError("At least one pod field must be provided to update.")
        return self


class PodMutationResponse(PodOut):
    message: str


class PodDeleteResponse(BaseModel):
    pod_id: int
    message: str


# --- Brands Schemas ---
class BrandOut(BaseModel):
    brand_id: int
    brand_code: str
    brand_name: str
    description: str | None
    status: str
    created_at: str | None
    process_count: int


class BrandListResponse(_PaginatedListResponse):
    items: list[BrandOut]


class BrandCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand_code: str = Field(..., min_length=1, max_length=20)
    brand_name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(default=None)
    status: str | None = Field(default="Active", max_length=20)


class BrandUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand_code: str | None = Field(default=None, min_length=1, max_length=20)
    brand_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None)
    status: str | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_non_empty(self) -> "BrandUpdateRequest":
        for req_field in ("brand_code", "brand_name", "status"):
            if req_field in self.model_fields_set and getattr(self, req_field) is None:
                raise ValueError(f"{req_field} cannot be null.")
        if not self.model_fields_set:
            raise ValueError("At least one brand field must be provided to update.")
        return self


class BrandMutationResponse(BrandOut):
    message: str


class BrandDeleteResponse(BaseModel):
    brand_id: int
    message: str


# --- Processes Schemas ---
class ProcessOut(BaseModel):
    process_id: int
    brand_id: int
    brand_code: str | None
    brand_name: str | None
    brand_status: str | None
    process_code: str
    process_name: str
    description: str | None
    status: str
    created_at: str | None
    assignment_count: int


class ProcessListResponse(_PaginatedListResponse):
    items: list[ProcessOut]


class ProcessCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand_id: int = Field(..., gt=0)
    process_code: str = Field(..., min_length=1, max_length=20)
    process_name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(default=None)
    status: str | None = Field(default="Active", max_length=20)


class ProcessUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand_id: int | None = Field(default=None, gt=0)
    process_code: str | None = Field(default=None, min_length=1, max_length=20)
    process_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None)
    status: str | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_non_empty(self) -> "ProcessUpdateRequest":
        for req_field in ("brand_id", "process_code", "process_name", "status"):
            if req_field in self.model_fields_set and getattr(self, req_field) is None:
                raise ValueError(f"{req_field} cannot be null.")
        if not self.model_fields_set:
            raise ValueError("At least one process field must be provided to update.")
        return self


class ProcessMutationResponse(ProcessOut):
    message: str


class ProcessDeleteResponse(BaseModel):
    process_id: int
    message: str


# --- Employees Schemas ---
class EmployeeOut(BaseModel):
    employee_id: int
    employee_code: str
    full_name: str
    email: str | None
    phone: str | None
    joining_date: str | None
    pod_id: int | None
    pod_name: str | None
    pod_status: str | None
    status: str
    created_at: str | None
    assignment_count: int


class EmployeeListResponse(_PaginatedListResponse):
    items: list[EmployeeOut]


class EmployeeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_code: str = Field(..., min_length=1, max_length=20)
    full_name: str = Field(..., min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=150)
    phone: str | None = Field(default=None, max_length=15)
    joining_date: date | None = Field(default=None)
    pod_id: int | None = Field(default=None, gt=0)
    status: str | None = Field(default="Active", max_length=20)


class EmployeeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_code: str | None = Field(default=None, min_length=1, max_length=20)
    full_name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=150)
    phone: str | None = Field(default=None, max_length=15)
    joining_date: date | None = Field(default=None)
    pod_id: int | None = Field(default=None, gt=0)
    status: str | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_non_empty(self) -> "EmployeeUpdateRequest":
        for req_field in ("employee_code", "full_name", "status"):
            if req_field in self.model_fields_set and getattr(self, req_field) is None:
                raise ValueError(f"{req_field} cannot be null.")
        if not self.model_fields_set:
            raise ValueError("At least one employee field must be provided to update.")
        return self


class EmployeeMutationResponse(EmployeeOut):
    message: str


class EmployeeDeleteResponse(BaseModel):
    employee_id: int
    message: str


# --- Employee Assignments Schemas ---
class EmployeeAssignmentOut(BaseModel):
    assignment_id: int
    employee_id: int
    employee_code: str | None
    employee_name: str | None
    employee_status: str | None
    brand_id: int
    brand_code: str | None
    brand_name: str | None
    process_id: int
    process_code: str | None
    process_name: str | None
    start_date: str | None
    end_date: str | None
    status: str
    created_at: str | None
    roster_entry_count: int


class EmployeeAssignmentListResponse(_PaginatedListResponse):
    items: list[EmployeeAssignmentOut]


class EmployeeAssignmentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int = Field(..., gt=0)
    brand_id: int = Field(..., gt=0)
    process_id: int = Field(..., gt=0)
    start_date: date = Field(...)
    end_date: date | None = Field(default=None)
    status: str | None = Field(default="Active", max_length=20)


class EmployeeAssignmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int | None = Field(default=None, gt=0)
    brand_id: int | None = Field(default=None, gt=0)
    process_id: int | None = Field(default=None, gt=0)
    start_date: date | None = Field(default=None)
    end_date: date | None = Field(default=None)
    status: str | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_non_empty(self) -> "EmployeeAssignmentUpdateRequest":
        for req_field in ("employee_id", "brand_id", "process_id", "start_date", "status"):
            if req_field in self.model_fields_set and getattr(self, req_field) is None:
                raise ValueError(f"{req_field} cannot be null.")
        if not self.model_fields_set:
            raise ValueError("At least one assignment field must be provided to update.")
        return self


class EmployeeAssignmentMutationResponse(EmployeeAssignmentOut):
    message: str


class EmployeeAssignmentDeleteResponse(BaseModel):
    assignment_id: int
    message: str


# =============================================================================
# Routers
# =============================================================================

employees_router = APIRouter(prefix="/api/employees", tags=["Employees"])
brands_router = APIRouter(prefix="/api/brands", tags=["Brands"])
processes_router = APIRouter(prefix="/api/processes", tags=["Processes"])
pods_router = APIRouter(prefix="/api/pods", tags=["Pods"])
assignments_router = APIRouter(
    prefix="/api/employee-assignments", tags=["Employee Assignments"]
)


def _extract_patch_kwargs(model_instance: BaseModel) -> dict[str, Any]:
    return {
        field_name: getattr(model_instance, field_name)
        for field_name in model_instance.model_fields_set
    }


# --- Employees Endpoints ---
@employees_router.get("", response_model=EmployeeListResponse)
def api_list_employees(
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    pod_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    try:
        return list_employees(
            db, search=search, status=status_filter, pod_id=pod_id, page=page, page_size=page_size
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing employees") from exc


@employees_router.get("/{employee_id}", response_model=EmployeeOut)
def api_get_employee(
    employee_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return get_employee_by_id(db, employee_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "retrieving employee") from exc


@employees_router.post("", response_model=EmployeeMutationResponse, status_code=status.HTTP_201_CREATED)
def api_create_employee(payload: EmployeeCreateRequest, db: Session = Depends(get_db)):
    try:
        return create_employee(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "creating employee") from exc


@employees_router.patch("/{employee_id}", response_model=EmployeeMutationResponse)
def api_update_employee(
    payload: EmployeeUpdateRequest,
    employee_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return update_employee(db, employee_id, **_extract_patch_kwargs(payload))
    except Exception as exc:
        raise _handle_master_exception(exc, "updating employee") from exc


@employees_router.delete("/{employee_id}", response_model=EmployeeDeleteResponse)
def api_delete_employee(
    employee_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return delete_employee(db, employee_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting employee") from exc


# --- Brands Endpoints ---
@brands_router.get("", response_model=BrandListResponse)
def api_list_brands(
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    try:
        return list_brands(db, search=search, status=status_filter, page=page, page_size=page_size)
    except Exception as exc:
        raise _handle_master_exception(exc, "listing brands") from exc


@brands_router.get("/{brand_id}", response_model=BrandOut)
def api_get_brand(brand_id: int = Path(..., gt=0), db: Session = Depends(get_db)):
    try:
        return get_brand_by_id(db, brand_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "retrieving brand") from exc


@brands_router.post("", response_model=BrandMutationResponse, status_code=status.HTTP_201_CREATED)
def api_create_brand(payload: BrandCreateRequest, db: Session = Depends(get_db)):
    try:
        return create_brand(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "creating brand") from exc


@brands_router.patch("/{brand_id}", response_model=BrandMutationResponse)
def api_update_brand(
    payload: BrandUpdateRequest,
    brand_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return update_brand(db, brand_id, **_extract_patch_kwargs(payload))
    except Exception as exc:
        raise _handle_master_exception(exc, "updating brand") from exc


@brands_router.delete("/{brand_id}", response_model=BrandDeleteResponse)
def api_delete_brand(brand_id: int = Path(..., gt=0), db: Session = Depends(get_db)):
    try:
        return delete_brand(db, brand_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting brand") from exc


# --- Processes Endpoints ---
@processes_router.get("", response_model=ProcessListResponse)
def api_list_processes(
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    brand_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    try:
        return list_processes(
            db, search=search, status=status_filter, brand_id=brand_id, page=page, page_size=page_size
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing processes") from exc


@processes_router.get("/{process_id}", response_model=ProcessOut)
def api_get_process(process_id: int = Path(..., gt=0), db: Session = Depends(get_db)):
    try:
        return get_process_by_id(db, process_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "retrieving process") from exc


@processes_router.post("", response_model=ProcessMutationResponse, status_code=status.HTTP_201_CREATED)
def api_create_process(payload: ProcessCreateRequest, db: Session = Depends(get_db)):
    try:
        return create_process(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "creating process") from exc


@processes_router.patch("/{process_id}", response_model=ProcessMutationResponse)
def api_update_process(
    payload: ProcessUpdateRequest,
    process_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return update_process(db, process_id, **_extract_patch_kwargs(payload))
    except Exception as exc:
        raise _handle_master_exception(exc, "updating process") from exc


@processes_router.delete("/{process_id}", response_model=ProcessDeleteResponse)
def api_delete_process(process_id: int = Path(..., gt=0), db: Session = Depends(get_db)):
    try:
        return delete_process(db, process_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting process") from exc


# --- Pods Endpoints ---
@pods_router.get("", response_model=PodListResponse)
def api_list_pods(
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    try:
        return list_pods(db, search=search, status=status_filter, page=page, page_size=page_size)
    except Exception as exc:
        raise _handle_master_exception(exc, "listing pods") from exc


@pods_router.get("/{pod_id}", response_model=PodDetailOut)
def api_get_pod(pod_id: int = Path(..., gt=0), db: Session = Depends(get_db)):
    try:
        return get_pod_by_id(db, pod_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "retrieving pod") from exc


@pods_router.post("", response_model=PodMutationResponse, status_code=status.HTTP_201_CREATED)
def api_create_pod(payload: PodCreateRequest, db: Session = Depends(get_db)):
    try:
        return create_pod(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "creating pod") from exc


@pods_router.patch("/{pod_id}", response_model=PodMutationResponse)
def api_update_pod(
    payload: PodUpdateRequest,
    pod_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return update_pod(db, pod_id, **_extract_patch_kwargs(payload))
    except Exception as exc:
        raise _handle_master_exception(exc, "updating pod") from exc


@pods_router.delete("/{pod_id}", response_model=PodDeleteResponse)
def api_delete_pod(pod_id: int = Path(..., gt=0), db: Session = Depends(get_db)):
    try:
        return delete_pod(db, pod_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting pod") from exc


# --- Employee Assignments Endpoints ---
@assignments_router.get("", response_model=EmployeeAssignmentListResponse)
def api_list_employee_assignments(
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    employee_id: int | None = Query(default=None, gt=0),
    brand_id: int | None = Query(default=None, gt=0),
    process_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    try:
        return list_employee_assignments(
            db,
            search=search,
            status=status_filter,
            employee_id=employee_id,
            brand_id=brand_id,
            process_id=process_id,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _handle_master_exception(exc, "listing employee assignments") from exc


@assignments_router.get("/{assignment_id}", response_model=EmployeeAssignmentOut)
def api_get_employee_assignment(
    assignment_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return get_employee_assignment_by_id(db, assignment_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "retrieving employee assignment") from exc


@assignments_router.post(
    "", response_model=EmployeeAssignmentMutationResponse, status_code=status.HTTP_201_CREATED
)
def api_create_employee_assignment(
    payload: EmployeeAssignmentCreateRequest, db: Session = Depends(get_db)
):
    try:
        return create_employee_assignment(db, **payload.model_dump())
    except Exception as exc:
        raise _handle_master_exception(exc, "creating employee assignment") from exc


@assignments_router.patch("/{assignment_id}", response_model=EmployeeAssignmentMutationResponse)
def api_update_employee_assignment(
    payload: EmployeeAssignmentUpdateRequest,
    assignment_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return update_employee_assignment(db, assignment_id, **_extract_patch_kwargs(payload))
    except Exception as exc:
        raise _handle_master_exception(exc, "updating employee assignment") from exc


@assignments_router.delete("/{assignment_id}", response_model=EmployeeAssignmentDeleteResponse)
def api_delete_employee_assignment(
    assignment_id: int = Path(..., gt=0),
    db: Session = Depends(get_db),
):
    try:
        return delete_employee_assignment(db, assignment_id)
    except Exception as exc:
        raise _handle_master_exception(exc, "deleting employee assignment") from exc
