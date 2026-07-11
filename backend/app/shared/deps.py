"""Cross-module FastAPI dependencies: request-scoped DB session and the
authenticated principal with role guards.

Lives in `shared` (not in a module) so every module can depend on it without
violating the module-independence contract: modules never import each other,
they import core/shared.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.container import Container
from app.core.errors import AuthenticationError, AuthorizationError, RateLimitError
from app.core.security import TokenType, decode_token
from app.db.models import AccountStatus, AppUser, ParentProfile, StudentProfile, UserRole

_bearer = HTTPBearer(auto_error=False)


def get_container(request: Request) -> Container:
    return request.app.state.container


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(
    container: Container = Depends(get_container),
) -> AsyncIterator[AsyncSession]:
    async with container.database.session() as session:
        yield session


@dataclass(slots=True)
class CurrentUser:
    """The authenticated principal, with eagerly-loaded role profile ids."""

    user: AppUser
    student_profile: StudentProfile | None = None
    parent_profile: ParentProfile | None = None

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def role(self) -> UserRole:
        return self.user.role


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> CurrentUser:
    if credentials is None:
        raise AuthenticationError("Missing bearer token", code="missing_token")
    payload = decode_token(
        credentials.credentials,
        secret=settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
        expected_type=TokenType.ACCESS,
    )
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("Malformed token subject", code="invalid_token") from exc

    user = await session.get(AppUser, user_id)
    if user is None or user.deleted_at is not None:
        raise AuthenticationError("User no longer exists", code="user_not_found")
    if user.status == AccountStatus.suspended:
        raise AuthorizationError("Account suspended", code="account_suspended")

    principal = CurrentUser(user=user)
    if user.role == UserRole.student:
        result = await session.execute(
            select(StudentProfile).where(StudentProfile.user_id == user.id)
        )
        principal.student_profile = result.scalar_one_or_none()
    elif user.role == UserRole.parent:
        result = await session.execute(
            select(ParentProfile).where(ParentProfile.user_id == user.id)
        )
        principal.parent_profile = result.scalar_one_or_none()
    return principal


def require_role(*roles: UserRole):  # type: ignore[no-untyped-def]
    """RBAC dependency guard: `Depends(require_role(UserRole.admin))`."""

    async def _guard(principal: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if principal.role not in roles:
            raise AuthorizationError(
                f"Requires role: {', '.join(r.value for r in roles)}",
                code="insufficient_role",
            )
        return principal

    return _guard


async def get_current_student(
    principal: CurrentUser = Depends(require_role(UserRole.student)),
) -> CurrentUser:
    if principal.student_profile is None:
        raise AuthorizationError("No student profile for this account", code="no_student_profile")
    return principal


def rate_limit(bucket: str, *, limit: int, window_seconds: int = 60):  # type: ignore[no-untyped-def]
    """Edge rate-limit guard, keyed by bucket + client IP (biology-beta 10.3).

    `Depends(rate_limit("login", limit=10))`. Fails closed with 429 when the
    fixed window is exceeded.
    """

    async def _guard(
        request: Request, container: Container = Depends(get_container)
    ) -> None:
        client_ip = request.client.host if request.client else "unknown"
        key = f"{bucket}:{client_ip}"
        allowed = await container.rate_limiter.hit(
            key, limit=limit, window_seconds=window_seconds
        )
        if not allowed:
            raise RateLimitError(
                "Too many requests — please slow down and try again shortly.",
                code="rate_limited",
            )

    return _guard
