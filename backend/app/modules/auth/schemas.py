"""Auth wire DTOs."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class RegisterStudentIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    grade: int | None = Field(default=None, ge=11, le=12)
    is_dropper: bool = False


class RegisterParentIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    student_email: EmailStr | None = None
    relationship: str | None = Field(default=None, max_length=30)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class TokenPairOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: UUID
    email: str
    role: str
    tier: str
    full_name: str | None = None
    onboarding_completed: bool | None = None


class LinkStudentIn(BaseModel):
    student_email: EmailStr
    relationship: str | None = Field(default=None, max_length=30)
