"""Cookie helpers, CSRF protection, and RBAC FastAPI dependencies."""

import hmac
from collections.abc import Callable
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.models import Student, User, UserSession
from app.services.auth_service import (
    ADMIN_ROLE,
    USER_ROLE,
    AuthError,
    AuthService,
)


def get_auth_service(settings: Settings = Depends(get_settings)) -> AuthService:
    """Dependency provider for AuthService."""
    return AuthService(settings)


def is_production_env(settings: Settings) -> bool:
    """Return True when running in production mode."""
    return settings.app_env.strip().lower() == "production"


def set_auth_cookies(
    response: Response,
    settings: Settings,
    raw_session_token: str,
    csrf_token: str,
) -> None:
    """Attach HTTP-only session cookie and JS-readable CSRF cookie."""
    secure = is_production_env(settings)
    max_age = max(1, int(settings.session_ttl_hours or 24)) * 3600

    response.set_cookie(
        key=settings.auth_cookie_name,
        value=raw_session_token,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
        max_age=max_age,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/",
        max_age=max_age,
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    """Clear session and CSRF cookies using matching security attributes."""
    secure = is_production_env(settings)

    response.delete_cookie(
        key=settings.auth_cookie_name,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/",
    )


def _allowed_origins(settings: Settings) -> set[str]:
    origins = {o.strip().rstrip("/") for o in settings.cors_origin_list if o.strip()}
    frontend_origin = settings.frontend_base_url.strip().rstrip("/")
    if frontend_origin:
        origins.add(frontend_origin)
    return origins


def validate_request_origin(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Validate Origin (or Referer fallback) against configured frontend origins."""
    allowed = _allowed_origins(settings)
    origin = request.headers.get("origin")
    if origin is not None:
        normalized = origin.strip().rstrip("/")
        if normalized not in allowed:
            raise HTTPException(status_code=403, detail="Invalid request origin.")
        return

    referer = request.headers.get("referer")
    if referer is not None:
        parts = urlsplit(referer.strip())
        if not parts.scheme or not parts.netloc:
            raise HTTPException(status_code=403, detail="Invalid request referer.")
        referer_origin = f"{parts.scheme}://{parts.netloc}".rstrip("/")
        if referer_origin not in allowed:
            raise HTTPException(status_code=403, detail="Invalid request origin.")


def get_current_session_and_user(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> tuple[User, UserSession]:
    """Validate the session cookie and return the active (User, UserSession) pair."""
    raw_token = request.cookies.get(settings.auth_cookie_name)
    if not raw_token:
        raise HTTPException(status_code=401, detail="Authentication required.")

    try:
        return auth_service.validate_session(db, raw_token)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def get_current_user(
    auth: tuple[User, UserSession] = Depends(get_current_session_and_user),
) -> User:
    """Return the currently authenticated, active User."""
    return auth[0]


def verify_csrf(
    request: Request,
    auth: tuple[User, UserSession] = Depends(get_current_session_and_user),
    settings: Settings = Depends(get_settings),
) -> tuple[User, UserSession]:
    """Enforce Origin and double-submit X-CSRF-Token validation for state-changing requests."""
    validate_request_origin(request, settings)

    user, session = auth
    header_token = (request.headers.get("x-csrf-token") or "").strip()
    cookie_token = (request.cookies.get(settings.csrf_cookie_name) or "").strip()

    if not header_token or not cookie_token:
        raise HTTPException(status_code=403, detail="Missing CSRF token.")

    if not hmac.compare_digest(header_token, cookie_token):
        raise HTTPException(status_code=403, detail="CSRF token mismatch.")

    if not hmac.compare_digest(header_token, session.csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token for session.")

    return user, session


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    """Build a FastAPI dependency that restricts access to the given roles."""

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions.")
        return current_user

    return _dependency


require_admin = require_roles(ADMIN_ROLE)
require_user = require_roles(USER_ROLE)


def get_optional_current_student(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Student | None:
    """Return the authenticated user's linked Student record, or None if unlinked."""
    return db.execute(
        select(Student).where(Student.user_id == current_user.id)
    ).scalar_one_or_none()


def get_current_student(
    student: Student | None = Depends(get_optional_current_student),
) -> Student:
    """Resolve only the authenticated user's own linked Student record."""
    if student is None:
        raise HTTPException(
            status_code=404,
            detail="No student profile is linked to the authenticated user.",
        )
    return student


def require_student_owner(
    student_id: int,
    current_user: User,
    db: Session,
    *,
    allow_admin: bool = False,
) -> Student:
    """Verify student existence and ownership (strictly owner-only unless allow_admin=True)."""
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(
            status_code=404,
            detail=f"Student {student_id} not found.",
        )
    if allow_admin and current_user.role == ADMIN_ROLE:
        return student
    if student.user_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to access this student's resources.",
        )
    return student
