"""Milestone 7 backend tests: self-service student profile linking & strict ownership."""

from collections.abc import Generator
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.database.session import Base, get_db, init_db
from app.models import Student
from main import app
from tests.auth_test_helpers import authenticate_as_admin, create_user_and_authenticate

TEST_CLIENT_ID = "test-google-client-id.apps.googleusercontent.com"
FRONTEND_ORIGIN = "http://localhost:5173"


def _test_settings() -> Settings:
    return Settings(
        google_client_id=TEST_CLIENT_ID,
        admin_email="2315049@nec.edu.in",
        frontend_base_url=FRONTEND_ORIGIN,
        cors_origins=FRONTEND_ORIGIN,
    )


@pytest.fixture()
def m7_env(tmp_path: Path) -> Generator[tuple[Session, Settings], None, None]:
    db_path = tmp_path / "test_milestone7.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    init_db(target_engine=engine)
    db = TestingSessionLocal()
    settings = _test_settings()

    def _override_db() -> Generator[Session, None, None]:
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        yield db, settings
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_unlinked_user_404_then_create_retrieve_update_and_duplicate_409(m7_env) -> None:
    db, settings = m7_env

    with TestClient(app) as client:
        user = create_user_and_authenticate(
            client, db, email="priya@example.edu", full_name="Priya", settings=settings
        )

        # Unlinked USER receives 404 from GET/PUT /api/students/me and [] from GET /api/students
        assert client.get("/api/students/me").status_code == 404
        assert client.put("/api/students/me", json={"cgpa": 8.9}).status_code == 404
        assert client.get("/api/students").json() == []

        # Create profile via POST /api/students/me (attempting to pass user_id=999 is ignored)
        create_resp = client.post(
            "/api/students/me",
            json={
                "user_id": 999,
                "name": "Priya Verma",
                "email": "  PRIYA@Example.EDU  ",
                "college": "NIT",
                "batch": "2026",
                "cgpa": 8.7,
                "skills": "Python, SQL",
                "timezone": "Asia/Kolkata",
            },
        )
        assert create_resp.status_code == 201
        created = create_resp.json()
        assert created["email"] == "priya@example.edu"

        # Verify DB ownership is strictly current_user.id
        db_student = db.get(Student, created["id"])
        assert db_student is not None
        assert db_student.user_id == user.id

        # GET /api/students/me & GET /api/students return only own profile
        me_resp = client.get("/api/students/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["id"] == created["id"]
        assert [s["id"] for s in client.get("/api/students").json()] == [created["id"]]

        # PUT /api/students/me updates own profile and preserves user_id
        update_resp = client.put(
            "/api/students/me",
            json={"user_id": 999, "cgpa": 9.1, "skills": "Python, FastAPI"},
        )
        assert update_resp.status_code == 200
        assert update_resp.json()["cgpa"] == 9.1
        db.refresh(db_student)
        assert db_student.user_id == user.id

        # Duplicate profile creation returns 409
        dup_resp = client.post(
            "/api/students/me",
            json={
                "name": "Priya Duplicate",
                "email": "priya2@example.edu",
                "college": "NIT",
                "batch": "2026",
                "cgpa": 8.0,
                "skills": "Java",
            },
        )
        assert dup_resp.status_code == 409


def test_user_and_admin_cannot_access_or_modify_other_private_student_profiles(m7_env) -> None:
    db, settings = m7_env
    other_student = Student(
        name="Bob",
        email="bob@example.edu",
        college="BITS",
        batch="2026",
        cgpa=8.5,
        skills="Go",
    )
    db.add(other_student)
    db.commit()
    db.refresh(other_student)

    # Another USER cannot read/update Bob's profile or register with Bob's email (case-insensitive)
    with TestClient(app) as user_client:
        create_user_and_authenticate(
            user_client, db, email="alice@example.edu", settings=settings
        )
        assert user_client.get(f"/api/students/{other_student.id}").status_code == 403
        assert user_client.put(f"/api/students/{other_student.id}", json={"cgpa": 5.0}).status_code == 403

        email_conflict = user_client.post(
            "/api/students/me",
            json={
                "name": "Alice",
                "email": "BOB@EXAMPLE.EDU",
                "college": "NIT",
                "batch": "2026",
                "cgpa": 8.0,
                "skills": "Python",
            },
        )
        assert email_conflict.status_code == 409

    # ADMIN cannot read or update Bob's private student profile either
    with TestClient(app) as admin_client:
        authenticate_as_admin(admin_client, db, settings=settings)
        assert admin_client.get("/api/students").json() == []
        assert admin_client.get(f"/api/students/{other_student.id}").status_code == 403
        assert (
            admin_client.put(f"/api/students/{other_student.id}", json={"cgpa": 4.0}).status_code
            == 403
        )
        # ADMIN still sees aggregate count via /api/admin/overview
        overview = admin_client.get("/api/admin/overview")
        assert overview.status_code == 200
        assert overview.json()["total_students"] == 1


def test_password_auth_cannot_claim_unclaimed_student_but_google_verified_can(m7_env) -> None:
    db, _ = m7_env
    unclaimed = Student(
        name="Demo Student",
        email="demo@example.edu",
        college="IIT",
        batch="2026",
        cgpa=9.0,
        skills="Python",
    )
    db.add(unclaimed)
    db.commit()
    db.refresh(unclaimed)

    with TestClient(app) as client:
        # Unverified password registration with matching email MUST NOT claim unclaimed Student
        reg_resp = client.post(
            "/api/auth/register",
            json={
                "full_name": "Attacker",
                "email": "demo@example.edu",
                "password": "StrongPassword123",
            },
            headers={"Origin": FRONTEND_ORIGIN},
        )
        assert reg_resp.status_code == 201
        assert reg_resp.json()["user"]["student"] is None
        db.refresh(unclaimed)
        assert unclaimed.user_id is None

        # Password login also MUST NOT claim unclaimed Student
        login_resp = client.post(
            "/api/auth/login",
            json={"email": "demo@example.edu", "password": "StrongPassword123"},
            headers={"Origin": FRONTEND_ORIGIN},
        )
        assert login_resp.status_code == 200
        assert login_resp.json()["user"]["student"] is None
        db.refresh(unclaimed)
        assert unclaimed.user_id is None

        # Verified Google Sign-In with matching email links the unclaimed Student safely
        google_claims = {
            "sub": "google-sub-demo",
            "email": "demo@example.edu",
            "email_verified": True,
            "aud": TEST_CLIENT_ID,
            "iss": "https://accounts.google.com",
            "name": "Demo Student",
        }
        with patch(
            "app.services.auth_service.google_id_token.verify_oauth2_token",
            return_value=google_claims,
        ):
            g_resp = client.post(
                "/api/auth/google",
                json={"credential": "verified-google-token"},
                headers={"Origin": FRONTEND_ORIGIN},
            )
        assert g_resp.status_code == 200
        assert g_resp.json()["user"]["student"]["id"] == unclaimed.id
        db.refresh(unclaimed)
        assert unclaimed.user_id == g_resp.json()["user"]["id"]
