"""Shared authentication helpers for backend API route tests."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import Student, User
from app.services.auth_service import ADMIN_ROLE, USER_ROLE, AuthService


def create_user_and_authenticate(
    client: TestClient,
    db: Session,
    *,
    email: str,
    role: str = USER_ROLE,
    full_name: str = "Test User",
    google_sub: str | None = None,
    student: Student | None = None,
    settings: Settings | None = None,
) -> User:
    """Create or reuse a User + UserSession in DB, optionally link Student, and configure TestClient cookies/CSRF."""
    active_settings = settings or get_settings()
    normalized_email = email.lower()
    user = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if user is None:
        sub = google_sub or f"sub-{normalized_email}"
        user = User(
            email=normalized_email,
            google_sub=sub,
            full_name=full_name,
            role=role,
            is_active=True,
        )
        db.add(user)
        db.flush()

    if student is not None:
        student.user_id = user.id

    db.commit()
    db.refresh(user)

    bundle = AuthService(active_settings).create_session(db, user)
    client.cookies.set(active_settings.auth_cookie_name, bundle.raw_token)
    client.cookies.set(active_settings.csrf_cookie_name, bundle.csrf_token)
    client.headers.update(
        {
            "X-CSRF-Token": bundle.csrf_token,
            "Origin": active_settings.frontend_base_url.rstrip("/"),
        }
    )
    return user


def authenticate_as_admin(
    client: TestClient,
    db: Session,
    *,
    settings: Settings | None = None,
) -> User:
    """Authenticate TestClient as the ADMIN user."""
    active_settings = settings or get_settings()
    admin_email = (active_settings.admin_email or "2315049@nec.edu.in").strip().lower()
    return create_user_and_authenticate(
        client,
        db,
        email=admin_email,
        role=ADMIN_ROLE,
        full_name="Admin User",
        google_sub="sub-admin-test",
        settings=active_settings,
    )
