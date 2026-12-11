"""Pydantic schemas for Milestone 6 authentication and session endpoints."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GoogleLoginRequest(BaseModel):
    """Request payload containing a Google Identity Services ID token credential."""

    credential: str = Field(..., min_length=1, description="Google ID token credential")


class PasswordRegisterRequest(BaseModel):
    """Request payload for email/password account registration."""

    full_name: str = Field(..., min_length=2, max_length=160)
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)


class PasswordLoginRequest(BaseModel):
    """Request payload for email/password sign-in."""

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class LinkedStudentSummary(BaseModel):
    """Safe summary of the Student profile linked to an authenticated user."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    college: str
    batch: str
    cgpa: float
    timezone: str


class AuthUserRead(BaseModel):
    """Safe authenticated user profile (never exposes tokens or session hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    avatar_url: str | None = None
    role: Literal["ADMIN", "USER"]
    is_active: bool
    student: LinkedStudentSummary | None = None


class GoogleLoginResponse(BaseModel):
    """Response returned after successful Google Sign-In."""

    user: AuthUserRead
    csrf_token: str
    is_new_user: bool


class LogoutResponse(BaseModel):
    """Response returned after session revocation and cookie clearing."""

    message: str
