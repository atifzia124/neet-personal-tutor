"""Security primitives: password hashing (Argon2id) and JWT encode/verify.

These are pure, dependency-light helpers. The full authentication flow
(sessions, refresh rotation, RBAC guards) is built on top of them in Phase 5.
Keeping them in `core` lets any module verify a token without importing auth.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.errors import AuthenticationError

_hasher = PasswordHasher()  # Argon2id defaults are OWASP-appropriate


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, plain)
    except VerifyMismatchError:
        return False


def needs_rehash(hashed: str) -> bool:
    """True if the hash was made with outdated parameters (rehash on next login)."""
    return _hasher.check_needs_rehash(hashed)


class TokenType:
    ACCESS = "access"
    REFRESH = "refresh"
    VERIFY = "verify"
    RESET = "reset"


def create_token(
    subject: str,
    *,
    token_type: str,
    secret: str,
    algorithm: str,
    expires_delta: timedelta,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
        "jti": str(uuid.uuid4()),  # unique id -> enables refresh-token revocation
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, secret, algorithm=algorithm)


def decode_token(
    token: str,
    *,
    secret: str,
    algorithm: str,
    expected_type: str | None = None,
) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, secret, algorithms=[algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token has expired", code="token_expired") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid token", code="invalid_token") from exc

    if expected_type is not None and payload.get("type") != expected_type:
        raise AuthenticationError("Unexpected token type", code="invalid_token_type")
    return payload
