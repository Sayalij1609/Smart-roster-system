from datetime import date, datetime
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

VALID_MASTER_STATUS_MAP: dict[str, str] = {
    "active": "Active",
    "inactive": "Inactive",
}


class MasterDataNotFoundError(LookupError):
    """Raised when a requested master-data record does not exist."""


class MasterDataConflictError(Exception):
    """Raised when a create/update/delete violates uniqueness or reference rules."""


def _normalize_status_text(value: str | None) -> str:
    return (value or "").strip().lower()


def _validate_positive_id(value: int, field_name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")
    return value


def _validate_master_status(status_value: str | None, *, default: str = "Active") -> str:
    if status_value is None:
        return default
    if not isinstance(status_value, str) or not status_value.strip():
        raise ValueError("status must be 'Active' or 'Inactive'.")
    canonical = VALID_MASTER_STATUS_MAP.get(_normalize_status_text(status_value))
    if canonical is None:
        raise ValueError("status must be 'Active' or 'Inactive'.")
    return canonical


def _validate_optional_status_filter(status_value: str | None) -> str | None:
    if status_value is None:
        return None
    if not isinstance(status_value, str) or not status_value.strip():
        raise ValueError("status filter must be 'Active' or 'Inactive'.")
    canonical = VALID_MASTER_STATUS_MAP.get(_normalize_status_text(status_value))
    if canonical is None:
        raise ValueError("status filter must be 'Active' or 'Inactive'.")
    return canonical


def _normalize_required_text(value: str, field_name: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    trimmed = value.strip()
    if not trimmed:
        raise ValueError(f"{field_name} is required and cannot be blank.")
    if len(trimmed) > max_length:
        raise ValueError(f"{field_name} must not exceed {max_length} characters.")
    return trimmed


def _normalize_optional_text(
    value: str | None, field_name: str, max_length: int | None = None
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string when provided.")
    trimmed = value.strip()
    if not trimmed:
        return None
    if max_length is not None and len(trimmed) > max_length:
        raise ValueError(f"{field_name} must not exceed {max_length} characters.")
    return trimmed


def _parse_optional_date(value: date | datetime | str | None, field_name: str) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        trimmed = value.strip()
        if not trimmed:
            return None
        try:
            return date.fromisoformat(trimmed)
        except ValueError as exc:
            raise ValueError(
                f"Invalid {field_name} '{value}'. Expected YYYY-MM-DD format."
            ) from exc
    raise ValueError(f"{field_name} must be a date or YYYY-MM-DD string.")


def _validate_pagination(page: int, page_size: int) -> tuple[int, int]:
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise ValueError("page must be an integer >= 1.")
    if (
        not isinstance(page_size, int)
        or isinstance(page_size, bool)
        or page_size < 1
        or page_size > 200
    ):
        raise ValueError("page_size must be an integer between 1 and 200.")
    return page, page_size


def _translate_integrity_error(exc: IntegrityError, default_conflict_msg: str) -> Exception:
    orig = getattr(exc, "orig", None)
    pgcode = getattr(orig, "pgcode", None)
    diag = getattr(orig, "diag", None)
    constraint = getattr(diag, "constraint_name", None) or ""

    if pgcode == "23505":
        constraint_messages = {
            "employees_employee_code_key": "An employee with this employee_code already exists.",
            "employees_email_key": "An employee with this email address already exists.",
            "brands_brand_code_key": "A brand with this brand_code already exists.",
            "brands_brand_name_key": "A brand with this brand_name already exists.",
            "unique_brand_process_code": "A process with this process_code already exists for this brand.",
            "unique_brand_process_name": "A process with this process_name already exists for this brand.",
            "pods_pod_name_key": "A pod with this pod_name already exists.",
        }
        return MasterDataConflictError(constraint_messages.get(constraint, default_conflict_msg))

    if pgcode == "23503":
        return MasterDataConflictError(
            "Operation blocked because related database records reference this item."
        )

    if pgcode == "23514":
        return ValueError("Operation violates a database check constraint.")

    return exc


def _execute_paginated_list(
    db: Session,
    *,
    count_sql: str,
    rows_sql: str,
    params: dict[str, Any],
    page: int,
    page_size: int,
) -> tuple[int, list[dict[str, Any]], int]:
    total_count = int(db.execute(text(count_sql), params).scalar_one())
    offset = (page - 1) * page_size
    rows = (
        db.execute(
            text(rows_sql),
            {**params, "limit": page_size, "offset": offset},
        )
        .mappings()
        .all()
    )
    total_pages = (total_count + page_size - 1) // page_size if total_count > 0 else 0
    return total_count, [dict(r) for r in rows], total_pages


def _format_created_at(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


# =============================================================================
# Pods CRUD
# =============================================================================


def _serialize_pod(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "pod_id": int(row["pod_id"]),
        "pod_name": row["pod_name"],
        "description": row.get("description"),
        "status": row["status"],
        "created_at": _format_created_at(row.get("created_at")),
        "member_count": int(row.get("member_count") or 0),
    }


def list_pods(
    db: Session,
    search: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_pagination(page, page_size)
    canonical_status = _validate_optional_status_filter(status)
    trimmed_search = _normalize_optional_text(search, "search", 100)

    conditions: list[str] = []
    params: dict[str, Any] = {}
    if trimmed_search:
        conditions.append("(LOWER(p.pod_name) LIKE :search_q OR LOWER(COALESCE(p.description, '')) LIKE :search_q)")
        params["search_q"] = f"%{trimmed_search.lower()}%"
    if canonical_status:
        conditions.append("LOWER(TRIM(COALESCE(p.status, ''))) = :status_norm")
        params["status_norm"] = _normalize_status_text(canonical_status)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    caller_had_tx = db.in_transaction()
    try:
        total_count, raw_rows, total_pages = _execute_paginated_list(
            db,
            count_sql=f"SELECT COUNT(*) FROM pods p {where_sql}",
            rows_sql=f"""
                SELECT p.pod_id, p.pod_name, p.description, p.status, p.created_at,
                       COALESCE(ec.member_count, 0) AS member_count
                FROM pods p
                LEFT JOIN (
                    SELECT pod_id, COUNT(*) AS member_count
                    FROM employees
                    WHERE pod_id IS NOT NULL
                    GROUP BY pod_id
                ) ec ON ec.pod_id = p.pod_id
                {where_sql}
                ORDER BY p.pod_name ASC, p.pod_id ASC
                LIMIT :limit OFFSET :offset
            """,
            params=params,
            page=page,
            page_size=page_size,
        )
        items = [_serialize_pod(r) for r in raw_rows]
        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": total_count > 0 and page > 1,
            "items": items,
            "message": f"Retrieved {len(items)} pod(s).",
        }
    except ValueError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error listing pods")
        raise RuntimeError("Failed to list pods from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def get_pod_by_id(db: Session, pod_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(pod_id, "pod_id")
    caller_had_tx = db.in_transaction()
    try:
        row = (
            db.execute(
                text(
                    """
                    SELECT p.pod_id, p.pod_name, p.description, p.status, p.created_at,
                           COALESCE(ec.member_count, 0) AS member_count
                    FROM pods p
                    LEFT JOIN (
                        SELECT pod_id, COUNT(*) AS member_count
                        FROM employees
                        WHERE pod_id IS NOT NULL
                        GROUP BY pod_id
                    ) ec ON ec.pod_id = p.pod_id
                    WHERE p.pod_id = :pod_id
                    """
                ),
                {"pod_id": pod_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MasterDataNotFoundError(f"Pod with ID {pod_id} was not found.")

        member_rows = (
            db.execute(
                text(
                    """
                    SELECT employee_id, employee_code, full_name, status
                    FROM employees
                    WHERE pod_id = :pod_id
                    ORDER BY full_name ASC, employee_id ASC
                    """
                ),
                {"pod_id": pod_id},
            )
            .mappings()
            .all()
        )
        payload = _serialize_pod(dict(row))
        payload["members"] = [
            {
                "employee_id": int(m["employee_id"]),
                "employee_code": m["employee_code"],
                "full_name": m["full_name"],
                "status": m["status"],
            }
            for m in member_rows
        ]
        return payload
    except (MasterDataNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching pod_id=%s", pod_id)
        raise RuntimeError("Failed to retrieve pod from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def create_pod(
    db: Session,
    *,
    pod_name: str,
    description: str | None = None,
    status: str | None = "Active",
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    clean_name = _normalize_required_text(pod_name, "pod_name", 100)
    clean_desc = _normalize_optional_text(description, "description")
    clean_status = _validate_master_status(status, default="Active")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = db.execute(
                text("SELECT pod_id FROM pods WHERE LOWER(TRIM(pod_name)) = LOWER(:n) LIMIT 1"),
                {"n": clean_name},
            ).first()
            if existing is not None:
                raise MasterDataConflictError(f"Pod name '{clean_name}' already exists.")

            row = (
                db.execute(
                    text(
                        """
                        INSERT INTO pods (pod_name, description, status)
                        VALUES (:pod_name, :description, :status)
                        RETURNING pod_id, pod_name, description, status, created_at
                        """
                    ),
                    {
                        "pod_name": clean_name,
                        "description": clean_desc,
                        "status": clean_status,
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
            raise _translate_integrity_error(exc, f"Pod name '{clean_name}' already exists.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_pod({**dict(row), "member_count": 0})
        result["message"] = "Pod created successfully."
        return result
    except (MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error creating pod")
        raise RuntimeError("Failed to create pod in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def update_pod(db: Session, pod_id: int, **updates: Any) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(pod_id, "pod_id")
    allowed = {"pod_name", "description", "status"}
    unknown = sorted(set(updates.keys()) - allowed)
    if unknown:
        raise ValueError(f"Unsupported pod update field(s): {', '.join(unknown)}.")
    if not updates:
        raise ValueError("At least one pod field must be provided to update.")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = (
                db.execute(
                    text(
                        "SELECT pod_id, pod_name, description, status, created_at "
                        "FROM pods WHERE pod_id = :pod_id FOR UPDATE"
                    ),
                    {"pod_id": pod_id},
                )
                .mappings()
                .first()
            )
            if existing is None:
                raise MasterDataNotFoundError(f"Pod with ID {pod_id} was not found.")

            final_name = (
                _normalize_required_text(updates["pod_name"], "pod_name", 100)
                if "pod_name" in updates
                else existing["pod_name"]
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
                    "SELECT pod_id FROM pods WHERE LOWER(TRIM(pod_name)) = LOWER(:n) "
                    "AND pod_id <> :pod_id LIMIT 1"
                ),
                {"n": final_name, "pod_id": pod_id},
            ).first()
            if dup is not None:
                raise MasterDataConflictError(f"Pod name '{final_name}' already exists.")

            row = (
                db.execute(
                    text(
                        """
                        UPDATE pods
                        SET pod_name = :pod_name,
                            description = :description,
                            status = :status
                        WHERE pod_id = :pod_id
                        RETURNING pod_id, pod_name, description, status, created_at
                        """
                    ),
                    {
                        "pod_id": pod_id,
                        "pod_name": final_name,
                        "description": final_desc,
                        "status": final_status,
                    },
                )
                .mappings()
                .one()
            )
            member_count = int(
                db.execute(
                    text("SELECT COUNT(*) FROM employees WHERE pod_id = :pod_id"),
                    {"pod_id": pod_id},
                ).scalar_one()
            )
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Pod update conflicts with existing record.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_pod({**dict(row), "member_count": member_count})
        result["message"] = "Pod updated successfully."
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error updating pod_id=%s", pod_id)
        raise RuntimeError("Failed to update pod in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def delete_pod(db: Session, pod_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(pod_id, "pod_id")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = db.execute(
                text("SELECT pod_id, pod_name FROM pods WHERE pod_id = :pod_id FOR UPDATE"),
                {"pod_id": pod_id},
            ).mappings().first()
            if existing is None:
                raise MasterDataNotFoundError(f"Pod with ID {pod_id} was not found.")

            emp_refs = int(
                db.execute(
                    text("SELECT COUNT(*) FROM employees WHERE pod_id = :pod_id"),
                    {"pod_id": pod_id},
                ).scalar_one()
            )
            if emp_refs > 0:
                raise MasterDataConflictError(
                    f"Cannot delete pod '{existing['pod_name']}' because {emp_refs} "
                    "employee(s) still reference it. Reassign employees or set status to 'Inactive'."
                )

            db.execute(text("DELETE FROM pods WHERE pod_id = :pod_id"), {"pod_id": pod_id})
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Cannot delete referenced pod.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        return {"pod_id": pod_id, "message": "Pod deleted successfully."}
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error deleting pod_id=%s", pod_id)
        raise RuntimeError("Failed to delete pod from the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


# =============================================================================
# Brands CRUD
# =============================================================================


def _serialize_brand(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "brand_id": int(row["brand_id"]),
        "brand_code": row["brand_code"],
        "brand_name": row["brand_name"],
        "description": row.get("description"),
        "status": row["status"],
        "created_at": _format_created_at(row.get("created_at")),
        "process_count": int(row.get("process_count") or 0),
    }


def list_brands(
    db: Session,
    search: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_pagination(page, page_size)
    canonical_status = _validate_optional_status_filter(status)
    trimmed_search = _normalize_optional_text(search, "search", 100)

    conditions: list[str] = []
    params: dict[str, Any] = {}
    if trimmed_search:
        conditions.append(
            "(LOWER(b.brand_code) LIKE :search_q OR LOWER(b.brand_name) LIKE :search_q)"
        )
        params["search_q"] = f"%{trimmed_search.lower()}%"
    if canonical_status:
        conditions.append("LOWER(TRIM(COALESCE(b.status, ''))) = :status_norm")
        params["status_norm"] = _normalize_status_text(canonical_status)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    caller_had_tx = db.in_transaction()
    try:
        total_count, raw_rows, total_pages = _execute_paginated_list(
            db,
            count_sql=f"SELECT COUNT(*) FROM brands b {where_sql}",
            rows_sql=f"""
                SELECT b.brand_id, b.brand_code, b.brand_name, b.description, b.status, b.created_at,
                       COALESCE(pc.process_count, 0) AS process_count
                FROM brands b
                LEFT JOIN (
                    SELECT brand_id, COUNT(*) AS process_count
                    FROM processes
                    GROUP BY brand_id
                ) pc ON pc.brand_id = b.brand_id
                {where_sql}
                ORDER BY b.brand_name ASC, b.brand_id ASC
                LIMIT :limit OFFSET :offset
            """,
            params=params,
            page=page,
            page_size=page_size,
        )
        items = [_serialize_brand(r) for r in raw_rows]
        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": total_count > 0 and page > 1,
            "items": items,
            "message": f"Retrieved {len(items)} brand(s).",
        }
    except ValueError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error listing brands")
        raise RuntimeError("Failed to list brands from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def get_brand_by_id(db: Session, brand_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(brand_id, "brand_id")
    caller_had_tx = db.in_transaction()
    try:
        row = (
            db.execute(
                text(
                    """
                    SELECT b.brand_id, b.brand_code, b.brand_name, b.description, b.status, b.created_at,
                           COALESCE(pc.process_count, 0) AS process_count
                    FROM brands b
                    LEFT JOIN (
                        SELECT brand_id, COUNT(*) AS process_count
                        FROM processes
                        GROUP BY brand_id
                    ) pc ON pc.brand_id = b.brand_id
                    WHERE b.brand_id = :brand_id
                    """
                ),
                {"brand_id": brand_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MasterDataNotFoundError(f"Brand with ID {brand_id} was not found.")
        return _serialize_brand(dict(row))
    except (MasterDataNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching brand_id=%s", brand_id)
        raise RuntimeError("Failed to retrieve brand from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def create_brand(
    db: Session,
    *,
    brand_code: str,
    brand_name: str,
    description: str | None = None,
    status: str | None = "Active",
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    clean_code = _normalize_required_text(brand_code, "brand_code", 20)
    clean_name = _normalize_required_text(brand_name, "brand_name", 100)
    clean_desc = _normalize_optional_text(description, "description")
    clean_status = _validate_master_status(status, default="Active")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            dup = db.execute(
                text(
                    "SELECT brand_id, brand_code, brand_name FROM brands "
                    "WHERE LOWER(TRIM(brand_code)) = LOWER(:c) "
                    "   OR LOWER(TRIM(brand_name)) = LOWER(:n) LIMIT 1"
                ),
                {"c": clean_code, "n": clean_name},
            ).mappings().first()
            if dup is not None:
                if dup["brand_code"].strip().lower() == clean_code.lower():
                    raise MasterDataConflictError(f"Brand code '{clean_code}' already exists.")
                raise MasterDataConflictError(f"Brand name '{clean_name}' already exists.")

            row = (
                db.execute(
                    text(
                        """
                        INSERT INTO brands (brand_code, brand_name, description, status)
                        VALUES (:brand_code, :brand_name, :description, :status)
                        RETURNING brand_id, brand_code, brand_name, description, status, created_at
                        """
                    ),
                    {
                        "brand_code": clean_code,
                        "brand_name": clean_name,
                        "description": clean_desc,
                        "status": clean_status,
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
            raise _translate_integrity_error(exc, "Brand code or name already exists.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_brand({**dict(row), "process_count": 0})
        result["message"] = "Brand created successfully."
        return result
    except (MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error creating brand")
        raise RuntimeError("Failed to create brand in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def update_brand(db: Session, brand_id: int, **updates: Any) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(brand_id, "brand_id")
    allowed = {"brand_code", "brand_name", "description", "status"}
    unknown = sorted(set(updates.keys()) - allowed)
    if unknown:
        raise ValueError(f"Unsupported brand update field(s): {', '.join(unknown)}.")
    if not updates:
        raise ValueError("At least one brand field must be provided to update.")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = (
                db.execute(
                    text(
                        "SELECT brand_id, brand_code, brand_name, description, status, created_at "
                        "FROM brands WHERE brand_id = :brand_id FOR UPDATE"
                    ),
                    {"brand_id": brand_id},
                )
                .mappings()
                .first()
            )
            if existing is None:
                raise MasterDataNotFoundError(f"Brand with ID {brand_id} was not found.")

            final_code = (
                _normalize_required_text(updates["brand_code"], "brand_code", 20)
                if "brand_code" in updates
                else existing["brand_code"]
            )
            final_name = (
                _normalize_required_text(updates["brand_name"], "brand_name", 100)
                if "brand_name" in updates
                else existing["brand_name"]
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
                    "SELECT brand_id, brand_code, brand_name FROM brands "
                    "WHERE (LOWER(TRIM(brand_code)) = LOWER(:c) "
                    "   OR LOWER(TRIM(brand_name)) = LOWER(:n)) "
                    "  AND brand_id <> :brand_id LIMIT 1"
                ),
                {"c": final_code, "n": final_name, "brand_id": brand_id},
            ).mappings().first()
            if dup is not None:
                if dup["brand_code"].strip().lower() == final_code.lower():
                    raise MasterDataConflictError(f"Brand code '{final_code}' already exists.")
                raise MasterDataConflictError(f"Brand name '{final_name}' already exists.")

            row = (
                db.execute(
                    text(
                        """
                        UPDATE brands
                        SET brand_code = :brand_code,
                            brand_name = :brand_name,
                            description = :description,
                            status = :status
                        WHERE brand_id = :brand_id
                        RETURNING brand_id, brand_code, brand_name, description, status, created_at
                        """
                    ),
                    {
                        "brand_id": brand_id,
                        "brand_code": final_code,
                        "brand_name": final_name,
                        "description": final_desc,
                        "status": final_status,
                    },
                )
                .mappings()
                .one()
            )
            process_count = int(
                db.execute(
                    text("SELECT COUNT(*) FROM processes WHERE brand_id = :brand_id"),
                    {"brand_id": brand_id},
                ).scalar_one()
            )
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Brand update conflicts with existing record.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_brand({**dict(row), "process_count": process_count})
        result["message"] = "Brand updated successfully."
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error updating brand_id=%s", brand_id)
        raise RuntimeError("Failed to update brand in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def delete_brand(db: Session, brand_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(brand_id, "brand_id")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = db.execute(
                text("SELECT brand_id, brand_name FROM brands WHERE brand_id = :brand_id FOR UPDATE"),
                {"brand_id": brand_id},
            ).mappings().first()
            if existing is None:
                raise MasterDataNotFoundError(f"Brand with ID {brand_id} was not found.")

            proc_refs = int(db.execute(text("SELECT COUNT(*) FROM processes WHERE brand_id = :bid"), {"bid": brand_id}).scalar_one())
            assign_refs = int(db.execute(text("SELECT COUNT(*) FROM employee_assignments WHERE brand_id = :bid"), {"bid": brand_id}).scalar_one())
            cal_refs = int(db.execute(text("SELECT COUNT(*) FROM holiday_calendar_brands WHERE brand_id = :bid"), {"bid": brand_id}).scalar_one())
            conflict_refs = int(db.execute(text("SELECT COUNT(*) FROM roster_conflicts WHERE brand_id = :bid"), {"bid": brand_id}).scalar_one())

            total_refs = proc_refs + assign_refs + cal_refs + conflict_refs
            if total_refs > 0:
                raise MasterDataConflictError(
                    f"Cannot delete brand '{existing['brand_name']}' because dependent records exist "
                    f"(processes={proc_refs}, assignments={assign_refs}, holiday_calendars={cal_refs}, "
                    f"conflicts={conflict_refs}). Set status to 'Inactive' instead."
                )

            db.execute(text("DELETE FROM brands WHERE brand_id = :brand_id"), {"brand_id": brand_id})
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Cannot delete referenced brand.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        return {"brand_id": brand_id, "message": "Brand deleted successfully."}
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error deleting brand_id=%s", brand_id)
        raise RuntimeError("Failed to delete brand from the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


# =============================================================================
# Processes CRUD
# =============================================================================


def _serialize_process(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "process_id": int(row["process_id"]),
        "brand_id": int(row["brand_id"]),
        "brand_code": row.get("brand_code"),
        "brand_name": row.get("brand_name"),
        "brand_status": row.get("brand_status"),
        "process_code": row["process_code"],
        "process_name": row["process_name"],
        "description": row.get("description"),
        "status": row["status"],
        "created_at": _format_created_at(row.get("created_at")),
        "assignment_count": int(row.get("assignment_count") or 0),
    }


def list_processes(
    db: Session,
    search: str | None = None,
    status: str | None = None,
    brand_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_pagination(page, page_size)
    canonical_status = _validate_optional_status_filter(status)
    trimmed_search = _normalize_optional_text(search, "search", 100)
    if brand_id is not None:
        _validate_positive_id(brand_id, "brand_id")

    conditions: list[str] = []
    params: dict[str, Any] = {}
    if trimmed_search:
        conditions.append(
            "(LOWER(p.process_code) LIKE :search_q OR LOWER(p.process_name) LIKE :search_q)"
        )
        params["search_q"] = f"%{trimmed_search.lower()}%"
    if canonical_status:
        conditions.append("LOWER(TRIM(COALESCE(p.status, ''))) = :status_norm")
        params["status_norm"] = _normalize_status_text(canonical_status)
    if brand_id is not None:
        conditions.append("p.brand_id = :brand_id")
        params["brand_id"] = brand_id

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    caller_had_tx = db.in_transaction()
    try:
        total_count, raw_rows, total_pages = _execute_paginated_list(
            db,
            count_sql=f"SELECT COUNT(*) FROM processes p {where_sql}",
            rows_sql=f"""
                SELECT p.process_id, p.brand_id, b.brand_code, b.brand_name, b.status AS brand_status,
                       p.process_code, p.process_name, p.description, p.status, p.created_at,
                       COALESCE(ac.assignment_count, 0) AS assignment_count
                FROM processes p
                INNER JOIN brands b ON b.brand_id = p.brand_id
                LEFT JOIN (
                    SELECT process_id, COUNT(*) AS assignment_count
                    FROM employee_assignments
                    GROUP BY process_id
                ) ac ON ac.process_id = p.process_id
                {where_sql}
                ORDER BY b.brand_name ASC, p.process_name ASC, p.process_id ASC
                LIMIT :limit OFFSET :offset
            """,
            params=params,
            page=page,
            page_size=page_size,
        )
        items = [_serialize_process(r) for r in raw_rows]
        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": total_count > 0 and page > 1,
            "items": items,
            "message": f"Retrieved {len(items)} process(es).",
        }
    except ValueError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error listing processes")
        raise RuntimeError("Failed to list processes from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def get_process_by_id(db: Session, process_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(process_id, "process_id")
    caller_had_tx = db.in_transaction()
    try:
        row = (
            db.execute(
                text(
                    """
                    SELECT p.process_id, p.brand_id, b.brand_code, b.brand_name, b.status AS brand_status,
                           p.process_code, p.process_name, p.description, p.status, p.created_at,
                           COALESCE(ac.assignment_count, 0) AS assignment_count
                    FROM processes p
                    INNER JOIN brands b ON b.brand_id = p.brand_id
                    LEFT JOIN (
                        SELECT process_id, COUNT(*) AS assignment_count
                        FROM employee_assignments
                        GROUP BY process_id
                    ) ac ON ac.process_id = p.process_id
                    WHERE p.process_id = :process_id
                    """
                ),
                {"process_id": process_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MasterDataNotFoundError(f"Process with ID {process_id} was not found.")
        return _serialize_process(dict(row))
    except (MasterDataNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching process_id=%s", process_id)
        raise RuntimeError("Failed to retrieve process from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def create_process(
    db: Session,
    *,
    brand_id: int,
    process_code: str,
    process_name: str,
    description: str | None = None,
    status: str | None = "Active",
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(brand_id, "brand_id")
    clean_code = _normalize_required_text(process_code, "process_code", 20)
    clean_name = _normalize_required_text(process_name, "process_name", 100)
    clean_desc = _normalize_optional_text(description, "description")
    clean_status = _validate_master_status(status, default="Active")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            brand = (
                db.execute(
                    text("SELECT brand_id, brand_code, brand_name, status FROM brands WHERE brand_id = :bid"),
                    {"bid": brand_id},
                )
                .mappings()
                .first()
            )
            if brand is None:
                raise MasterDataNotFoundError(f"Brand with ID {brand_id} was not found.")
            if _normalize_status_text(brand["status"]) != "active" and clean_status == "Active":
                raise ValueError(
                    f"Cannot create an Active process under Inactive brand '{brand['brand_name']}'."
                )

            dup = db.execute(
                text(
                    "SELECT process_id, process_code, process_name FROM processes "
                    "WHERE brand_id = :bid "
                    "  AND (LOWER(TRIM(process_code)) = LOWER(:c) OR LOWER(TRIM(process_name)) = LOWER(:n)) "
                    "LIMIT 1"
                ),
                {"bid": brand_id, "c": clean_code, "n": clean_name},
            ).mappings().first()
            if dup is not None:
                if dup["process_code"].strip().lower() == clean_code.lower():
                    raise MasterDataConflictError(
                        f"Process code '{clean_code}' already exists for brand '{brand['brand_name']}'."
                    )
                raise MasterDataConflictError(
                    f"Process name '{clean_name}' already exists for brand '{brand['brand_name']}'."
                )

            row = (
                db.execute(
                    text(
                        """
                        INSERT INTO processes (brand_id, process_code, process_name, description, status)
                        VALUES (:brand_id, :process_code, :process_name, :description, :status)
                        RETURNING process_id, brand_id, process_code, process_name, description, status, created_at
                        """
                    ),
                    {
                        "brand_id": brand_id,
                        "process_code": clean_code,
                        "process_name": clean_name,
                        "description": clean_desc,
                        "status": clean_status,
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
            raise _translate_integrity_error(exc, "Process code or name already exists for this brand.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_process(
            {
                **dict(row),
                "brand_code": brand["brand_code"],
                "brand_name": brand["brand_name"],
                "brand_status": brand["status"],
                "assignment_count": 0,
            }
        )
        result["message"] = "Process created successfully."
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error creating process")
        raise RuntimeError("Failed to create process in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def update_process(db: Session, process_id: int, **updates: Any) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(process_id, "process_id")
    allowed = {"brand_id", "process_code", "process_name", "description", "status"}
    unknown = sorted(set(updates.keys()) - allowed)
    if unknown:
        raise ValueError(f"Unsupported process update field(s): {', '.join(unknown)}.")
    if not updates:
        raise ValueError("At least one process field must be provided to update.")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = (
                db.execute(
                    text(
                        "SELECT process_id, brand_id, process_code, process_name, description, status, created_at "
                        "FROM processes WHERE process_id = :process_id FOR UPDATE"
                    ),
                    {"process_id": process_id},
                )
                .mappings()
                .first()
            )
            if existing is None:
                raise MasterDataNotFoundError(f"Process with ID {process_id} was not found.")

            final_brand_id = (
                _validate_positive_id(updates["brand_id"], "brand_id")
                if "brand_id" in updates
                else int(existing["brand_id"])
            )
            final_code = (
                _normalize_required_text(updates["process_code"], "process_code", 20)
                if "process_code" in updates
                else existing["process_code"]
            )
            final_name = (
                _normalize_required_text(updates["process_name"], "process_name", 100)
                if "process_name" in updates
                else existing["process_name"]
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

            brand = (
                db.execute(
                    text("SELECT brand_id, brand_code, brand_name, status FROM brands WHERE brand_id = :bid"),
                    {"bid": final_brand_id},
                )
                .mappings()
                .first()
            )
            if brand is None:
                raise MasterDataNotFoundError(f"Brand with ID {final_brand_id} was not found.")

            if final_brand_id != int(existing["brand_id"]):
                assign_refs = int(
                    db.execute(
                        text("SELECT COUNT(*) FROM employee_assignments WHERE process_id = :pid"),
                        {"pid": process_id},
                    ).scalar_one()
                )
                if assign_refs > 0:
                    raise MasterDataConflictError(
                        f"Cannot move process {process_id} to brand {final_brand_id} because "
                        f"{assign_refs} employee assignment(s) reference its current (process_id, brand_id) pair."
                    )

            if (
                ("brand_id" in updates or "status" in updates)
                and _normalize_status_text(brand["status"]) != "active"
                and final_status == "Active"
            ):
                raise ValueError(
                    f"Cannot set process Active under Inactive brand '{brand['brand_name']}'."
                )

            dup = db.execute(
                text(
                    "SELECT process_id, process_code, process_name FROM processes "
                    "WHERE brand_id = :bid "
                    "  AND (LOWER(TRIM(process_code)) = LOWER(:c) OR LOWER(TRIM(process_name)) = LOWER(:n)) "
                    "  AND process_id <> :process_id LIMIT 1"
                ),
                {
                    "bid": final_brand_id,
                    "c": final_code,
                    "n": final_name,
                    "process_id": process_id,
                },
            ).mappings().first()
            if dup is not None:
                if dup["process_code"].strip().lower() == final_code.lower():
                    raise MasterDataConflictError(
                        f"Process code '{final_code}' already exists for brand '{brand['brand_name']}'."
                    )
                raise MasterDataConflictError(
                    f"Process name '{final_name}' already exists for brand '{brand['brand_name']}'."
                )

            row = (
                db.execute(
                    text(
                        """
                        UPDATE processes
                        SET brand_id = :brand_id,
                            process_code = :process_code,
                            process_name = :process_name,
                            description = :description,
                            status = :status
                        WHERE process_id = :process_id
                        RETURNING process_id, brand_id, process_code, process_name, description, status, created_at
                        """
                    ),
                    {
                        "process_id": process_id,
                        "brand_id": final_brand_id,
                        "process_code": final_code,
                        "process_name": final_name,
                        "description": final_desc,
                        "status": final_status,
                    },
                )
                .mappings()
                .one()
            )
            assignment_count = int(
                db.execute(
                    text("SELECT COUNT(*) FROM employee_assignments WHERE process_id = :pid"),
                    {"pid": process_id},
                ).scalar_one()
            )
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Process update conflicts with existing record.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_process(
            {
                **dict(row),
                "brand_code": brand["brand_code"],
                "brand_name": brand["brand_name"],
                "brand_status": brand["status"],
                "assignment_count": assignment_count,
            }
        )
        result["message"] = "Process updated successfully."
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error updating process_id=%s", process_id)
        raise RuntimeError("Failed to update process in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def delete_process(db: Session, process_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(process_id, "process_id")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = db.execute(
                text("SELECT process_id, process_name FROM processes WHERE process_id = :pid FOR UPDATE"),
                {"pid": process_id},
            ).mappings().first()
            if existing is None:
                raise MasterDataNotFoundError(f"Process with ID {process_id} was not found.")

            assign_refs = int(db.execute(text("SELECT COUNT(*) FROM employee_assignments WHERE process_id = :pid"), {"pid": process_id}).scalar_one())
            rule_refs = int(db.execute(text("SELECT COUNT(*) FROM process_rules WHERE process_id = :pid"), {"pid": process_id}).scalar_one())
            conflict_refs = int(db.execute(text("SELECT COUNT(*) FROM roster_conflicts WHERE process_id = :pid"), {"pid": process_id}).scalar_one())
            if assign_refs + rule_refs + conflict_refs > 0:
                raise MasterDataConflictError(
                    f"Cannot delete process '{existing['process_name']}' because dependent records exist "
                    f"(assignments={assign_refs}, rules={rule_refs}, conflicts={conflict_refs}). "
                    "Set status to 'Inactive' instead."
                )

            db.execute(text("DELETE FROM processes WHERE process_id = :pid"), {"pid": process_id})
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Cannot delete referenced process.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        return {"process_id": process_id, "message": "Process deleted successfully."}
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error deleting process_id=%s", process_id)
        raise RuntimeError("Failed to delete process from the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


# =============================================================================
# Employees CRUD
# =============================================================================


def _serialize_employee(row: dict[str, Any]) -> dict[str, Any]:
    joining = row.get("joining_date")
    return {
        "employee_id": int(row["employee_id"]),
        "employee_code": row["employee_code"],
        "full_name": row["full_name"],
        "email": row.get("email"),
        "phone": row.get("phone"),
        "joining_date": joining.isoformat() if joining is not None else None,
        "pod_id": int(row["pod_id"]) if row.get("pod_id") is not None else None,
        "pod_name": row.get("pod_name"),
        "pod_status": row.get("pod_status"),
        "status": row["status"],
        "created_at": _format_created_at(row.get("created_at")),
        "assignment_count": int(row.get("assignment_count") or 0),
    }


def list_employees(
    db: Session,
    search: str | None = None,
    status: str | None = None,
    pod_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_pagination(page, page_size)
    canonical_status = _validate_optional_status_filter(status)
    trimmed_search = _normalize_optional_text(search, "search", 100)
    if pod_id is not None:
        _validate_positive_id(pod_id, "pod_id")

    conditions: list[str] = []
    params: dict[str, Any] = {}
    if trimmed_search:
        conditions.append(
            "(LOWER(e.employee_code) LIKE :search_q OR LOWER(e.full_name) LIKE :search_q "
            "OR LOWER(COALESCE(e.email, '')) LIKE :search_q)"
        )
        params["search_q"] = f"%{trimmed_search.lower()}%"
    if canonical_status:
        conditions.append("LOWER(TRIM(COALESCE(e.status, ''))) = :status_norm")
        params["status_norm"] = _normalize_status_text(canonical_status)
    if pod_id is not None:
        conditions.append("e.pod_id = :pod_id")
        params["pod_id"] = pod_id

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    caller_had_tx = db.in_transaction()
    try:
        total_count, raw_rows, total_pages = _execute_paginated_list(
            db,
            count_sql=f"SELECT COUNT(*) FROM employees e {where_sql}",
            rows_sql=f"""
                SELECT e.employee_id, e.employee_code, e.full_name, e.email, e.phone,
                       e.joining_date, e.pod_id, p.pod_name, p.status AS pod_status,
                       e.status, e.created_at,
                       COALESCE(ac.assignment_count, 0) AS assignment_count
                FROM employees e
                LEFT JOIN pods p ON p.pod_id = e.pod_id
                LEFT JOIN (
                    SELECT employee_id, COUNT(*) AS assignment_count
                    FROM employee_assignments
                    GROUP BY employee_id
                ) ac ON ac.employee_id = e.employee_id
                {where_sql}
                ORDER BY e.full_name ASC, e.employee_id ASC
                LIMIT :limit OFFSET :offset
            """,
            params=params,
            page=page,
            page_size=page_size,
        )
        items = [_serialize_employee(r) for r in raw_rows]
        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": total_count > 0 and page > 1,
            "items": items,
            "message": f"Retrieved {len(items)} employee(s).",
        }
    except ValueError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error listing employees")
        raise RuntimeError("Failed to list employees from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def get_employee_by_id(db: Session, employee_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(employee_id, "employee_id")
    caller_had_tx = db.in_transaction()
    try:
        row = (
            db.execute(
                text(
                    """
                    SELECT e.employee_id, e.employee_code, e.full_name, e.email, e.phone,
                           e.joining_date, e.pod_id, p.pod_name, p.status AS pod_status,
                           e.status, e.created_at,
                           COALESCE(ac.assignment_count, 0) AS assignment_count
                    FROM employees e
                    LEFT JOIN pods p ON p.pod_id = e.pod_id
                    LEFT JOIN (
                        SELECT employee_id, COUNT(*) AS assignment_count
                        FROM employee_assignments
                        GROUP BY employee_id
                    ) ac ON ac.employee_id = e.employee_id
                    WHERE e.employee_id = :employee_id
                    """
                ),
                {"employee_id": employee_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MasterDataNotFoundError(f"Employee with ID {employee_id} was not found.")
        return _serialize_employee(dict(row))
    except (MasterDataNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching employee_id=%s", employee_id)
        raise RuntimeError("Failed to retrieve employee from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def create_employee(
    db: Session,
    *,
    employee_code: str,
    full_name: str,
    email: str | None = None,
    phone: str | None = None,
    joining_date: date | datetime | str | None = None,
    pod_id: int | None = None,
    status: str | None = "Active",
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    clean_code = _normalize_required_text(employee_code, "employee_code", 20)
    clean_name = _normalize_required_text(full_name, "full_name", 100)
    clean_email = _normalize_optional_text(email, "email", 150)
    clean_phone = _normalize_optional_text(phone, "phone", 15)
    clean_joining = _parse_optional_date(joining_date, "joining_date")
    clean_status = _validate_master_status(status, default="Active")
    if pod_id is not None:
        _validate_positive_id(pod_id, "pod_id")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            pod_row = None
            if pod_id is not None:
                pod_row = (
                    db.execute(
                        text("SELECT pod_id, pod_name, status FROM pods WHERE pod_id = :pid"),
                        {"pid": pod_id},
                    )
                    .mappings()
                    .first()
                )
                if pod_row is None:
                    raise MasterDataNotFoundError(f"Pod with ID {pod_id} was not found.")
                if _normalize_status_text(pod_row["status"]) != "active" and clean_status == "Active":
                    raise ValueError(
                        f"Cannot assign employee to Inactive pod '{pod_row['pod_name']}'."
                    )

            dup_code = db.execute(
                text(
                    "SELECT employee_id FROM employees WHERE LOWER(TRIM(employee_code)) = LOWER(:c) LIMIT 1"
                ),
                {"c": clean_code},
            ).first()
            if dup_code is not None:
                raise MasterDataConflictError(f"Employee code '{clean_code}' already exists.")

            if clean_email is not None:
                dup_email = db.execute(
                    text(
                        "SELECT employee_id FROM employees WHERE LOWER(TRIM(email)) = LOWER(:e) LIMIT 1"
                    ),
                    {"e": clean_email},
                ).first()
                if dup_email is not None:
                    raise MasterDataConflictError(f"Email '{clean_email}' is already registered.")

            row = (
                db.execute(
                    text(
                        """
                        INSERT INTO employees (
                            employee_code, full_name, email, phone, joining_date, pod_id, status
                        )
                        VALUES (
                            :employee_code, :full_name, :email, :phone, :joining_date, :pod_id, :status
                        )
                        RETURNING employee_id, employee_code, full_name, email, phone,
                                  joining_date, pod_id, status, created_at
                        """
                    ),
                    {
                        "employee_code": clean_code,
                        "full_name": clean_name,
                        "email": clean_email,
                        "phone": clean_phone,
                        "joining_date": clean_joining,
                        "pod_id": pod_id,
                        "status": clean_status,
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
            raise _translate_integrity_error(exc, "Employee code or email already exists.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_employee(
            {
                **dict(row),
                "pod_name": pod_row["pod_name"] if pod_row else None,
                "pod_status": pod_row["status"] if pod_row else None,
                "assignment_count": 0,
            }
        )
        result["message"] = "Employee created successfully."
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error creating employee")
        raise RuntimeError("Failed to create employee in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def update_employee(db: Session, employee_id: int, **updates: Any) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(employee_id, "employee_id")
    allowed = {"employee_code", "full_name", "email", "phone", "joining_date", "pod_id", "status"}
    unknown = sorted(set(updates.keys()) - allowed)
    if unknown:
        raise ValueError(f"Unsupported employee update field(s): {', '.join(unknown)}.")
    if not updates:
        raise ValueError("At least one employee field must be provided to update.")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = (
                db.execute(
                    text(
                        "SELECT employee_id, employee_code, full_name, email, phone, joining_date, "
                        "pod_id, status, created_at FROM employees WHERE employee_id = :eid FOR UPDATE"
                    ),
                    {"eid": employee_id},
                )
                .mappings()
                .first()
            )
            if existing is None:
                raise MasterDataNotFoundError(f"Employee with ID {employee_id} was not found.")

            final_code = (
                _normalize_required_text(updates["employee_code"], "employee_code", 20)
                if "employee_code" in updates
                else existing["employee_code"]
            )
            final_name = (
                _normalize_required_text(updates["full_name"], "full_name", 100)
                if "full_name" in updates
                else existing["full_name"]
            )
            final_email = (
                _normalize_optional_text(updates["email"], "email", 150)
                if "email" in updates
                else existing["email"]
            )
            final_phone = (
                _normalize_optional_text(updates["phone"], "phone", 15)
                if "phone" in updates
                else existing["phone"]
            )
            final_joining = (
                _parse_optional_date(updates["joining_date"], "joining_date")
                if "joining_date" in updates
                else existing["joining_date"]
            )
            if "pod_id" in updates:
                final_pod_id = (
                    _validate_positive_id(updates["pod_id"], "pod_id")
                    if updates["pod_id"] is not None
                    else None
                )
            else:
                final_pod_id = existing["pod_id"]
            final_status = (
                _validate_master_status(updates["status"])
                if "status" in updates
                else existing["status"]
            )

            pod_row = None
            if final_pod_id is not None:
                pod_row = (
                    db.execute(
                        text("SELECT pod_id, pod_name, status FROM pods WHERE pod_id = :pid"),
                        {"pid": final_pod_id},
                    )
                    .mappings()
                    .first()
                )
                if pod_row is None:
                    raise MasterDataNotFoundError(f"Pod with ID {final_pod_id} was not found.")
                if (
                    final_pod_id != existing["pod_id"]
                    and _normalize_status_text(pod_row["status"]) != "active"
                ):
                    raise ValueError(
                        f"Cannot assign employee to Inactive pod '{pod_row['pod_name']}'."
                    )

            dup_code = db.execute(
                text(
                    "SELECT employee_id FROM employees "
                    "WHERE LOWER(TRIM(employee_code)) = LOWER(:c) AND employee_id <> :eid LIMIT 1"
                ),
                {"c": final_code, "eid": employee_id},
            ).first()
            if dup_code is not None:
                raise MasterDataConflictError(f"Employee code '{final_code}' already exists.")

            if final_email is not None:
                dup_email = db.execute(
                    text(
                        "SELECT employee_id FROM employees "
                        "WHERE LOWER(TRIM(email)) = LOWER(:e) AND employee_id <> :eid LIMIT 1"
                    ),
                    {"e": final_email, "eid": employee_id},
                ).first()
                if dup_email is not None:
                    raise MasterDataConflictError(f"Email '{final_email}' is already registered.")

            row = (
                db.execute(
                    text(
                        """
                        UPDATE employees
                        SET employee_code = :employee_code,
                            full_name = :full_name,
                            email = :email,
                            phone = :phone,
                            joining_date = :joining_date,
                            pod_id = :pod_id,
                            status = :status
                        WHERE employee_id = :eid
                        RETURNING employee_id, employee_code, full_name, email, phone,
                                  joining_date, pod_id, status, created_at
                        """
                    ),
                    {
                        "eid": employee_id,
                        "employee_code": final_code,
                        "full_name": final_name,
                        "email": final_email,
                        "phone": final_phone,
                        "joining_date": final_joining,
                        "pod_id": final_pod_id,
                        "status": final_status,
                    },
                )
                .mappings()
                .one()
            )
            assignment_count = int(
                db.execute(
                    text("SELECT COUNT(*) FROM employee_assignments WHERE employee_id = :eid"),
                    {"eid": employee_id},
                ).scalar_one()
            )
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Employee update conflicts with existing record.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_employee(
            {
                **dict(row),
                "pod_name": pod_row["pod_name"] if pod_row else None,
                "pod_status": pod_row["status"] if pod_row else None,
                "assignment_count": assignment_count,
            }
        )
        result["message"] = "Employee updated successfully."
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error updating employee_id=%s", employee_id)
        raise RuntimeError("Failed to update employee in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def delete_employee(db: Session, employee_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(employee_id, "employee_id")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = db.execute(
                text("SELECT employee_id, full_name FROM employees WHERE employee_id = :eid FOR UPDATE"),
                {"eid": employee_id},
            ).mappings().first()
            if existing is None:
                raise MasterDataNotFoundError(f"Employee with ID {employee_id} was not found.")

            assign_refs = int(db.execute(text("SELECT COUNT(*) FROM employee_assignments WHERE employee_id = :eid"), {"eid": employee_id}).scalar_one())
            avail_refs = int(db.execute(text("SELECT COUNT(*) FROM employee_availability WHERE employee_id = :eid"), {"eid": employee_id}).scalar_one())
            leave_refs = int(db.execute(text("SELECT COUNT(*) FROM leaves WHERE employee_id = :eid"), {"eid": employee_id}).scalar_one())
            comp_refs = int(db.execute(text("SELECT COUNT(*) FROM comp_offs WHERE employee_id = :eid"), {"eid": employee_id}).scalar_one())
            entry_refs = int(db.execute(text("SELECT COUNT(*) FROM roster_entries WHERE employee_id = :eid"), {"eid": employee_id}).scalar_one())
            conflict_refs = int(db.execute(text("SELECT COUNT(*) FROM roster_conflicts WHERE employee_id = :eid"), {"eid": employee_id}).scalar_one())

            total_refs = assign_refs + avail_refs + leave_refs + comp_refs + entry_refs + conflict_refs
            if total_refs > 0:
                raise MasterDataConflictError(
                    f"Cannot delete employee '{existing['full_name']}' because dependent records exist "
                    f"(assignments={assign_refs}, availability={avail_refs}, leaves={leave_refs}, "
                    f"comp_offs={comp_refs}, roster_entries={entry_refs}, conflicts={conflict_refs}). "
                    "Set status to 'Inactive' instead."
                )

            db.execute(text("DELETE FROM employees WHERE employee_id = :eid"), {"eid": employee_id})
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Cannot delete referenced employee.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        return {"employee_id": employee_id, "message": "Employee deleted successfully."}
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error deleting employee_id=%s", employee_id)
        raise RuntimeError("Failed to delete employee from the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


# =============================================================================
# Employee Assignments CRUD
# =============================================================================


def _serialize_assignment(row: dict[str, Any]) -> dict[str, Any]:
    start_dt = row.get("start_date")
    end_dt = row.get("end_date")
    return {
        "assignment_id": int(row["assignment_id"]),
        "employee_id": int(row["employee_id"]),
        "employee_code": row.get("employee_code"),
        "employee_name": row.get("employee_name"),
        "employee_status": row.get("employee_status"),
        "brand_id": int(row["brand_id"]),
        "brand_code": row.get("brand_code"),
        "brand_name": row.get("brand_name"),
        "process_id": int(row["process_id"]),
        "process_code": row.get("process_code"),
        "process_name": row.get("process_name"),
        "start_date": start_dt.isoformat() if start_dt is not None else None,
        "end_date": end_dt.isoformat() if end_dt is not None else None,
        "status": row["status"],
        "created_at": _format_created_at(row.get("created_at")),
        "roster_entry_count": int(row.get("roster_entry_count") or 0),
    }


def _validate_assignment_relations(
    db: Session,
    *,
    employee_id: int,
    brand_id: int,
    process_id: int,
    start_date: date,
    end_date: date | None,
    final_status: str,
    check_active_targets: bool,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    if end_date is not None and end_date < start_date:
        raise ValueError("end_date must be on or after start_date.")

    emp = (
        db.execute(
            text("SELECT employee_id, employee_code, full_name, status FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id},
        )
        .mappings()
        .first()
    )
    if emp is None:
        raise MasterDataNotFoundError(f"Employee with ID {employee_id} was not found.")

    brand = (
        db.execute(
            text("SELECT brand_id, brand_code, brand_name, status FROM brands WHERE brand_id = :bid"),
            {"bid": brand_id},
        )
        .mappings()
        .first()
    )
    if brand is None:
        raise MasterDataNotFoundError(f"Brand with ID {brand_id} was not found.")

    proc = (
        db.execute(
            text("SELECT process_id, brand_id, process_code, process_name, status FROM processes WHERE process_id = :pid"),
            {"pid": process_id},
        )
        .mappings()
        .first()
    )
    if proc is None:
        raise MasterDataNotFoundError(f"Process with ID {process_id} was not found.")

    if int(proc["brand_id"]) != brand_id:
        raise ValueError(
            f"Process '{proc['process_name']}' (ID {process_id}) belongs to brand ID "
            f"{proc['brand_id']}, not brand ID {brand_id}."
        )

    if check_active_targets and final_status == "Active":
        if _normalize_status_text(emp["status"]) != "active":
            raise ValueError(f"Cannot keep an Active assignment for Inactive employee '{emp['full_name']}'.")
        if _normalize_status_text(brand["status"]) != "active":
            raise ValueError(f"Cannot keep an Active assignment for Inactive brand '{brand['brand_name']}'.")
        if _normalize_status_text(proc["status"]) != "active":
            raise ValueError(f"Cannot keep an Active assignment for Inactive process '{proc['process_name']}'.")

    return dict(emp), dict(brand), dict(proc)


def list_employee_assignments(
    db: Session,
    search: str | None = None,
    status: str | None = None,
    employee_id: int | None = None,
    brand_id: int | None = None,
    process_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_pagination(page, page_size)
    canonical_status = _validate_optional_status_filter(status)
    trimmed_search = _normalize_optional_text(search, "search", 100)
    if employee_id is not None:
        _validate_positive_id(employee_id, "employee_id")
    if brand_id is not None:
        _validate_positive_id(brand_id, "brand_id")
    if process_id is not None:
        _validate_positive_id(process_id, "process_id")

    conditions: list[str] = []
    params: dict[str, Any] = {}
    if trimmed_search:
        conditions.append(
            "(LOWER(e.employee_code) LIKE :search_q OR LOWER(e.full_name) LIKE :search_q "
            "OR LOWER(p.process_name) LIKE :search_q OR LOWER(b.brand_name) LIKE :search_q)"
        )
        params["search_q"] = f"%{trimmed_search.lower()}%"
    if canonical_status:
        conditions.append("LOWER(TRIM(COALESCE(ea.status, ''))) = :status_norm")
        params["status_norm"] = _normalize_status_text(canonical_status)
    if employee_id is not None:
        conditions.append("ea.employee_id = :employee_id")
        params["employee_id"] = employee_id
    if brand_id is not None:
        conditions.append("ea.brand_id = :brand_id")
        params["brand_id"] = brand_id
    if process_id is not None:
        conditions.append("ea.process_id = :process_id")
        params["process_id"] = process_id

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    caller_had_tx = db.in_transaction()
    try:
        total_count, raw_rows, total_pages = _execute_paginated_list(
            db,
            count_sql=f"""
                SELECT COUNT(*)
                FROM employee_assignments ea
                INNER JOIN employees e ON e.employee_id = ea.employee_id
                INNER JOIN brands b ON b.brand_id = ea.brand_id
                INNER JOIN processes p ON p.process_id = ea.process_id
                {where_sql}
            """,
            rows_sql=f"""
                SELECT ea.assignment_id, ea.employee_id, e.employee_code, e.full_name AS employee_name,
                       e.status AS employee_status, ea.brand_id, b.brand_code, b.brand_name,
                       ea.process_id, p.process_code, p.process_name,
                       ea.start_date, ea.end_date, ea.status, ea.created_at,
                       COALESCE(rc.roster_entry_count, 0) AS roster_entry_count
                FROM employee_assignments ea
                INNER JOIN employees e ON e.employee_id = ea.employee_id
                INNER JOIN brands b ON b.brand_id = ea.brand_id
                INNER JOIN processes p ON p.process_id = ea.process_id
                LEFT JOIN (
                    SELECT assignment_id, COUNT(*) AS roster_entry_count
                    FROM roster_entries
                    GROUP BY assignment_id
                ) rc ON rc.assignment_id = ea.assignment_id
                {where_sql}
                ORDER BY ea.start_date DESC, e.full_name ASC, ea.assignment_id DESC
                LIMIT :limit OFFSET :offset
            """,
            params=params,
            page=page,
            page_size=page_size,
        )
        items = [_serialize_assignment(r) for r in raw_rows]
        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": total_count > 0 and page > 1,
            "items": items,
            "message": f"Retrieved {len(items)} employee assignment(s).",
        }
    except ValueError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error listing employee assignments")
        raise RuntimeError("Failed to list employee assignments from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def get_employee_assignment_by_id(db: Session, assignment_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(assignment_id, "assignment_id")
    caller_had_tx = db.in_transaction()
    try:
        row = (
            db.execute(
                text(
                    """
                    SELECT ea.assignment_id, ea.employee_id, e.employee_code, e.full_name AS employee_name,
                           e.status AS employee_status, ea.brand_id, b.brand_code, b.brand_name,
                           ea.process_id, p.process_code, p.process_name,
                           ea.start_date, ea.end_date, ea.status, ea.created_at,
                           COALESCE(rc.roster_entry_count, 0) AS roster_entry_count
                    FROM employee_assignments ea
                    INNER JOIN employees e ON e.employee_id = ea.employee_id
                    INNER JOIN brands b ON b.brand_id = ea.brand_id
                    INNER JOIN processes p ON p.process_id = ea.process_id
                    LEFT JOIN (
                        SELECT assignment_id, COUNT(*) AS roster_entry_count
                        FROM roster_entries
                        GROUP BY assignment_id
                    ) rc ON rc.assignment_id = ea.assignment_id
                    WHERE ea.assignment_id = :assignment_id
                    """
                ),
                {"assignment_id": assignment_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise MasterDataNotFoundError(
                f"Employee assignment with ID {assignment_id} was not found."
            )
        return _serialize_assignment(dict(row))
    except (MasterDataNotFoundError, ValueError):
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching assignment_id=%s", assignment_id)
        raise RuntimeError("Failed to retrieve employee assignment from the database.") from exc
    finally:
        if not caller_had_tx and db.in_transaction():
            db.rollback()


def create_employee_assignment(
    db: Session,
    *,
    employee_id: int,
    brand_id: int,
    process_id: int,
    start_date: date | datetime | str,
    end_date: date | datetime | str | None = None,
    status: str | None = "Active",
) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(employee_id, "employee_id")
    _validate_positive_id(brand_id, "brand_id")
    _validate_positive_id(process_id, "process_id")
    parsed_start = _parse_optional_date(start_date, "start_date")
    if parsed_start is None:
        raise ValueError("start_date is required.")
    parsed_end = _parse_optional_date(end_date, "end_date")
    clean_status = _validate_master_status(status, default="Active")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            emp, brand, proc = _validate_assignment_relations(
                db,
                employee_id=employee_id,
                brand_id=brand_id,
                process_id=process_id,
                start_date=parsed_start,
                end_date=parsed_end,
                final_status=clean_status,
                check_active_targets=True,
            )

            row = (
                db.execute(
                    text(
                        """
                        INSERT INTO employee_assignments (
                            employee_id, brand_id, process_id, start_date, end_date, status
                        )
                        VALUES (
                            :employee_id, :brand_id, :process_id, :start_date, :end_date, :status
                        )
                        RETURNING assignment_id, employee_id, brand_id, process_id,
                                  start_date, end_date, status, created_at
                        """
                    ),
                    {
                        "employee_id": employee_id,
                        "brand_id": brand_id,
                        "process_id": process_id,
                        "start_date": parsed_start,
                        "end_date": parsed_end,
                        "status": clean_status,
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
            raise _translate_integrity_error(exc, "Invalid employee assignment relation.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_assignment(
            {
                **dict(row),
                "employee_code": emp["employee_code"],
                "employee_name": emp["full_name"],
                "employee_status": emp["status"],
                "brand_code": brand["brand_code"],
                "brand_name": brand["brand_name"],
                "process_code": proc["process_code"],
                "process_name": proc["process_name"],
                "roster_entry_count": 0,
            }
        )
        result["message"] = "Employee assignment created successfully."
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error creating employee assignment")
        raise RuntimeError("Failed to create employee assignment in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def update_employee_assignment(db: Session, assignment_id: int, **updates: Any) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(assignment_id, "assignment_id")
    allowed = {"employee_id", "brand_id", "process_id", "start_date", "end_date", "status"}
    unknown = sorted(set(updates.keys()) - allowed)
    if unknown:
        raise ValueError(f"Unsupported assignment update field(s): {', '.join(unknown)}.")
    if not updates:
        raise ValueError("At least one assignment field must be provided to update.")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = (
                db.execute(
                    text(
                        "SELECT assignment_id, employee_id, brand_id, process_id, "
                        "start_date, end_date, status, created_at "
                        "FROM employee_assignments WHERE assignment_id = :aid FOR UPDATE"
                    ),
                    {"aid": assignment_id},
                )
                .mappings()
                .first()
            )
            if existing is None:
                raise MasterDataNotFoundError(
                    f"Employee assignment with ID {assignment_id} was not found."
                )

            final_emp_id = (
                _validate_positive_id(updates["employee_id"], "employee_id")
                if "employee_id" in updates
                else int(existing["employee_id"])
            )
            final_brand_id = (
                _validate_positive_id(updates["brand_id"], "brand_id")
                if "brand_id" in updates
                else int(existing["brand_id"])
            )
            final_proc_id = (
                _validate_positive_id(updates["process_id"], "process_id")
                if "process_id" in updates
                else int(existing["process_id"])
            )
            if "start_date" in updates:
                final_start = _parse_optional_date(updates["start_date"], "start_date")
                if final_start is None:
                    raise ValueError("start_date cannot be null.")
            else:
                final_start = existing["start_date"]
            final_end = (
                _parse_optional_date(updates["end_date"], "end_date")
                if "end_date" in updates
                else existing["end_date"]
            )
            final_status = (
                _validate_master_status(updates["status"])
                if "status" in updates
                else existing["status"]
            )

            targets_changed = any(
                k in updates for k in ("employee_id", "brand_id", "process_id")
            ) or (final_status == "Active" and _normalize_status_text(existing["status"]) != "active")

            emp, brand, proc = _validate_assignment_relations(
                db,
                employee_id=final_emp_id,
                brand_id=final_brand_id,
                process_id=final_proc_id,
                start_date=final_start,
                end_date=final_end,
                final_status=final_status,
                check_active_targets=targets_changed,
            )

            row = (
                db.execute(
                    text(
                        """
                        UPDATE employee_assignments
                        SET employee_id = :employee_id,
                            brand_id = :brand_id,
                            process_id = :process_id,
                            start_date = :start_date,
                            end_date = :end_date,
                            status = :status
                        WHERE assignment_id = :aid
                        RETURNING assignment_id, employee_id, brand_id, process_id,
                                  start_date, end_date, status, created_at
                        """
                    ),
                    {
                        "aid": assignment_id,
                        "employee_id": final_emp_id,
                        "brand_id": final_brand_id,
                        "process_id": final_proc_id,
                        "start_date": final_start,
                        "end_date": final_end,
                        "status": final_status,
                    },
                )
                .mappings()
                .one()
            )
            entry_count = int(
                db.execute(
                    text("SELECT COUNT(*) FROM roster_entries WHERE assignment_id = :aid"),
                    {"aid": assignment_id},
                ).scalar_one()
            )
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Invalid employee assignment update.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        result = _serialize_assignment(
            {
                **dict(row),
                "employee_code": emp["employee_code"],
                "employee_name": emp["full_name"],
                "employee_status": emp["status"],
                "brand_code": brand["brand_code"],
                "brand_name": brand["brand_name"],
                "process_code": proc["process_code"],
                "process_name": proc["process_name"],
                "roster_entry_count": entry_count,
            }
        )
        result["message"] = "Employee assignment updated successfully."
        return result
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error updating assignment_id=%s", assignment_id)
        raise RuntimeError("Failed to update employee assignment in the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise


def delete_employee_assignment(db: Session, assignment_id: int) -> dict[str, Any]:
    if db is None:
        raise ValueError("Database session must not be None.")
    _validate_positive_id(assignment_id, "assignment_id")

    caller_had_tx = db.in_transaction()
    nested_rolled_back = False
    savepoint = None
    try:
        try:
            savepoint = db.begin_nested()
            existing = db.execute(
                text(
                    "SELECT assignment_id FROM employee_assignments WHERE assignment_id = :aid FOR UPDATE"
                ),
                {"aid": assignment_id},
            ).first()
            if existing is None:
                raise MasterDataNotFoundError(
                    f"Employee assignment with ID {assignment_id} was not found."
                )

            entry_refs = int(
                db.execute(
                    text("SELECT COUNT(*) FROM roster_entries WHERE assignment_id = :aid"),
                    {"aid": assignment_id},
                ).scalar_one()
            )
            if entry_refs > 0:
                raise MasterDataConflictError(
                    f"Cannot delete assignment {assignment_id} because {entry_refs} "
                    "roster entry record(s) reference it. Set status to 'Inactive' instead."
                )

            db.execute(
                text("DELETE FROM employee_assignments WHERE assignment_id = :aid"),
                {"aid": assignment_id},
            )
            savepoint.commit()
        except IntegrityError as exc:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise _translate_integrity_error(exc, "Cannot delete referenced employee assignment.") from exc
        except Exception:
            if savepoint is not None:
                savepoint.rollback()
                nested_rolled_back = True
            raise

        if not caller_had_tx:
            db.commit()
        return {
            "assignment_id": assignment_id,
            "message": "Employee assignment deleted successfully.",
        }
    except (MasterDataNotFoundError, MasterDataConflictError, ValueError):
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
    except SQLAlchemyError as exc:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        logger.exception("Database error deleting assignment_id=%s", assignment_id)
        raise RuntimeError("Failed to delete employee assignment from the database.") from exc
    except Exception:
        if not nested_rolled_back or not caller_had_tx:
            db.rollback()
        raise
