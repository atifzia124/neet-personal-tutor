"""Auth use-cases: registration (student/parent/admin), login, refresh-token
rotation, logout, parent-student linking. Built on core.security primitives.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.email import EmailSender
from app.core.errors import AuthenticationError, ConflictError, NotFoundError
from app.core.security import TokenType, create_token, decode_token, hash_password, verify_password
from app.db.models import (
    AccountStatus,
    AppUser,
    AuditLog,
    AuthSession,
    ParentProfile,
    ParentStudentLink,
    StudentProfile,
    UserRole,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_refresh(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(
        self, session: AsyncSession, settings: Settings, email: EmailSender | None = None
    ) -> None:
        self._session = session
        self._settings = settings
        self._email = email

    def _new_account_status(self) -> tuple[AccountStatus, object]:
        """Auto-verify in dev/beta; require email verification in production."""
        if self._settings.auth_auto_verify:
            return AccountStatus.active, _now()
        return AccountStatus.pending_verification, None

    # ------------------------------------------------------------ registration
    async def register_student(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        grade: int | None = None,
        is_dropper: bool = False,
    ) -> AppUser:
        await self._ensure_email_free(email)
        status, verified_at = self._new_account_status()
        user = AppUser(
            email=email,
            password_hash=hash_password(password),
            role=UserRole.student,
            status=status,
            email_verified_at=verified_at,
        )
        self._session.add(user)
        await self._session.flush()
        self._session.add(
            StudentProfile(user_id=user.id, full_name=full_name, grade=grade, is_dropper=is_dropper)
        )
        await self._audit(user.id, "register", "student")
        await self._session.flush()
        if not self._settings.auth_auto_verify:
            await self.send_verification(user)
        return user

    async def register_parent(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        student_email: str | None = None,
        relationship: str | None = None,
    ) -> AppUser:
        await self._ensure_email_free(email)
        status, verified_at = self._new_account_status()
        user = AppUser(
            email=email,
            password_hash=hash_password(password),
            role=UserRole.parent,
            status=status,
            email_verified_at=verified_at,
        )
        self._session.add(user)
        await self._session.flush()
        parent = ParentProfile(user_id=user.id, full_name=full_name)
        self._session.add(parent)
        await self._session.flush()
        if student_email:
            await self.link_student(parent, student_email, relationship)
        await self._audit(user.id, "register", "parent")
        if not self._settings.auth_auto_verify:
            await self.send_verification(user)
        return user

    # ---------------------------------------------------- verification & reset
    async def send_verification(self, user: AppUser) -> None:
        token = create_token(
            str(user.id),
            token_type=TokenType.VERIFY,
            secret=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expires_delta=timedelta(hours=self._settings.verify_token_expire_hours),
        )
        link = f"{self._settings.frontend_base_url}/verify?token={token}"
        if self._email is not None:
            await self._email.send(
                to=user.email,
                subject="Verify your Aarambh account",
                body=f"Welcome to Aarambh! Verify your email to start: {link}",
            )

    async def resend_verification(self, email: str) -> None:
        result = await self._session.execute(
            select(AppUser).where(AppUser.email == email.lower())
        )
        user = result.scalar_one_or_none()
        if user is not None and user.email_verified_at is None:
            await self.send_verification(user)

    async def verify_email(self, token: str) -> AppUser:
        payload = decode_token(
            token,
            secret=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expected_type=TokenType.VERIFY,
        )
        user = await self._session.get(AppUser, uuid.UUID(payload["sub"]))
        if user is None:
            raise NotFoundError("Account not found", code="user_not_found")
        if user.email_verified_at is None:
            user.email_verified_at = _now()
            user.status = AccountStatus.active
            await self._audit(user.id, "email_verified")
            await self._session.flush()
        return user

    async def request_password_reset(self, email: str) -> None:
        result = await self._session.execute(
            select(AppUser).where(AppUser.email == email.lower())
        )
        user = result.scalar_one_or_none()
        if user is None:
            return  # do not leak which emails exist
        token = create_token(
            str(user.id),
            token_type=TokenType.RESET,
            secret=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expires_delta=timedelta(minutes=self._settings.reset_token_expire_minutes),
        )
        link = f"{self._settings.frontend_base_url}/reset-password?token={token}"
        if self._email is not None:
            await self._email.send(
                to=user.email,
                subject="Reset your Aarambh password",
                body=f"Reset your password (link expires soon): {link}",
            )
        await self._audit(user.id, "password_reset_requested")

    async def reset_password(self, token: str, new_password: str) -> None:
        payload = decode_token(
            token,
            secret=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expected_type=TokenType.RESET,
        )
        user = await self._session.get(AppUser, uuid.UUID(payload["sub"]))
        if user is None:
            raise NotFoundError("Account not found", code="user_not_found")
        user.password_hash = hash_password(new_password)
        # Revoke all refresh sessions on password reset (security).
        sessions = (
            await self._session.execute(
                select(AuthSession).where(
                    AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
                )
            )
        ).scalars().all()
        for s in sessions:
            s.revoked_at = _now()
        await self._audit(user.id, "password_reset")
        await self._session.flush()

    async def link_student(
        self, parent: ParentProfile, student_email: str, relationship: str | None = None
    ) -> ParentStudentLink:
        result = await self._session.execute(
            select(StudentProfile)
            .join(AppUser, AppUser.id == StudentProfile.user_id)
            .where(AppUser.email == student_email.lower())
        )
        student = result.scalar_one_or_none()
        if student is None:
            raise NotFoundError(
                f"No student account found for {student_email}", code="student_not_found"
            )
        existing = await self._session.execute(
            select(ParentStudentLink).where(
                ParentStudentLink.parent_id == parent.id,
                ParentStudentLink.student_id == student.id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise ConflictError("Already linked to this student", code="already_linked")
        link = ParentStudentLink(
            parent_id=parent.id,
            student_id=student.id,
            relationship_label=relationship,
            status="active",
            invited_at=_now(),
            accepted_at=_now(),
        )
        self._session.add(link)
        await self._session.flush()
        return link

    # ------------------------------------------------------------------ login
    async def login(
        self, *, email: str, password: str, user_agent: str | None = None
    ) -> tuple[AppUser, str, str]:
        result = await self._session.execute(
            select(AppUser).where(AppUser.email == email.lower())
        )
        user = result.scalar_one_or_none()
        if user is None or not verify_password(password, user.password_hash):
            raise AuthenticationError("Invalid email or password", code="invalid_credentials")
        if user.status == AccountStatus.suspended:
            raise AuthenticationError("Account suspended", code="account_suspended")
        if not self._settings.auth_auto_verify and user.email_verified_at is None:
            raise AuthenticationError(
                "Please verify your email before logging in.", code="email_not_verified"
            )
        user.last_login_at = _now()
        access, refresh = await self._issue_tokens(user, user_agent=user_agent)
        await self._audit(user.id, "login")
        return user, access, refresh

    async def refresh(self, refresh_token: str) -> tuple[str, str]:
        """Rotate: verify + revoke the presented refresh token, issue a new pair."""
        payload = decode_token(
            refresh_token,
            secret=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expected_type=TokenType.REFRESH,
        )
        token_hash = _hash_refresh(refresh_token)
        result = await self._session.execute(
            select(AuthSession).where(AuthSession.refresh_token_hash == token_hash)
        )
        db_session = result.scalar_one_or_none()
        if db_session is None or db_session.revoked_at is not None:
            raise AuthenticationError("Refresh token revoked or unknown", code="token_revoked")
        if db_session.expires_at.replace(tzinfo=timezone.utc) < _now():
            raise AuthenticationError("Refresh token expired", code="token_expired")

        user = await self._session.get(AppUser, uuid.UUID(payload["sub"]))
        if user is None:
            raise AuthenticationError("User no longer exists", code="user_not_found")

        db_session.revoked_at = _now()  # rotation: single use
        return await self._issue_tokens(user)

    async def logout(self, refresh_token: str) -> None:
        token_hash = _hash_refresh(refresh_token)
        result = await self._session.execute(
            select(AuthSession).where(AuthSession.refresh_token_hash == token_hash)
        )
        db_session = result.scalar_one_or_none()
        if db_session is not None and db_session.revoked_at is None:
            db_session.revoked_at = _now()
            await self._audit(db_session.user_id, "logout")

    # -------------------------------------------------------------- internals
    async def _issue_tokens(
        self, user: AppUser, *, user_agent: str | None = None
    ) -> tuple[str, str]:
        access = create_token(
            str(user.id),
            token_type=TokenType.ACCESS,
            secret=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expires_delta=timedelta(minutes=self._settings.access_token_expire_minutes),
            extra_claims={"role": user.role.value, "tier": user.tier.value},
        )
        refresh = create_token(
            str(user.id),
            token_type=TokenType.REFRESH,
            secret=self._settings.jwt_secret_key,
            algorithm=self._settings.jwt_algorithm,
            expires_delta=timedelta(days=self._settings.refresh_token_expire_days),
        )
        self._session.add(
            AuthSession(
                user_id=user.id,
                refresh_token_hash=_hash_refresh(refresh),
                user_agent=user_agent,
                expires_at=_now() + timedelta(days=self._settings.refresh_token_expire_days),
            )
        )
        await self._session.flush()
        return access, refresh

    async def _ensure_email_free(self, email: str) -> None:
        result = await self._session.execute(
            select(AppUser).where(AppUser.email == email.lower())
        )
        if result.scalar_one_or_none() is not None:
            raise ConflictError("An account with this email already exists", code="email_taken")

    async def _audit(self, user_id: uuid.UUID, action: str, resource: str | None = None) -> None:
        self._session.add(AuditLog(user_id=user_id, action=action, resource=resource))
        await self._session.flush()
