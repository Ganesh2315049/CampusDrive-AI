"""API route and RBAC dependency tests for Milestone 6 Stage 2."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.security import get_current_student, require_admin
from app.database.session import Base, get_db, init_db
from app.models import Student, User, UserSession
from app.services.auth_service import ADMIN_ROLE, USER_ROLE
from main import app

TEST_CLIENT_ID = "test-google-client-id.apps.googleusercontent.com"
ADMIN_EMAIL = "2315049@nec.edu.in"
FRONTEND_ORIGIN = "http://localhost:5173"


def _test_settings() -> Settings:
    return Settings(
        google_client_id=TEST_CLIENT_ID,
        admin_email=ADMIN_EMAIL,
        session_ttl_hours=24,
        auth_cookie_name="cdai_session",
        csrf_cookie_name="cdai_csrf",
        frontend_base_url=FRONTEND_ORIGIN,
        cors_origins=FRONTEND_ORIGIN,
        app_env="development",
    )


def _mock_claims(
    *,
    sub: str = "sub-user-1",
    email: str = "student@example.edu",
    email_verified: bool = True,
    name: str = "Test Student",
) -> dict:
    return {
        "sub": sub,
        "email": email,
        "email_verified": email_verified,
        "aud": TEST_CLIENT_ID,
        "iss": "https://accounts.google.com",
        "name": name,
        "picture": "https://example.com/avatar.png",
    }


@pytest.fixture()
def auth_client(tmp_path: Path) -> Generator[tuple[TestClient, Session, Settings], None, None]:
    db_path = tmp_path / "test_auth_routes.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    init_db(target_engine=engine)
    session = TestingSessionLocal()
    settings = _test_settings()

    def _override_db() -> Generator[Session, None, None]:
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            yield client, session, settings
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _login(client: TestClient, claims: dict, origin: str = FRONTEND_ORIGIN):
    with patch("app.services.auth_service.google_id_token.verify_oauth2_token", return_value=claims):
        return client.post(
            "/api/auth/google",
            json={"credential": "mock-google-id-token", "role": ADMIN_ROLE},
            headers={"Origin": origin},
        )


def test_successful_google_login_sets_secure_cookies_and_hides_session_token(auth_client) -> None:
    client, db, settings = auth_client
    resp = _login(client, _mock_claims(sub="sub-1", email="alice@example.edu", name="Alice"))

    assert resp.status_code == 200
    body = resp.json()
    assert body["user"]["email"] == "alice@example.edu"
    assert body["user"]["role"] == USER_ROLE
    assert body["is_new_user"] is True
    assert body["csrf_token"]

    # Session cookie is HttpOnly; CSRF cookie is JS-readable; neither exposes token hash in JSON
    set_cookies = resp.headers.get_list("set-cookie")
    session_cookie_header = next(h for h in set_cookies if h.startswith(f"{settings.auth_cookie_name}="))
    csrf_cookie_header = next(h for h in set_cookies if h.startswith(f"{settings.csrf_cookie_name}="))
    assert "HttpOnly" in session_cookie_header
    assert "SameSite=lax" in session_cookie_header
    assert "HttpOnly" not in csrf_cookie_header
    assert "SameSite=lax" in csrf_cookie_header

    raw_session = client.cookies.get(settings.auth_cookie_name)
    stored_session = db.execute(select(UserSession)).scalar_one()
    response_text = resp.text
    assert raw_session not in response_text
    assert stored_session.session_token_hash not in response_text


def test_invalid_google_id_token_returns_401(auth_client) -> None:
    client, _, _ = auth_client
    with patch(
        "app.services.auth_service.google_id_token.verify_oauth2_token",
        side_effect=ValueError("bad token"),
    ):
        resp = client.post(
            "/api/auth/google",
            json={"credential": "invalid-token"},
            headers={"Origin": FRONTEND_ORIGIN},
        )
    assert resp.status_code == 401


def test_unverified_email_returns_401(auth_client) -> None:
    client, _, _ = auth_client
    resp = _login(client, _mock_claims(email=ADMIN_EMAIL, email_verified=False))
    assert resp.status_code == 401


def test_correct_admin_and_user_roles_assigned_by_backend(auth_client) -> None:
    client, _, _ = auth_client

    admin_resp = _login(client, _mock_claims(sub="sub-admin", email=ADMIN_EMAIL, name="Admin"))
    assert admin_resp.status_code == 200
    assert admin_resp.json()["user"]["role"] == ADMIN_ROLE

    user_resp = _login(client, _mock_claims(sub="sub-student", email="student@nec.edu.in", name="Student"))
    assert user_resp.status_code == 200
    assert user_resp.json()["user"]["role"] == USER_ROLE


def test_auth_me_without_session_returns_401(auth_client) -> None:
    client, _, _ = auth_client
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401


def test_auth_me_with_valid_session_returns_safe_profile_and_linked_student(auth_client) -> None:
    client, db, _ = auth_client
    student = Student(
        name="Bob",
        email="bob@example.edu",
        college="NIT",
        batch="2026",
        cgpa=8.4,
        skills="Python",
    )
    db.add(student)
    db.commit()

    login_resp = _login(client, _mock_claims(sub="sub-bob", email="bob@example.edu", name="Bob"))
    assert login_resp.status_code == 200

    me_resp = client.get("/api/auth/me")
    assert me_resp.status_code == 200
    data = me_resp.json()
    assert data["email"] == "bob@example.edu"
    assert data["role"] == USER_ROLE
    assert data["student"]["email"] == "bob@example.edu"
    assert "csrf_token" not in data
    assert "session_token_hash" not in me_resp.text


def test_expired_revoked_and_inactive_sessions_are_rejected(auth_client) -> None:
    client, db, _ = auth_client
    _login(client, _mock_claims(sub="sub-life", email="life@example.edu"))
    session_row = db.execute(select(UserSession)).scalar_one()

    # Expired
    session_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    assert client.get("/api/auth/me").status_code == 401

    # Restore expiry, mark revoked
    session_row.expires_at = datetime.now(timezone.utc) + timedelta(hours=2)
    session_row.revoked_at = datetime.now(timezone.utc)
    db.commit()
    assert client.get("/api/auth/me").status_code == 401

    # Restore session, deactivate user
    session_row.revoked_at = None
    user_row = db.get(User, session_row.user_id)
    user_row.is_active = False
    db.commit()
    assert client.get("/api/auth/me").status_code == 403


def test_logout_revokes_session_and_clears_cookies(auth_client) -> None:
    client, db, settings = auth_client
    login_resp = _login(client, _mock_claims(sub="sub-out", email="out@example.edu"))
    csrf_token = login_resp.json()["csrf_token"]

    logout_resp = client.post(
        "/api/auth/logout",
        headers={"Origin": FRONTEND_ORIGIN, "X-CSRF-Token": csrf_token},
    )
    assert logout_resp.status_code == 200

    session_row = db.execute(select(UserSession)).scalar_one()
    assert session_row.revoked_at is not None
    assert not client.cookies.get(settings.auth_cookie_name)
    assert client.get("/api/auth/me").status_code == 401


def test_logout_without_csrf_or_with_mismatched_csrf_is_rejected(auth_client) -> None:
    client, db, settings = auth_client
    login_resp = _login(client, _mock_claims(sub="sub-csrf", email="csrf@example.edu"))
    csrf_token = login_resp.json()["csrf_token"]

    # Missing X-CSRF-Token header
    no_header = client.post("/api/auth/logout", headers={"Origin": FRONTEND_ORIGIN})
    assert no_header.status_code == 403

    # Header / cookie mismatch
    mismatch = client.post(
        "/api/auth/logout",
        headers={"Origin": FRONTEND_ORIGIN, "X-CSRF-Token": "wrong-csrf-token"},
    )
    assert mismatch.status_code == 403

    # Header == cookie, but does NOT match stored session csrf_token
    session_row = db.execute(select(UserSession)).scalar_one()
    session_row.csrf_token = "different-stored-csrf-token"
    db.commit()
    stale = client.post(
        "/api/auth/logout",
        headers={"Origin": FRONTEND_ORIGIN, "X-CSRF-Token": csrf_token},
    )
    assert stale.status_code == 403
    assert client.cookies.get(settings.auth_cookie_name)


def test_invalid_origin_is_rejected(auth_client) -> None:
    client, _, _ = auth_client
    bad_login = _login(
        client,
        _mock_claims(sub="sub-orig", email="orig@example.edu"),
        origin="https://evil.example.com",
    )
    assert bad_login.status_code == 403

    login_resp = _login(client, _mock_claims(sub="sub-orig", email="orig@example.edu"))
    csrf_token = login_resp.json()["csrf_token"]
    bad_logout = client.post(
        "/api/auth/logout",
        headers={"Origin": "https://evil.example.com", "X-CSRF-Token": csrf_token},
    )
    assert bad_logout.status_code == 403


def test_rbac_dependencies_admin_and_student_isolation(tmp_path: Path) -> None:
    db_path = tmp_path / "test_rbac_deps.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    init_db(target_engine=engine)
    db = TestingSessionLocal()
    settings = _test_settings()

    probe_app = FastAPI()
    probe_app.include_router(app.router.routes[0].app.router if False else __import__("app.api.auth", fromlist=["router"]).router)

    @probe_app.get("/probe/admin")
    def admin_probe(admin: User = Depends(require_admin)):
        return {"email": admin.email, "role": admin.role}

    @probe_app.get("/probe/my-student")
    def student_probe(student: Student = Depends(get_current_student)):
        return {"student_id": student.id, "email": student.email}

    def _override_db():
        try:
            yield db
        finally:
            pass

    probe_app.dependency_overrides[get_db] = _override_db
    probe_app.dependency_overrides[get_settings] = lambda: settings

    # Seed two students: one for Alice, one for Bob
    s_alice = Student(
        name="Alice", email="alice@example.edu", college="NIT", batch="2026", cgpa=8.5, skills="Python"
    )
    s_bob = Student(
        name="Bob", email="bob@example.edu", college="NIT", batch="2026", cgpa=8.8, skills="Java"
    )
    db.add_all([s_alice, s_bob])
    db.commit()
    db.refresh(s_alice)
    db.refresh(s_bob)

    try:
        with TestClient(probe_app) as client:
            # Login as USER (Alice)
            _login(client, _mock_claims(sub="sub-a", email="alice@example.edu", name="Alice"))
            assert client.get("/probe/admin").status_code == 403
            my_student = client.get("/probe/my-student")
            assert my_student.status_code == 200
            assert my_student.json()["student_id"] == s_alice.id
            assert my_student.json()["student_id"] != s_bob.id

            # Login as ADMIN (no linked student)
            _login(client, _mock_claims(sub="sub-adm", email=ADMIN_EMAIL, name="Admin"))
            admin_res = client.get("/probe/admin")
            assert admin_res.status_code == 200
            assert admin_res.json()["role"] == ADMIN_ROLE
            # Admin cannot access Alice's or Bob's student via get_current_student
            assert client.get("/probe/my-student").status_code == 404
    finally:
        db.close()
        engine.dispose()


def test_password_register_and_login_flow(auth_client) -> None:
    client, db, settings = auth_client

    # Registering with ADMIN_EMAIL via password is forbidden (must use Google Identity)
    admin_attempt = client.post(
        "/api/auth/register",
        json={
            "full_name": "Fake Admin",
            "email": ADMIN_EMAIL,
            "password": "StrongPassword123",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert admin_attempt.status_code == 403

    # Register normal USER with password
    reg_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Priya Verma",
            "email": "priya@example.edu",
            "password": "StrongPassword123",
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert reg_data["user"]["email"] == "priya@example.edu"
    assert reg_data["user"]["role"] == USER_ROLE
    assert reg_data["is_new_user"] is True
    assert "StrongPassword123" not in reg_resp.text

    stored_user = db.execute(select(User).where(User.email == "priya@example.edu")).scalar_one()
    assert stored_user.password_hash is not None
    assert stored_user.password_hash != "StrongPassword123"

    # Logout and test password login
    csrf = reg_data["csrf_token"]
    assert (
        client.post(
            "/api/auth/logout",
            headers={"Origin": FRONTEND_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )

    bad_pw = client.post(
        "/api/auth/login",
        json={"email": "priya@example.edu", "password": "WrongPassword"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert bad_pw.status_code == 401

    good_pw = client.post(
        "/api/auth/login",
        json={"email": "priya@example.edu", "password": "StrongPassword123"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert good_pw.status_code == 200
    assert good_pw.json()["user"]["email"] == "priya@example.edu"
    assert client.cookies.get(settings.auth_cookie_name)
