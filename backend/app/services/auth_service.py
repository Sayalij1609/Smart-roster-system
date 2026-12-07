"""Fixed rule-based Operations Manager authentication without extra database tables."""

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

_DEFAULT_OPS_USERNAME = "ops_manager"
_DEFAULT_OPS_PASSWORD = "OpsManager@2026"
_DEFAULT_AUTH_SECRET = "smart-roster-ops-manager-rule-signing-key-2026"
_TOKEN_TTL_SECONDS = 60 * 60 * 24  # 24 hours


class AuthenticationError(Exception):
    """Raised when credentials or bearer tokens fail verification."""


def get_ops_manager_rules() -> dict[str, str]:
    """
    Resolve configured Operations Manager rule credentials from environment
    variables or fixed built-in backend defaults (no separate user DB required).
    """
    username = (os.getenv("OPS_MANAGER_USERNAME") or _DEFAULT_OPS_USERNAME).strip()
    password = (os.getenv("OPS_MANAGER_PASSWORD") or _DEFAULT_OPS_PASSWORD).strip()
    secret_key = (os.getenv("AUTH_SECRET_KEY") or _DEFAULT_AUTH_SECRET).strip()
    return {
        "username": username or _DEFAULT_OPS_USERNAME,
        "password": password or _DEFAULT_OPS_PASSWORD,
        "secret_key": secret_key or _DEFAULT_AUTH_SECRET,
        "full_name": "Operations Manager",
        "role": "Operations Manager",
    }


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * ((4 - (len(encoded) % 4)) % 4)
    return base64.urlsafe_b64decode(f"{encoded}{padding}".encode("ascii"))


def _sign_payload(payload_b64: str, secret_key: str) -> str:
    digest = hmac.new(
        secret_key.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return _b64url_encode(digest)


def create_access_token(user: dict[str, str], *, ttl_seconds: int = _TOKEN_TTL_SECONDS) -> str:
    rules = get_ops_manager_rules()
    now_ts = int(time.time())
    payload = {
        "sub": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
        "iat": now_ts,
        "exp": now_ts + ttl_seconds,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig_b64 = _sign_payload(payload_b64, rules["secret_key"])
    return f"{payload_b64}.{sig_b64}"


def authenticate_ops_manager(username: str, password: str) -> dict[str, Any]:
    """Validate Operations Manager credentials against fixed backend rules."""
    rules = get_ops_manager_rules()
    clean_user = (username or "").strip()
    clean_pass = password or ""

    valid_user = hmac.compare_digest(clean_user, rules["username"])
    valid_pass = hmac.compare_digest(clean_pass, rules["password"])
    if not (valid_user and valid_pass):
        raise AuthenticationError("Invalid Operations Manager username or password.")

    user_info = {
        "username": rules["username"],
        "full_name": rules["full_name"],
        "role": rules["role"],
    }
    token = create_access_token(user_info)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in_seconds": _TOKEN_TTL_SECONDS,
        "user": user_info,
    }


def verify_access_token(token: str | None) -> dict[str, str]:
    """Verify HMAC-SHA256 bearer token signature, expiry, and role."""
    if not token or "." not in token:
        raise AuthenticationError("Authentication required. Please sign in as Operations Manager.")

    parts = token.split(".", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise AuthenticationError("Invalid authentication token format.")

    payload_b64, provided_sig = parts
    rules = get_ops_manager_rules()
    expected_sig = _sign_payload(payload_b64, rules["secret_key"])
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise AuthenticationError("Invalid or tampered authentication session.")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise AuthenticationError("Malformed authentication token payload.") from exc

    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        raise AuthenticationError("Session expired. Please sign in again.")

    if not hmac.compare_digest(str(payload.get("sub") or ""), rules["username"]):
        raise AuthenticationError("Session does not match authorized Operations Manager account.")

    return {
        "username": rules["username"],
        "full_name": str(payload.get("full_name") or rules["full_name"]),
        "role": str(payload.get("role") or rules["role"]),
    }


def get_demo_credentials() -> dict[str, str]:
    """Expose configured fixed Operations Manager sign-in credentials for login display."""
    rules = get_ops_manager_rules()
    return {
        "username": rules["username"],
        "password": rules["password"],
        "full_name": rules["full_name"],
        "role": rules["role"],
        "note": "Fixed backend rule credentials (no separate authentication database required).",
    }
