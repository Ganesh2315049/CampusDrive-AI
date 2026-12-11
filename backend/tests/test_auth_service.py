"""Unit tests for Milestone 6 Stage 1: AuthService and session management."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.database.session import Base, init_db
from app.models import Student, User, UserSession
from app.services.auth_service import (
    ADMIN_ROLE,
    USER_ROLE,
    AuthService,
    InactiveUserError,
    InvalidGoogleTokenError,
    InvalidSessionError,
    hash_session_token,
)

TEST_CLIENT_ID = "test-google-client-id.apps.googleusercontent.com"
ADMIN_EMAIL = "2315049@nec.edu.in"


def _make_settings(**overrides) -> Settings:
    defaults = {
        "google_client_id": TEST_CLIENT_ID,
        "admin_email": ADMIN_EMAIL,
        "session_ttl_hours": 24,
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture()
def auth_db(tmp_path: Path) -> Generator[Session, None, None]:
    db_path = tmp_path / "test_auth_service.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    init_db(target_engine=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _mock_claims(
    *,
    sub: str = "google-sub-1",
    email: str = "student@example.edu",
    email_verified: bool = True,
    aud: str = TEST_CLIENT_ID,
    iss: str = "https://accounts.google.com",
    name: str = "Test User",
    picture: str = "https://example.com/avatar.png",
) -> dict:
    return {
        "sub": sub,
        "email": email,
        "email_verified": email_verified,
        "aud": aud,
        "iss": iss,
        "name": name,
        "picture": picture,
    }


def test_valid_admin_google_identity_receives_admin(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    claims = _mock_claims(sub="admin-sub-1", email=ADMIN_EMAIL, name="Admin User")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "valid-admin-token")

    assert result.is_new_user is True
    assert result.user.email == ADMIN_EMAIL
    assert result.user.role == ADMIN_ROLE


def test_other_verified_google_identity_receives_user(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    claims = _mock_claims(sub="user-sub-1", email="other.student@nec.edu.in", name="Student")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "valid-user-token")

    assert result.is_new_user is True
    assert result.user.email == "other.student@nec.edu.in"
    assert result.user.role == USER_ROLE


def test_email_matching_is_case_insensitive_after_normalization(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    claims = _mock_claims(sub="admin-sub-upper", email="  2315049@NEC.EDU.IN  ")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "valid-token")

    assert result.user.email == ADMIN_EMAIL
    assert result.user.role == ADMIN_ROLE


def test_unverified_email_is_rejected(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    claims = _mock_claims(email=ADMIN_EMAIL, email_verified=False)

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        with pytest.raises(InvalidGoogleTokenError, match="not verified"):
            service.authenticate_with_google(auth_db, "unverified-token")


def test_invalid_audience_is_rejected(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    claims = _mock_claims(aud="wrong-client-id.apps.googleusercontent.com")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        with pytest.raises(InvalidGoogleTokenError, match="audience"):
            service.authenticate_with_google(auth_db, "wrong-aud-token")


def test_invalid_or_expired_token_is_rejected(auth_db: Session) -> None:
    service = AuthService(_make_settings())

    with patch(
        "app.services.auth_service.google_id_token.verify_oauth2_token",
        side_effect=ValueError("Token expired"),
    ):
        with pytest.raises(InvalidGoogleTokenError, match="Failed to verify"):
            service.authenticate_with_google(auth_db, "expired-token")


def test_user_registration_works(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    claims = _mock_claims(sub="new-sub-42", email="new.user@example.edu", name="New User")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "new-user-token")

    stored = auth_db.execute(select(User).where(User.google_sub == "new-sub-42")).scalar_one()
    assert result.is_new_user is True
    assert stored.id == result.user.id
    assert stored.full_name == "New User"
    assert stored.is_active is True


def test_existing_user_login_updates_last_login_at(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 2, 12, 30, tzinfo=timezone.utc)
    claims = _mock_claims(sub="repeat-sub", email="repeat@example.edu", name="Repeat User")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        first = service.authenticate_with_google(auth_db, "token-1", now=t1)
        second = service.authenticate_with_google(auth_db, "token-2", now=t2)

    assert first.is_new_user is True
    assert second.is_new_user is False
    assert second.user.id == first.user.id
    last_login = second.user.last_login_at
    if last_login.tzinfo is None:
        last_login = last_login.replace(tzinfo=timezone.utc)
    assert last_login == t2


def test_existing_user_role_cannot_be_overridden_by_client_data(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    # Even if an existing non-admin user row was tampered to ADMIN, backend allowlist resets it.
    user = User(
        email="regular@example.edu",
        google_sub="sub-regular",
        full_name="Regular User",
        role=ADMIN_ROLE,
        is_active=True,
    )
    auth_db.add(user)
    auth_db.commit()

    # Client-supplied "role" in claims/payload is ignored; only verified email determines role.
    claims = _mock_claims(sub="sub-regular", email="regular@example.edu")
    claims["role"] = ADMIN_ROLE

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "token")

    assert result.user.role == USER_ROLE


def test_matching_unclaimed_student_can_be_linked_safely(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    student = Student(
        name="Aarav Sharma",
        email="Aarav@Example.edu",
        college="NIT",
        batch="2026",
        cgpa=8.5,
        skills="Python",
    )
    auth_db.add(student)
    auth_db.commit()
    auth_db.refresh(student)
    assert student.user_id is None

    claims = _mock_claims(sub="sub-aarav", email="aarav@example.edu", name="Aarav Sharma")
    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "token-aarav")

    auth_db.refresh(student)
    assert student.user_id == result.user.id


def test_unrelated_student_records_remain_unclaimed(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    demo_student = Student(
        name="Demo Student",
        email="demo@example.edu",
        college="NIT",
        batch="2026",
        cgpa=8.0,
        skills="SQL",
    )
    auth_db.add(demo_student)
    auth_db.commit()
    auth_db.refresh(demo_student)

    claims = _mock_claims(sub="sub-other", email="someone.else@example.edu")
    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        service.authenticate_with_google(auth_db, "token-other")

    auth_db.refresh(demo_student)
    assert demo_student.user_id is None


def test_session_token_is_stored_only_as_hash(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    claims = _mock_claims(sub="sub-session", email="session@example.edu")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "token-session")

    raw_token = result.session_bundle.raw_token
    stored = auth_db.execute(
        select(UserSession).where(UserSession.id == result.session_bundle.session.id)
    ).scalar_one()

    assert stored.session_token_hash != raw_token
    assert stored.session_token_hash == hash_session_token(raw_token)
    assert len(result.session_bundle.csrf_token) >= 32


def test_expired_and_revoked_sessions_are_rejected(auth_db: Session) -> None:
    service = AuthService(_make_settings(session_ttl_hours=2))
    t0 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    claims = _mock_claims(sub="sub-exp", email="exp@example.edu")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "token-exp", now=t0)

    raw_token = result.session_bundle.raw_token

    # Valid before expiry
    user, _ = service.validate_session(auth_db, raw_token, now=t0 + timedelta(hours=1))
    assert user.id == result.user.id

    # Rejected when expired
    with pytest.raises(InvalidSessionError, match="expired"):
        service.validate_session(auth_db, raw_token, now=t0 + timedelta(hours=3))

    # Revoked session is rejected even before expiry
    assert service.revoke_session(auth_db, raw_token, now=t0 + timedelta(minutes=30)) is True
    with pytest.raises(InvalidSessionError, match="revoked"):
        service.validate_session(auth_db, raw_token, now=t0 + timedelta(minutes=45))


def test_inactive_users_cannot_authenticate_or_use_session(auth_db: Session) -> None:
    service = AuthService(_make_settings())
    claims = _mock_claims(sub="sub-inactive", email="inactive@example.edu")

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        result = service.authenticate_with_google(auth_db, "token-active")

    # Deactivate user
    result.user.is_active = False
    auth_db.commit()

    with pytest.raises(InactiveUserError):
        service.validate_session(auth_db, result.session_bundle.raw_token)

    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        with pytest.raises(InactiveUserError):
            service.authenticate_with_google(auth_db, "token-inactive")
