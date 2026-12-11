"""Automated tests for Milestone 3: deterministic eligibility, Gemini planning, and agent workflows."""

import json
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.agent import get_agent_gemini_service
from app.core.config import Settings
from app.database.session import Base, get_db
from app.models.models import (
    AgentExecution,
    Application,
    Approval,
    PreparationTask,
    Recruitment,
    Student,
)
from app.services.gemini_service import (
    GeminiInvalidResponseError,
    GeminiService,
    GeminiTimeoutError,
)
from main import app
from tests.auth_test_helpers import create_user_and_authenticate


@pytest.fixture()
def isolated_db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provide an isolated SQLite test database session without touching dev DB."""
    db_path = tmp_path / "test_agent.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()

    def _override_get_db() -> Generator[Session, None, None]:
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _create_student(
    session: Session,
    *,
    name: str = "Aarav Sharma",
    email: str = "aarav@college.edu",
    batch: str = "2026",
    cgpa: float = 8.5,
    skills: str = "Python, FastAPI, SQL",
) -> Student:
    student = Student(
        name=name,
        email=email,
        college="NIT Trichy",
        batch=batch,
        cgpa=cgpa,
        skills=skills,
    )
    session.add(student)
    session.commit()
    session.refresh(student)
    return student


def _create_recruitment(
    session: Session,
    *,
    company_name: str = "Acme Tech",
    role: str = "Backend Engineer",
    eligible_batch: str | None = "2026",
    minimum_cgpa: float | None = 7.5,
    required_skills: list[str] | None = None,
    days_until_deadline: int | None = 10,
) -> Recruitment:
    deadline = (
        datetime.now(timezone.utc) + timedelta(days=days_until_deadline)
        if days_until_deadline is not None
        else None
    )
    recruitment = Recruitment(
        company_name=company_name,
        role=role,
        eligible_batch=eligible_batch,
        minimum_cgpa=minimum_cgpa,
        required_skills=json.dumps(
            required_skills if required_skills is not None else ["Python", "SQL", "Docker"]
        ),
        location="Bengaluru",
        application_deadline=deadline,
        source_filename="acme.pdf",
    )
    session.add(recruitment)
    session.commit()
    session.refresh(recruitment)
    return recruitment


def _mock_plan_payload() -> dict:
    return {
        "summary": "Focus on SQL optimization and Docker fundamentals before the assessment.",
        "focus_areas": ["SQL", "Docker", "System Design"],
        "tasks": [
            {
                "title": "Practice SQL Joins & Indexing",
                "description": "Solve 15 medium SQL queries.",
                "days_before_deadline": 5,
            },
            {
                "title": "Containerize a FastAPI App with Docker",
                "description": "Write a Dockerfile and docker-compose setup.",
                "days_before_deadline": 2,
            },
        ],
    }


def test_eligible_student_generates_plan_tasks_approval_and_execution(
    isolated_db_session: Session,
) -> None:
    """Eligible student triggers mocked Gemini plan, task creation, approval, and execution log."""
    student = _create_student(isolated_db_session)
    recruitment = _create_recruitment(isolated_db_session)
    mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(
        mock_gemini,
        "generate_preparation_plan",
        return_value=_mock_plan_payload(),
    ) as mock_gen:
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            resp = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["duplicate_prevented"] is False
    assert body["eligibility"]["is_eligible"] is True
    assert body["eligibility"]["status"] == "eligible"
    assert "Python" in body["eligibility"]["matched_skills"]
    assert "Docker" in body["eligibility"]["missing_skills"]
    assert len(body["created_tasks"]) == 2
    assert body["created_tasks"][0]["title"] == "Practice SQL Joins & Indexing"
    assert body["created_tasks"][0]["due_date"] is not None
    assert body["approval"] is not None
    assert body["approval"]["status"] == "pending"
    assert body["execution"]["status"] == "completed"
    mock_gen.assert_called_once()

    # Verify DB persistence
    tasks = isolated_db_session.execute(select(PreparationTask)).scalars().all()
    assert len(tasks) == 2
    app_row = isolated_db_session.execute(select(Application)).scalar_one()
    assert app_row.eligibility_status == "eligible"
    assert app_row.status == "pending"


def test_ineligible_batch_skips_gemini_and_tasks(isolated_db_session: Session) -> None:
    """Ineligible batch returns ineligible with reason and does not call Gemini or create tasks."""
    student = _create_student(isolated_db_session, batch="2025")
    recruitment = _create_recruitment(isolated_db_session, eligible_batch="2026")
    mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(mock_gemini, "generate_preparation_plan") as mock_gen:
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            resp = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["eligibility"]["is_eligible"] is False
    assert any("batch" in r.lower() for r in body["eligibility"]["reasons"])
    assert body["created_tasks"] == []
    assert body["approval"] is None
    mock_gen.assert_not_called()


def test_insufficient_cgpa_rejected_deterministically(isolated_db_session: Session) -> None:
    """Student below minimum CGPA is marked ineligible without calling Gemini."""
    student = _create_student(isolated_db_session, cgpa=6.8)
    recruitment = _create_recruitment(isolated_db_session, minimum_cgpa=7.5)
    mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(mock_gemini, "generate_preparation_plan") as mock_gen:
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            resp = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["eligibility"]["is_eligible"] is False
    assert any("cgpa" in r.lower() for r in body["eligibility"]["reasons"])
    mock_gen.assert_not_called()


def test_missing_student_and_recruitment_information_reported(
    isolated_db_session: Session,
) -> None:
    """Missing student skills and missing recruitment criteria are surfaced clearly."""
    student = _create_student(isolated_db_session, skills="")
    recruitment = _create_recruitment(
        isolated_db_session,
        eligible_batch=None,
        minimum_cgpa=None,
        required_skills=[],
    )
    mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(
        mock_gemini,
        "generate_preparation_plan",
        return_value=_mock_plan_payload(),
    ):
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            resp = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert resp.status_code == 200
    eligibility = resp.json()["eligibility"]
    assert eligibility["is_eligible"] is True
    assert len(eligibility["missing_recruitment_info"]) >= 3


def test_missing_student_skills_with_required_skills_flagged(
    isolated_db_session: Session,
) -> None:
    """When recruitment requires skills and student skills are empty, missing_student_info is reported."""
    student = _create_student(isolated_db_session, skills="")
    recruitment = _create_recruitment(isolated_db_session, required_skills=["Python", "SQL"])
    mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(
        mock_gemini,
        "generate_preparation_plan",
        return_value=_mock_plan_payload(),
    ):
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            resp = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert resp.status_code == 200
    eligibility = resp.json()["eligibility"]
    assert any("skills" in m.lower() for m in eligibility["missing_student_info"])
    assert eligibility["missing_skills"] == ["Python", "SQL"]


def test_duplicate_execution_prevents_duplicate_tasks(isolated_db_session: Session) -> None:
    """Retrying the workflow for the same student and recruitment does not duplicate tasks."""
    student = _create_student(isolated_db_session)
    recruitment = _create_recruitment(isolated_db_session)
    mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(
        mock_gemini,
        "generate_preparation_plan",
        return_value=_mock_plan_payload(),
    ) as mock_gen:
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            first = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )
            second = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["duplicate_prevented"] is False
    assert second.json()["duplicate_prevented"] is True
    assert len(second.json()["created_tasks"]) == 2
    mock_gen.assert_called_once()

    tasks = isolated_db_session.execute(select(PreparationTask)).scalars().all()
    assert len(tasks) == 2
    executions = isolated_db_session.execute(select(AgentExecution)).scalars().all()
    assert len(executions) == 2


def test_invalid_gemini_plan_and_timeout_logged_as_failed(
    isolated_db_session: Session,
) -> None:
    """Invalid Gemini plan JSON and timeouts return proper HTTP errors and log failed executions."""
    student = _create_student(isolated_db_session)
    recruitment = _create_recruitment(isolated_db_session)
    mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))

    # 1. Invalid plan schema (empty tasks list)
    with patch.object(
        mock_gemini,
        "generate_preparation_plan",
        return_value={"summary": "Test", "focus_areas": [], "tasks": []},
    ):
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            invalid_resp = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert invalid_resp.status_code == 422

    # 2. Gemini timeout
    with patch.object(
        mock_gemini,
        "generate_preparation_plan",
        side_effect=GeminiTimeoutError(),
    ):
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            timeout_resp = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert timeout_resp.status_code == 504

    # 3. Gemini malformed response
    with patch.object(
        mock_gemini,
        "generate_preparation_plan",
        side_effect=GeminiInvalidResponseError(),
    ):
        app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
        with TestClient(app) as client:
            create_user_and_authenticate(client, isolated_db_session, email=student.email, student=student)
            bad_json_resp = client.post(
                "/api/agent/run",
                json={"student_id": student.id, "recruitment_id": recruitment.id},
            )

    assert bad_json_resp.status_code == 502

    executions = isolated_db_session.execute(select(AgentExecution)).scalars().all()
    assert len(executions) == 3
    assert all(e.status == "failed" for e in executions)
    assert isolated_db_session.execute(select(PreparationTask)).scalars().all() == []


def test_agent_api_not_found_and_supporting_endpoints(isolated_db_session: Session) -> None:
    """Verify 404 handling, student CRUD, task status updates, approvals, and dashboard summary."""
    with TestClient(app) as client:
        create_user_and_authenticate(client, isolated_db_session, email="diya@college.edu")
        # Missing student/recruitment
        missing_resp = client.post(
            "/api/agent/run",
            json={"student_id": 999, "recruitment_id": 999},
        )
        assert missing_resp.status_code == 404

        # Create student via API
        student_resp = client.post(
            "/api/students",
            json={
                "name": "Diya Nair",
                "email": "diya@college.edu",
                "college": "IIIT Hyderabad",
                "batch": "2026",
                "cgpa": 9.1,
                "skills": "Python, SQL",
            },
        )
        assert student_resp.status_code == 201
        student_id = student_resp.json()["id"]

        recruitment = _create_recruitment(isolated_db_session)
        mock_gemini = GeminiService(Settings(gemini_api_key="test-key"))

        with patch.object(
            mock_gemini,
            "generate_preparation_plan",
            return_value=_mock_plan_payload(),
        ):
            app.dependency_overrides[get_agent_gemini_service] = lambda: mock_gemini
            run_resp = client.post(
                "/api/agent/run",
                json={"student_id": student_id, "recruitment_id": recruitment.id},
            )
        assert run_resp.status_code == 200
        task_id = run_resp.json()["created_tasks"][0]["id"]
        approval_id = run_resp.json()["approval"]["id"]

        # Update task status
        patch_resp = client.patch(f"/api/tasks/{task_id}", json={"status": "completed"})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["status"] == "completed"

        # Decide approval
        decide_resp = client.post(
            f"/api/agent/approvals/{approval_id}/decision",
            json={"status": "approved"},
        )
        assert decide_resp.status_code == 200
        assert decide_resp.json()["status"] == "approved"

        # Dashboard summary
        summary_resp = client.get("/api/dashboard/summary")
        assert summary_resp.status_code == 200
        summary = summary_resp.json()
        assert summary["total_opportunities"] == 1
        assert summary["eligible_opportunities"] == 1
        assert summary["pending_preparation_tasks"] == 1
        assert len(summary["recent_executions"]) == 1

        # Executions & Approvals listing
        assert len(client.get("/api/agent/executions").json()) == 1
        assert len(client.get("/api/agent/approvals").json()) == 1
