"""Unit tests for Milestone 5 PriorityService (deterministic scoring & explainability)."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.models import Application, PreparationTask, Recruitment, Student
from app.services.priority_service import PriorityService, PriorityServiceError


@pytest.fixture()
def priority_db(tmp_path: Path):
    db_path = tmp_path / "test_priority.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()

    now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    student = Student(
        name="Aarav Sharma",
        email="aarav@example.edu",
        college="NIT",
        batch="2026",
        cgpa=8.6,
        skills="Python, SQL",
    )
    other_student = Student(
        name="Other Student",
        email="other@example.edu",
        college="BITS",
        batch="2026",
        cgpa=8.0,
        skills="Java",
    )
    session.add_all([student, other_student])
    session.commit()
    session.refresh(student)
    session.refresh(other_student)

    try:
        yield session, student, other_student, PriorityService(), now
    finally:
        session.close()
        engine.dispose()


def test_eligible_urgent_deadline_high_priority(priority_db) -> None:
    """Eligible + 0-2 day deadline + pending tasks scores High (>=70) and is actionable."""
    db, student, _, service, now = priority_db
    rec = Recruitment(
        company_name="Urgent Corp",
        role="Backend Engineer",
        application_deadline=now + timedelta(days=2),
    )
    db.add(rec)
    db.flush()
    app_row = Application(
        student_id=student.id,
        recruitment_id=rec.id,
        status="pending",
        eligibility_status="eligible",
    )
    tasks = [
        PreparationTask(
            recruitment_id=rec.id,
            student_id=student.id,
            title=f"Task {i}",
            status="pending",
        )
        for i in range(3)
    ]
    db.add_all([app_row, *tasks])
    db.commit()

    res = service.evaluate_opportunity(
        student=student, recruitment=rec, application=app_row, tasks=tasks, now=now
    )
    # 40 (eligible) + 35 (2 days) + 17 (3 remaining) = 92
    assert res.priority_score == 92
    assert res.priority_category == "High"
    assert res.is_actionable is True
    assert res.days_until_deadline == 2
    assert res.total_tasks == 3
    assert res.completed_tasks == 0
    assert res.remaining_tasks == 3
    assert res.completion_percentage == 0.0
    assert res.recommended_action == "Complete remaining preparation tasks."
    assert any("Confirmed eligible" in r for r in res.reasons)


def test_eligible_distant_deadline_medium_priority(priority_db) -> None:
    """Eligible + >21 day deadline + all tasks completed scores Medium (50)."""
    db, student, _, service, now = priority_db
    rec = Recruitment(
        company_name="Distant Corp",
        role="SDE",
        application_deadline=now + timedelta(days=30),
    )
    db.add(rec)
    db.flush()
    app_row = Application(
        student_id=student.id,
        recruitment_id=rec.id,
        status="pending",
        eligibility_status="eligible",
    )
    task = PreparationTask(
        recruitment_id=rec.id,
        student_id=student.id,
        title="Done Task",
        status="completed",
    )
    db.add_all([app_row, task])
    db.commit()

    res = service.evaluate_opportunity(
        student=student, recruitment=rec, application=app_row, tasks=[task], now=now
    )
    # 40 (eligible) + 5 (>21 days) + 5 (all completed) = 50
    assert res.priority_score == 50
    assert res.priority_category == "Medium"
    assert res.is_actionable is True
    assert res.completion_percentage == 100.0
    assert res.recommended_action == "Review and submit application before the deadline."


def test_unknown_eligibility_never_labelled_high_medium_low(priority_db) -> None:
    """Unknown eligibility is always 'Needs Evaluation' and non-actionable even if score >= 70."""
    db, student, _, service, now = priority_db
    rec = Recruitment(
        company_name="Unknown Corp",
        role="SDE",
        application_deadline=now + timedelta(days=1),
    )
    db.add(rec)
    db.flush()
    tasks = [
        PreparationTask(
            recruitment_id=rec.id,
            student_id=student.id,
            title=f"T{i}",
            status="pending",
        )
        for i in range(5)
    ]
    db.add_all(tasks)
    db.commit()

    res = service.evaluate_opportunity(
        student=student, recruitment=rec, application=None, tasks=tasks, now=now
    )
    # 15 (unknown) + 35 (1 day) + 25 (5 remaining) = 75, but category MUST be Needs Evaluation!
    assert res.priority_score == 75
    assert res.eligibility_status == "unknown"
    assert res.priority_category == "Needs Evaluation"
    assert res.is_actionable is False
    assert res.recommended_action == "Run Eligibility Analysis."
    assert any("Eligibility has not been evaluated" in m for m in res.missing_info)


def test_ineligible_opportunity_score_zero_and_non_actionable(priority_db) -> None:
    """Ineligible opportunity gets category Ineligible, score 0, and is_actionable=False."""
    db, student, _, service, now = priority_db
    rec = Recruitment(
        company_name="Ineligible Corp",
        role="SDE",
        application_deadline=now + timedelta(days=1),
    )
    db.add(rec)
    db.flush()
    app_row = Application(
        student_id=student.id,
        recruitment_id=rec.id,
        status="pending",
        eligibility_status="ineligible",
    )
    db.add(app_row)
    db.commit()

    res = service.evaluate_opportunity(
        student=student, recruitment=rec, application=app_row, tasks=[], now=now
    )
    assert res.priority_score == 0
    assert res.priority_category == "Ineligible"
    assert res.is_actionable is False
    assert res.recommended_action == "Review eligibility reasons; do not apply."


def test_expired_deadline_overrides_eligibility(priority_db) -> None:
    """Expired application deadline classifies as Expired with score 0 even if eligible."""
    db, student, _, service, now = priority_db
    rec = Recruitment(
        company_name="Expired Corp",
        role="SDE",
        application_deadline=now - timedelta(hours=1),
    )
    db.add(rec)
    db.flush()
    app_row = Application(
        student_id=student.id,
        recruitment_id=rec.id,
        status="pending",
        eligibility_status="eligible",
    )
    db.add(app_row)
    db.commit()

    res = service.evaluate_opportunity(
        student=student, recruitment=rec, application=app_row, tasks=[], now=now
    )
    assert res.priority_score == 0
    assert res.priority_category == "Expired"
    assert res.is_actionable is False
    assert res.recommended_action == "Application deadline has passed."


def test_missing_deadline_not_expired_and_ignores_interview_date(priority_db) -> None:
    """Missing application_deadline gives +8 pts, is not expired, and never uses interview_date."""
    db, student, _, service, now = priority_db
    rec = Recruitment(
        company_name="No Deadline Corp",
        role="SDE",
        application_deadline=None,
        interview_date=now - timedelta(days=5),  # Past interview_date must NOT mark expired
    )
    db.add(rec)
    db.flush()
    app_row = Application(
        student_id=student.id,
        recruitment_id=rec.id,
        status="pending",
        eligibility_status="eligible",
    )
    db.add(app_row)
    db.commit()

    res = service.evaluate_opportunity(
        student=student, recruitment=rec, application=app_row, tasks=[], now=now
    )
    # 40 (eligible) + 8 (missing deadline) + 15 (no tasks) = 63
    assert res.priority_score == 63
    assert res.priority_category == "Medium"
    assert res.is_actionable is True
    assert res.days_until_deadline is None
    assert res.recommended_action == "Generate a preparation plan."
    assert "Application deadline is not specified." in res.missing_info


def test_partial_tasks_workload_and_isolation_from_other_students_and_drives(priority_db) -> None:
    """Counts pending + in_progress tasks only for matching student and recruitment."""
    db, student, other_student, service, now = priority_db
    rec1 = Recruitment(
        company_name="Target Corp",
        role="SDE",
        application_deadline=now + timedelta(days=4),  # 3-5 days -> 28 pts
    )
    rec2 = Recruitment(
        company_name="Other Corp",
        role="QA",
        application_deadline=now + timedelta(days=10),
    )
    db.add_all([rec1, rec2])
    db.flush()

    app1 = Application(
        student_id=student.id,
        recruitment_id=rec1.id,
        status="pending",
        eligibility_status="eligible",
    )
    db.add(app1)

    tasks = [
        PreparationTask(recruitment_id=rec1.id, student_id=student.id, title="T1", status="completed"),
        PreparationTask(recruitment_id=rec1.id, student_id=student.id, title="T2", status="pending"),
        PreparationTask(recruitment_id=rec1.id, student_id=student.id, title="T3", status="in_progress"),
        # Noise: other student & other recruitment
        PreparationTask(recruitment_id=rec1.id, student_id=other_student.id, title="OtherStudent", status="pending"),
        PreparationTask(recruitment_id=rec2.id, student_id=student.id, title="OtherRec", status="pending"),
    ]
    db.add_all(tasks)
    db.commit()

    res = service.evaluate_opportunity(
        student=student, recruitment=rec1, application=app1, tasks=tasks, now=now
    )
    # 40 (eligible) + 28 (4 days) + 13 (2 remaining) = 81
    assert res.total_tasks == 3
    assert res.completed_tasks == 1
    assert res.remaining_tasks == 2
    assert res.completion_percentage == 33.3
    assert res.priority_score == 81
    assert res.priority_category == "High"


def test_naive_and_utc_datetimes_and_determinism(priority_db) -> None:
    """Naive SQLite datetimes and repeated calls produce identical deterministic results."""
    db, student, _, service, now = priority_db
    naive_deadline = datetime(2026, 12, 18, 12, 0)  # 7 days after now (naive)
    rec = Recruitment(
        company_name="Naive Date Corp",
        role="Data Engineer",
        application_deadline=naive_deadline,
    )
    db.add(rec)
    db.flush()
    app_row = Application(
        student_id=student.id,
        recruitment_id=rec.id,
        status="pending",
        eligibility_status="eligible",
    )
    db.add(app_row)
    db.commit()

    first = service.get_recommendations_for_student(db, student.id, now=now)
    second = service.get_recommendations_for_student(db, student.id, now=now)

    assert first.model_dump() == second.model_dump()
    assert first.top_recommendation is not None
    assert first.top_recommendation.days_until_deadline == 7
    # 40 (eligible) + 20 (6-10 days) + 15 (no tasks) = 75
    assert first.top_recommendation.priority_score == 75
    assert first.top_recommendation.priority_category == "High"


def test_ranking_order_and_missing_student_error(priority_db) -> None:
    """Ranking places actionable drives first, Needs Evaluation next, then Ineligible/Expired."""
    db, student, _, service, now = priority_db
    r_high = Recruitment(company_name="HighCo", role="SDE", application_deadline=now + timedelta(days=2))
    r_med = Recruitment(company_name="MedCo", role="SDE", application_deadline=now + timedelta(days=15))
    r_unk = Recruitment(company_name="UnkCo", role="SDE", application_deadline=now + timedelta(days=1))
    r_inelig = Recruitment(company_name="IneligCo", role="SDE", application_deadline=now + timedelta(days=1))
    r_exp = Recruitment(company_name="ExpCo", role="SDE", application_deadline=now - timedelta(days=1))
    db.add_all([r_high, r_med, r_unk, r_inelig, r_exp])
    db.flush()

    db.add_all([
        Application(student_id=student.id, recruitment_id=r_high.id, eligibility_status="eligible"),
        Application(student_id=student.id, recruitment_id=r_med.id, eligibility_status="eligible"),
        Application(student_id=student.id, recruitment_id=r_inelig.id, eligibility_status="ineligible"),
        Application(student_id=student.id, recruitment_id=r_exp.id, eligibility_status="eligible"),
    ])
    db.commit()

    overview = service.get_recommendations_for_student(db, student.id, now=now)
    ordered_names = [item.company_name for item in overview.items]
    assert ordered_names == ["HighCo", "MedCo", "UnkCo", "IneligCo", "ExpCo"]
    assert overview.top_recommendation is not None
    assert overview.top_recommendation.company_name == "HighCo"

    with pytest.raises(PriorityServiceError):
        service.get_recommendations_for_student(db, 999999, now=now)
