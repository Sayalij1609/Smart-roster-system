from typing import Any

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.services.auth_service import (
    AuthenticationError,
    authenticate_ops_manager,
    get_demo_credentials,
    verify_access_token,
)

auth_router = APIRouter(
    prefix="/api/auth",
    tags=["Operations Manager Authentication"],
)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)


def _extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip()


@auth_router.post(
    "/login",
    status_code=status.HTTP_200_OK,
    summary="Sign in as Operations Manager against fixed backend credentials",
)
def login_ops_manager_endpoint(payload: LoginRequest) -> dict[str, Any]:
    try:
        return authenticate_ops_manager(payload.username, payload.password)
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@auth_router.get(
    "/me",
    status_code=status.HTTP_200_OK,
    summary="Verify current Operations Manager bearer session",
)
def get_current_ops_manager_endpoint(
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    token = _extract_bearer_token(authorization)
    try:
        user = verify_access_token(token)
        return {"authenticated": True, "user": user}
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@auth_router.get(
    "/demo-credentials",
    status_code=status.HTTP_200_OK,
    summary="Retrieve configured fixed Operations Manager sign-in credentials for display",
)
def get_demo_credentials_endpoint() -> dict[str, str]:
    return get_demo_credentials()


@auth_router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Sign out Operations Manager session",
)
def logout_ops_manager_endpoint() -> dict[str, str]:
    return {"message": "Signed out of Operations Manager session."}
