"""API route tests for GET /api/priority/recommendations."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.database.session import Base, get_db
from app.models import Application, PreparationTask, Recruitment, Student
from app.schemas.priority import PriorityOverviewResponse
from main import app
from tests.auth_test_helpers import authenticate_as_admin, create_user_and_authenticate


@pytest.fixture()
def priority_route_db(tmp_path: Path) -> Generator[tuple[Session, Student, Student], None, None]:
    db_path = tmp_path / "test_priority_routes.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()

    student = Student(
        name="Aarav Sharma",
        email="aarav@example.edu",
        college="NIT",
        batch="2026",
        cgpa=8.7,
        skills="Python, SQL",
    )
    other_student = Student(
        name="Other Student",
        email="other@example.edu",
        college="BITS",
        batch="2026",
        cgpa=7.0,
        skills="Java",
    )
    session.add_all([student, other_student])
    session.commit()
    session.refresh(student)
    session.refresh(other_student)

    def _override_db() -> Generator[Session, None, None]:
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    try:
        yield session, student, other_student
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def test_missing_student_returns_404(priority_route_db) -> None:
    """Nonexistent student_id returns HTTP 404."""
    session, _, _ = priority_route_db
    with TestClient(app) as client:
        authenticate_as_admin(client, session)
        resp = client.get("/api/priority/recommendations", params={"student_id": 999999})
    assert resp.status_code == 404


def test_existing_student_with_no_recruitments_returns_empty(priority_route_db) -> None:
    """Existing student with no recruitments returns 200 with empty items and null top_recommendation."""
    session, student, _ = priority_route_db
    with TestClient(app) as client:
        create_user_and_authenticate(client, session, email=student.email, student=student)
        resp = client.get("/api/priority/recommendations", params={"student_id": student.id})
    assert resp.status_code == 200
    parsed = PriorityOverviewResponse.model_validate(resp.json())
    assert parsed.student_id == student.id
    assert parsed.top_recommendation is None
    assert parsed.items == []


def test_ranked_recommendations_ordering_and_non_actionable_exclusion(priority_route_db) -> None:
    """Verifies ranking order, top_recommendation selection, and exclusion of expired/ineligible/unknown."""
    session, student, other_student = priority_route_db
    now = datetime.now(timezone.utc)

    r_urgent = Recruitment(
        company_name="Urgent Eligible",
        role="Backend Engineer",
        application_deadline=now + timedelta(days=2),
    )
    r_later = Recruitment(
        company_name="Later Eligible",
        role="SDE",
        application_deadline=now + timedelta(days=15),
    )
    r_no_deadline = Recruitment(
        company_name="No Deadline Eligible",
        role="Platform Engineer",
        application_deadline=None,
    )
    r_unknown = Recruitment(
        company_name="Unknown Drive",
        role="Analyst",
        application_deadline=now + timedelta(days=1),
    )
    r_ineligible = Recruitment(
        company_name="Ineligible Drive",
        role="ML Engineer",
        application_deadline=now + timedelta(days=1),
    )
    r_expired = Recruitment(
        company_name="Expired Drive",
        role="DevOps",
        application_deadline=now - timedelta(days=1),
    )
    session.add_all([r_urgent, r_later, r_no_deadline, r_unknown, r_ineligible, r_expired])
    session.flush()

    session.add_all([
        Application(student_id=student.id, recruitment_id=r_urgent.id, eligibility_status="eligible"),
        Application(student_id=student.id, recruitment_id=r_later.id, eligibility_status="eligible"),
        Application(student_id=student.id, recruitment_id=r_no_deadline.id, eligibility_status="eligible"),
        Application(student_id=student.id, recruitment_id=r_ineligible.id, eligibility_status="ineligible"),
        Application(student_id=student.id, recruitment_id=r_expired.id, eligibility_status="eligible"),
        # Other student's application for r_unknown must NOT leak into student's eligibility
        Application(student_id=other_student.id, recruitment_id=r_unknown.id, eligibility_status="eligible"),
    ])

    # Tasks for student on r_urgent + other_student tasks that must NOT leak
    session.add_all([
        PreparationTask(recruitment_id=r_urgent.id, student_id=student.id, title="T1", status="pending"),
        PreparationTask(recruitment_id=r_urgent.id, student_id=student.id, title="T2", status="completed"),
        PreparationTask(recruitment_id=r_later.id, student_id=other_student.id, title="OtherTask", status="pending"),
    ])
    session.commit()

    before_rec_count = session.execute(select(func.count(Recruitment.id))).scalar_one()
    before_app_count = session.execute(select(func.count(Application.id))).scalar_one()
    before_task_count = session.execute(select(func.count(PreparationTask.id))).scalar_one()

    with TestClient(app) as client:
        create_user_and_authenticate(client, session, email=student.email, student=student)
        resp = client.get("/api/priority/recommendations", params={"student_id": student.id})

    assert resp.status_code == 200
    parsed = PriorityOverviewResponse.model_validate(resp.json())

    # Top recommendation is highest actionable opportunity
    assert parsed.top_recommendation is not None
    assert parsed.top_recommendation.company_name == "Urgent Eligible"
    assert parsed.top_recommendation.priority_category == "High"
    assert parsed.top_recommendation.total_tasks == 2
    assert parsed.top_recommendation.completed_tasks == 1
    assert parsed.top_recommendation.remaining_tasks == 1

    # Verify deterministic ordering: Urgent (84) -> Later (67) -> No Deadline (63) -> Unknown -> Ineligible -> Expired
    names = [item.company_name for item in parsed.items]
    assert names == [
        "Urgent Eligible",
        "Later Eligible",
        "No Deadline Eligible",
        "Unknown Drive",
        "Ineligible Drive",
        "Expired Drive",
    ]

    # Verify other student's Application & Task isolation
    unknown_item = next(i for i in parsed.items if i.company_name == "Unknown Drive")
    assert unknown_item.eligibility_status == "unknown"
    assert unknown_item.priority_category == "Needs Evaluation"
    assert unknown_item.is_actionable is False

    later_item = next(i for i in parsed.items if i.company_name == "Later Eligible")
    assert later_item.total_tasks == 0

    # Verify read-only: no DB records created or modified
    assert session.execute(select(func.count(Recruitment.id))).scalar_one() == before_rec_count
    assert session.execute(select(func.count(Application.id))).scalar_one() == before_app_count
    assert session.execute(select(func.count(PreparationTask.id))).scalar_one() == before_task_count


def test_no_actionable_recommendations_yields_null_top_recommendation(priority_route_db) -> None:
    """When only expired, ineligible, or unknown opportunities exist, top_recommendation is null."""
    session, student, _ = priority_route_db
    now = datetime.now(timezone.utc)

    r_unknown = Recruitment(company_name="UnknownCo", role="SDE", application_deadline=now + timedelta(days=2))
    r_ineligible = Recruitment(company_name="IneligCo", role="SDE", application_deadline=now + timedelta(days=2))
    r_expired = Recruitment(company_name="ExpCo", role="SDE", application_deadline=now - timedelta(days=2))
    session.add_all([r_unknown, r_ineligible, r_expired])
    session.flush()
    session.add_all([
        Application(student_id=student.id, recruitment_id=r_ineligible.id, eligibility_status="ineligible"),
        Application(student_id=student.id, recruitment_id=r_expired.id, eligibility_status="eligible"),
    ])
    session.commit()

    with TestClient(app) as client:
        create_user_and_authenticate(client, session, email=student.email, student=student)
        resp = client.get("/api/priority/recommendations", params={"student_id": student.id})

    assert resp.status_code == 200
    parsed = PriorityOverviewResponse.model_validate(resp.json())
    assert parsed.top_recommendation is None
    assert len(parsed.items) == 3
    assert all(not item.is_actionable for item in parsed.items)


def test_existing_routes_remain_registered() -> None:
    """Verify /api/priority/recommendations is registered alongside existing Milestone 1-4 routes."""
    paths = set(app.openapi()["paths"].keys())
    assert "/api/priority/recommendations" in paths
    assert "/api/health" in paths
    assert "/api/recruitments" in paths
    assert "/api/agent/run" in paths
    assert "/api/calendar/proposals" in paths
