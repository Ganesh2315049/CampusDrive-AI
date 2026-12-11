"""Comprehensive RBAC, ownership, IDOR, CSRF, and Calendar isolation tests (Milestone 6 Stage 3)."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pymupdf
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.recruitments import get_gemini_service
from app.core.config import Settings, get_settings
from app.database.session import Base, get_db, init_db
from app.models import (
    AgentExecution,
    Application,
    Approval,
    CalendarEventProposal,
    GoogleOAuthToken,
    PreparationTask,
    Recruitment,
    Student,
)
from app.services.gemini_service import GeminiService
from app.services.google_oauth_service import GoogleOAuthService
from main import app
from tests.auth_test_helpers import authenticate_as_admin, create_user_and_authenticate


def _test_settings() -> Settings:
    return Settings(
        google_client_id="test-client-id.apps.googleusercontent.com",
        google_client_secret="test-client-secret",
        google_redirect_uri="http://localhost:8000/api/calendar/auth/callback",
        token_encryption_key=Fernet.generate_key().decode("utf-8"),
        oauth_state_secret="test-hmac-secret",
        frontend_base_url="http://localhost:5173",
        cors_origins="http://localhost:5173",
        admin_email="2315049@nec.edu.in",
    )


def _make_pdf_bytes(text: str = "Acme Corp hiring Backend Engineer") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture()
def rbac_env(tmp_path: Path) -> Generator[dict, None, None]:
    db_path = tmp_path / "test_rbac_integration.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    init_db(target_engine=engine)
    db = TestingSessionLocal()
    settings = _test_settings()

    student_a = Student(
        name="Alice",
        email="alice@example.edu",
        college="NIT",
        batch="2026",
        cgpa=8.6,
        skills="Python, SQL",
    )
    student_b = Student(
        name="Bob",
        email="bob@example.edu",
        college="BITS",
        batch="2026",
        cgpa=8.9,
        skills="Java, Go",
    )
    unclaimed_student = Student(
        name="Demo Unclaimed",
        email="demo@example.edu",
        college="IIT",
        batch="2026",
        cgpa=9.0,
        skills="Rust",
    )
    recruitment = Recruitment(
        company_name="Acme Tech",
        role="Backend Engineer",
        eligible_batch="2026",
        minimum_cgpa=7.5,
        required_skills='["Python"]',
        application_deadline=datetime.now(timezone.utc) + timedelta(days=5),
    )
    db.add_all([student_a, student_b, unclaimed_student, recruitment])
    db.commit()
    for obj in (student_a, student_b, unclaimed_student, recruitment):
        db.refresh(obj)

    task_a = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student_a.id,
        title="Alice Task",
        due_date=datetime.now(timezone.utc) + timedelta(days=3),
        status="pending",
    )
    task_b = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student_b.id,
        title="Bob Task",
        due_date=datetime.now(timezone.utc) + timedelta(days=3),
        status="pending",
    )
    exec_a = AgentExecution(
        student_id=student_a.id,
        task_name="recruitment_eligibility_and_prep",
        status="completed",
        input_summary="alice",
        output_summary="ok",
    )
    exec_b = AgentExecution(
        student_id=student_b.id,
        task_name="recruitment_eligibility_and_prep",
        status="completed",
        input_summary="bob",
        output_summary="ok",
    )
    app_a = Application(
        student_id=student_a.id,
        recruitment_id=recruitment.id,
        eligibility_status="eligible",
    )
    app_b = Application(
        student_id=student_b.id,
        recruitment_id=recruitment.id,
        eligibility_status="eligible",
    )
    approval_a = Approval(
        student_id=student_a.id,
        action_type="application_submission_approval",
        action_description="Alice approval",
        status="pending",
    )
    approval_b = Approval(
        student_id=student_b.id,
        action_type="application_submission_approval",
        action_description="Bob approval",
        status="pending",
    )
    db.add_all([task_a, task_b, exec_a, exec_b, app_a, app_b, approval_a, approval_b])
    db.flush()

    proposal_b = CalendarEventProposal(
        student_id=student_b.id,
        preparation_task_id=task_b.id,
        approval_id=approval_b.id,
        deterministic_event_id="cdai-bob-prop-1",
        summary="Study: Bob Task",
        description="Private",
        start_time=datetime.now(timezone.utc) + timedelta(days=1),
        end_time=datetime.now(timezone.utc) + timedelta(days=1, hours=1),
        timezone="UTC",
        status="pending_approval",
    )
    oauth = GoogleOAuthService(settings)
    token_b = GoogleOAuthToken(
        student_id=student_b.id,
        google_email="bob@gmail.com",
        access_token_encrypted=oauth.encrypt_token("bob-secret-access-token"),
        refresh_token_encrypted=oauth.encrypt_token("bob-secret-refresh-token"),
        token_expiry=datetime.now(timezone.utc) + timedelta(hours=1),
        scopes="https://www.googleapis.com/auth/calendar.events",
    )
    db.add_all([proposal_b, token_b])
    db.commit()
    for obj in (task_a, task_b, exec_a, exec_b, approval_a, approval_b, proposal_b):
        db.refresh(obj)

    def _override_db() -> Generator[Session, None, None]:
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        yield {
            "db": db,
            "settings": settings,
            "student_a": student_a,
            "student_b": student_b,
            "unclaimed_student": unclaimed_student,
            "recruitment": recruitment,
            "task_a": task_a,
            "task_b": task_b,
            "exec_a": exec_a,
            "exec_b": exec_b,
            "approval_a": approval_a,
            "approval_b": approval_b,
            "proposal_b": proposal_b,
        }
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_unauthenticated_access_rejected_across_protected_endpoints(rbac_env: dict) -> None:
    student_a = rbac_env["student_a"]
    rec = rbac_env["recruitment"]
    task_a = rbac_env["task_a"]
    approval_a = rbac_env["approval_a"]

    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/students").status_code == 401
        assert client.get(f"/api/students/{student_a.id}").status_code == 401
        assert client.get("/api/recruitments").status_code == 401
        assert client.get(f"/api/recruitments/{rec.id}").status_code == 401
        assert client.get("/api/tasks").status_code == 401
        assert client.patch(f"/api/tasks/{task_a.id}", json={"status": "completed"}).status_code == 401
        assert client.get("/api/agent/executions").status_code == 401
        assert client.get("/api/agent/approvals").status_code == 401
        assert (
            client.post(
                f"/api/agent/approvals/{approval_a.id}/decision",
                json={"status": "approved"},
            ).status_code
            == 401
        )
        assert client.get("/api/dashboard/summary").status_code == 401
        assert (
            client.get("/api/priority/recommendations", params={"student_id": student_a.id}).status_code
            == 401
        )
        assert (
            client.get("/api/calendar/status", params={"student_id": student_a.id}).status_code
            == 401
        )
        assert client.get("/api/admin/overview").status_code == 401
        assert client.get("/api/admin/users").status_code == 401


def test_user_student_isolation_and_single_profile_limit(rbac_env: dict) -> None:
    db = rbac_env["db"]
    settings = rbac_env["settings"]
    student_a = rbac_env["student_a"]
    student_b = rbac_env["student_b"]
    unclaimed = rbac_env["unclaimed_student"]

    with TestClient(app) as client:
        create_user_and_authenticate(
            client, db, email=student_a.email, student=student_a, settings=settings
        )

        # Sees only own student
        students_resp = client.get("/api/students")
        assert students_resp.status_code == 200
        assert [s["id"] for s in students_resp.json()] == [student_a.id]

        # Can read/update own student
        assert client.get(f"/api/students/{student_a.id}").status_code == 200
        assert (
            client.put(f"/api/students/{student_a.id}", json={"skills": "Python, FastAPI"}).status_code
            == 200
        )

        # Cannot read or update another student or unclaimed student
        assert client.get(f"/api/students/{student_b.id}").status_code == 403
        assert client.put(f"/api/students/{student_b.id}", json={"cgpa": 5.0}).status_code == 403
        assert client.get(f"/api/students/{unclaimed.id}").status_code == 403

        # Cannot create a second student profile
        dup_resp = client.post(
            "/api/students",
            json={
                "name": "Second",
                "email": "second@example.edu",
                "college": "NIT",
                "batch": "2026",
                "cgpa": 8.0,
                "skills": "C++",
            },
        )
        assert dup_resp.status_code == 409


def test_unlinked_user_cannot_fallback_to_first_or_unclaimed_student(rbac_env: dict) -> None:
    db = rbac_env["db"]
    settings = rbac_env["settings"]
    student_a = rbac_env["student_a"]

    with TestClient(app) as client:
        create_user_and_authenticate(
            client, db, email="newcomer@example.edu", student=None, settings=settings
        )

        assert client.get("/api/students").json() == []
        assert client.get("/api/tasks").json() == []
        assert client.get("/api/agent/executions").json() == []
        assert client.get("/api/agent/approvals").json() == []
        assert client.get(f"/api/students/{student_a.id}").status_code == 403
        assert (
            client.get("/api/priority/recommendations", params={"student_id": student_a.id}).status_code
            == 403
        )
        summary = client.get("/api/dashboard/summary").json()
        assert summary["eligible_opportunities"] == 0
        assert summary["pending_preparation_tasks"] == 0
        assert summary["recent_executions"] == []


def test_recruitment_rbac_user_read_only_and_admin_upload(rbac_env: dict) -> None:
    db = rbac_env["db"]
    settings = rbac_env["settings"]
    student_a = rbac_env["student_a"]
    rec = rbac_env["recruitment"]
    pdf_bytes = _make_pdf_bytes()

    with TestClient(app) as client:
        create_user_and_authenticate(
            client, db, email=student_a.email, student=student_a, settings=settings
        )
        assert client.get("/api/recruitments").status_code == 200
        assert client.get(f"/api/recruitments/{rec.id}").status_code == 200
        upload_forbidden = client.post(
            "/api/recruitments/upload",
            files={"file": ("drive.pdf", pdf_bytes, "application/pdf")},
        )
        assert upload_forbidden.status_code == 403

    mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))
    with patch.object(
        mock_gemini,
        "extract_recruitment_details",
        return_value={
            "company_name": "Nova AI",
            "role": "ML Intern",
            "eligible_batch": "2026",
            "minimum_cgpa": 7.0,
            "required_skills": ["Python"],
        },
    ):
        app.dependency_overrides[get_gemini_service] = lambda: mock_gemini
        with TestClient(app) as admin_client:
            authenticate_as_admin(admin_client, db, settings=settings)
            upload_ok = admin_client.post(
                "/api/recruitments/upload",
                files={"file": ("nova.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload_ok.status_code == 201
            assert upload_ok.json()["company_name"] == "Nova AI"


def test_tasks_agent_approvals_and_priority_idor_protection(rbac_env: dict) -> None:
    db = rbac_env["db"]
    settings = rbac_env["settings"]
    student_a = rbac_env["student_a"]
    student_b = rbac_env["student_b"]
    rec = rbac_env["recruitment"]
    task_a = rbac_env["task_a"]
    task_b = rbac_env["task_b"]
    exec_a = rbac_env["exec_a"]
    approval_a = rbac_env["approval_a"]
    approval_b = rbac_env["approval_b"]

    with TestClient(app) as client:
        create_user_and_authenticate(
            client, db, email=student_a.email, student=student_a, settings=settings
        )

        # Tasks scoped to Alice
        tasks = client.get("/api/tasks").json()
        assert [t["id"] for t in tasks] == [task_a.id]
        assert client.get("/api/tasks", params={"student_id": student_b.id}).status_code == 403
        assert client.patch(f"/api/tasks/{task_b.id}", json={"status": "completed"}).status_code == 403

        # Agent executions & approvals scoped to Alice
        execs = client.get("/api/agent/executions").json()
        assert [e["id"] for e in execs] == [exec_a.id]
        approvals = client.get("/api/agent/approvals").json()
        assert [a["id"] for a in approvals] == [approval_a.id]

        assert (
            client.post(
                "/api/agent/run",
                json={"student_id": student_b.id, "recruitment_id": rec.id},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/agent/approvals/{approval_b.id}/decision",
                json={"status": "approved"},
            ).status_code
            == 403
        )

        # Priority scoped to Alice
        assert (
            client.get("/api/priority/recommendations", params={"student_id": student_a.id}).status_code
            == 200
        )
        assert (
            client.get("/api/priority/recommendations", params={"student_id": student_b.id}).status_code
            == 403
        )


def test_admin_endpoints_and_campus_wide_visibility(rbac_env: dict) -> None:
    db = rbac_env["db"]
    settings = rbac_env["settings"]
    student_a = rbac_env["student_a"]

    # USER cannot access admin endpoints
    with TestClient(app) as user_client:
        create_user_and_authenticate(
            user_client, db, email=student_a.email, student=student_a, settings=settings
        )
        assert user_client.get("/api/admin/overview").status_code == 403
        assert user_client.get("/api/admin/users").status_code == 403

    # ADMIN can access admin endpoints for aggregates, but /api/students stays owner-scoped
    with TestClient(app) as admin_client:
        authenticate_as_admin(admin_client, db, settings=settings)
        assert admin_client.get("/api/students").json() == []

        overview_resp = admin_client.get("/api/admin/overview")
        assert overview_resp.status_code == 200
        overview = overview_resp.json()
        assert overview["total_students"] == 3
        assert overview["total_recruitments"] == 1
        assert overview["total_applications"] == 2

        users_resp = admin_client.get("/api/admin/users")
        assert users_resp.status_code == 200
        users_body = users_resp.json()
        assert users_body["total"] == 2
        assert "session_token_hash" not in users_resp.text
        assert "bob-secret-access-token" not in users_resp.text


def test_calendar_isolation_blocks_other_users_and_even_admin(rbac_env: dict) -> None:
    db = rbac_env["db"]
    settings = rbac_env["settings"]
    student_a = rbac_env["student_a"]
    student_b = rbac_env["student_b"]
    proposal_b = rbac_env["proposal_b"]

    # Both USER A and ADMIN must be blocked from Student B's Calendar tokens and proposals
    for is_admin in (False, True):
        with TestClient(app) as client:
            if is_admin:
                authenticate_as_admin(client, db, settings=settings)
            else:
                create_user_and_authenticate(
                    client,
                    db,
                    email=student_a.email,
                    student=student_a,
                    google_sub="sub-alice-cal",
                    settings=settings,
                )

            assert client.get("/api/calendar/status", params={"student_id": student_b.id}).status_code == 403
            assert client.get("/api/calendar/auth/url", params={"student_id": student_b.id}).status_code == 403
            assert (
                client.post("/api/calendar/auth/disconnect", params={"student_id": student_b.id}).status_code
                == 403
            )
            assert (
                client.get("/api/calendar/availability", params={"student_id": student_b.id}).status_code
                == 403
            )
            assert client.post("/api/calendar/propose", json={"student_id": student_b.id}).status_code == 403
            assert (
                client.get("/api/calendar/proposals", params={"student_id": student_b.id}).status_code
                == 403
            )
            assert (
                client.get(
                    f"/api/calendar/proposals/{proposal_b.id}",
                    params={"student_id": student_b.id},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    f"/api/calendar/proposals/{proposal_b.id}/approve",
                    json={"student_id": student_b.id},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    f"/api/calendar/proposals/{proposal_b.id}/reject",
                    json={"student_id": student_b.id},
                ).status_code
                == 403
            )


def test_csrf_required_on_state_changing_authenticated_routes(rbac_env: dict) -> None:
    db = rbac_env["db"]
    settings = rbac_env["settings"]
    student_a = rbac_env["student_a"]
    task_a = rbac_env["task_a"]
    approval_a = rbac_env["approval_a"]

    with TestClient(app) as client:
        create_user_and_authenticate(
            client, db, email=student_a.email, student=student_a, settings=settings
        )
        # Remove X-CSRF-Token header to verify CSRF enforcement across state-changing endpoints
        client.headers.pop("X-CSRF-Token", None)

        assert client.patch(f"/api/tasks/{task_a.id}", json={"status": "completed"}).status_code == 403
        assert (
            client.post(
                f"/api/agent/approvals/{approval_a.id}/decision",
                json={"status": "approved"},
            ).status_code
            == 403
        )
        assert client.post("/api/calendar/propose", json={"student_id": student_a.id}).status_code == 403


def test_priority_recommendations_strict_owner_only_for_user_and_admin(rbac_env: dict) -> None:
    db = rbac_env["db"]
    settings = rbac_env["settings"]
    student_a = rbac_env["student_a"]
    student_b = rbac_env["student_b"]

    # 1. USER can retrieve own recommendations, 2. USER cannot retrieve another student's
    with TestClient(app) as user_client:
        create_user_and_authenticate(
            user_client, db, email=student_a.email, student=student_a, settings=settings
        )
        assert (
            user_client.get("/api/priority/recommendations", params={"student_id": student_a.id}).status_code
            == 200
        )
        assert (
            user_client.get("/api/priority/recommendations", params={"student_id": student_b.id}).status_code
            == 403
        )

    # 5a. Unlinked USER cannot access arbitrary student recommendations
    with TestClient(app) as unlinked_user_client:
        create_user_and_authenticate(
            unlinked_user_client, db, email="unlinked@example.edu", student=None, settings=settings
        )
        assert (
            unlinked_user_client.get(
                "/api/priority/recommendations", params={"student_id": student_a.id}
            ).status_code
            == 403
        )

    # 3 & 5b. Unlinked ADMIN cannot retrieve arbitrary student recommendations
    with TestClient(app) as admin_client:
        admin_user = authenticate_as_admin(admin_client, db, settings=settings)
        assert (
            admin_client.get("/api/priority/recommendations", params={"student_id": student_a.id}).status_code
            == 403
        )
        assert (
            admin_client.get("/api/priority/recommendations", params={"student_id": student_b.id}).status_code
            == 403
        )

        # 4. ADMIN CAN retrieve their own linked student's recommendations, still not another's
        admin_student = Student(
            user_id=admin_user.id,
            name="Admin Student",
            email=admin_user.email,
            college="NEC",
            batch="2026",
            cgpa=9.0,
            skills="Python",
        )
        db.add(admin_student)
        db.commit()
        db.refresh(admin_student)

        own_resp = admin_client.get(
            "/api/priority/recommendations", params={"student_id": admin_student.id}
        )
        assert own_resp.status_code == 200
        assert own_resp.json()["student_id"] == admin_student.id
        assert (
            admin_client.get("/api/priority/recommendations", params={"student_id": student_a.id}).status_code
            == 403
        )
