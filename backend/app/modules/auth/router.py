"""Auth HTTP routes."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import PlanTier, UserRole
from app.modules.auth.schemas import (
    LinkStudentIn,
    LoginIn,
    RefreshIn,
    RegisterParentIn,
    RegisterStudentIn,
    TokenPairOut,
    UserOut,
)
from app.modules.auth.service import AuthService
from app.shared.deps import (
    CurrentUser,
    get_current_user,
    get_session,
    get_settings_dep,
    rate_limit,
    require_role,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _service(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> AuthService:
    return AuthService(session, settings, email=request.app.state.container.email)


class RegisterOut(BaseModel):
    # When email verification is required, tokens are withheld until verified.
    verification_required: bool = False
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"


class VerifyIn(BaseModel):
    token: str


class ResendVerificationIn(BaseModel):
    email: str


class ForgotPasswordIn(BaseModel):
    email: str


class ResetPasswordIn(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


async def _post_register(
    service: AuthService, settings: Settings, email: str, password: str, request: Request
) -> RegisterOut:
    """Auto-login only when the account is immediately active (auto-verify).
    Otherwise withhold tokens until the email is verified."""
    if not settings.auth_auto_verify:
        return RegisterOut(verification_required=True)
    _, access, refresh = await service.login(
        email=email, password=password, user_agent=request.headers.get("user-agent")
    )
    return RegisterOut(access_token=access, refresh_token=refresh)


@router.post(
    "/register/student",
    response_model=RegisterOut,
    status_code=201,
    dependencies=[Depends(rate_limit("register", limit=20, window_seconds=3600))],
)
async def register_student(
    body: RegisterStudentIn,
    request: Request,
    service: AuthService = Depends(_service),
    settings: Settings = Depends(get_settings_dep),
) -> RegisterOut:
    await service.register_student(
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        grade=body.grade,
        is_dropper=body.is_dropper,
    )
    return await _post_register(service, settings, body.email, body.password, request)


@router.post(
    "/register/parent",
    response_model=RegisterOut,
    status_code=201,
    dependencies=[Depends(rate_limit("register", limit=20, window_seconds=3600))],
)
async def register_parent(
    body: RegisterParentIn,
    request: Request,
    service: AuthService = Depends(_service),
    settings: Settings = Depends(get_settings_dep),
) -> RegisterOut:
    await service.register_parent(
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        student_email=body.student_email,
        relationship=body.relationship,
    )
    return await _post_register(service, settings, body.email, body.password, request)


@router.post(
    "/login",
    response_model=TokenPairOut,
    dependencies=[Depends(rate_limit("login", limit=10))],
)
async def login(
    body: LoginIn,
    request: Request,
    service: AuthService = Depends(_service),
) -> TokenPairOut:
    _, access, refresh = await service.login(
        email=body.email, password=body.password,
        user_agent=request.headers.get("user-agent"),
    )
    return TokenPairOut(access_token=access, refresh_token=refresh)


@router.post("/verify", response_model=UserOut)
async def verify_email(body: VerifyIn, service: AuthService = Depends(_service)) -> UserOut:
    user = await service.verify_email(body.token)
    return UserOut(
        id=user.id, email=user.email, role=user.role.value, tier=user.tier.value
    )


@router.post("/verify/resend", status_code=202)
async def resend_verification(
    body: ResendVerificationIn, service: AuthService = Depends(_service)
) -> dict[str, str]:
    await service.resend_verification(body.email)
    return {"status": "sent_if_unverified"}


@router.post("/password/forgot", status_code=202)
async def forgot_password(
    body: ForgotPasswordIn,
    service: AuthService = Depends(_service),
    _: None = Depends(rate_limit("forgot", limit=5)),
) -> dict[str, str]:
    await service.request_password_reset(body.email)
    return {"status": "sent_if_exists"}


@router.post("/password/reset", status_code=204, response_class=Response)
async def reset_password(
    body: ResetPasswordIn, service: AuthService = Depends(_service)
) -> Response:
    await service.reset_password(body.token, body.new_password)
    return Response(status_code=204)


@router.post("/refresh", response_model=TokenPairOut)
async def refresh(body: RefreshIn, service: AuthService = Depends(_service)) -> TokenPairOut:
    access, new_refresh = await service.refresh(body.refresh_token)
    return TokenPairOut(access_token=access, refresh_token=new_refresh)


@router.post("/logout", status_code=204, response_class=Response)
async def logout(body: RefreshIn, service: AuthService = Depends(_service)) -> Response:
    await service.logout(body.refresh_token)
    return Response(status_code=204)


@router.get("/me", response_model=UserOut)
async def me(principal: CurrentUser = Depends(get_current_user)) -> UserOut:
    full_name = None
    onboarding = None
    if principal.student_profile is not None:
        full_name = principal.student_profile.full_name
        onboarding = principal.student_profile.onboarding_completed
    elif principal.parent_profile is not None:
        full_name = principal.parent_profile.full_name
    return UserOut(
        id=principal.user.id,
        email=principal.user.email,
        role=principal.user.role.value,
        tier=principal.user.tier.value,
        full_name=full_name,
        onboarding_completed=onboarding,
    )


class UpgradeIn(BaseModel):
    tier: Literal["free", "plus", "pro"] = "plus"


@router.post("/upgrade", response_model=UserOut)
async def upgrade_tier(
    body: UpgradeIn,
    principal: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    """Mock billing: switch tier instantly (real payment provider is a later
    commerce sub-phase — PRD §8)."""
    principal.user.tier = PlanTier(body.tier)
    await session.flush()
    return UserOut(
        id=principal.user.id,
        email=principal.user.email,
        role=principal.user.role.value,
        tier=principal.user.tier.value,
    )


@router.post("/parent/link", status_code=201)
async def link_student(
    body: LinkStudentIn,
    principal: CurrentUser = Depends(require_role(UserRole.parent)),
    service: AuthService = Depends(_service),
) -> dict[str, str]:
    assert principal.parent_profile is not None
    link = await service.link_student(
        principal.parent_profile, body.student_email, body.relationship
    )
    return {"link_id": str(link.id), "status": link.status}
