"""Tests for SQLAlchemy database models and relationships."""

from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.models import (
    AgentExecution,
    Application,
    Approval,
    PreparationTask,
    Recruitment,
    Student,
)


def _create_in_memory_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    return engine, Session()


def test_all_required_tables_are_created() -> None:
    """Verify all six core tables exist in SQLAlchemy metadata."""
    engine, session = _create_in_memory_session()
    try:
        table_names = set(inspect(engine).get_table_names())
        assert {
            "students",
            "recruitments",
            "applications",
            "preparation_tasks",
            "agent_executions",
            "approvals",
        }.issubset(table_names)
    finally:
        session.close()
        engine.dispose()


def test_models_persist_and_relate_cleanly() -> None:
    """Verify records can be inserted and relationships resolve properly."""
    engine, session = _create_in_memory_session()
    try:
        student = Student(
            name="Aarav Sharma",
            email="aarav@college.edu",
            college="NIT Trichy",
            batch="2026",
            cgpa=8.6,
            skills="Python, React, SQL",
        )
        recruitment = Recruitment(
            company_name="Acme Tech",
            role="Software Engineer",
            eligible_batch="2026",
            minimum_cgpa=7.5,
            required_skills="Python, FastAPI",
            location="Bengaluru",
            application_deadline=datetime(2026, 12, 20, tzinfo=timezone.utc),
            interview_date=datetime(2026, 12, 28, tzinfo=timezone.utc),
            source_filename="acme_drive_2026.pdf",
        )
        session.add_all([student, recruitment])
        session.flush()

        application = Application(
            student_id=student.id,
            recruitment_id=recruitment.id,
            status="draft",
            eligibility_status="eligible",
        )
        prep_task = PreparationTask(
            recruitment_id=recruitment.id,
            title="Review System Design",
            description="Focus on REST APIs and caching",
            due_date=datetime(2026, 12, 25, tzinfo=timezone.utc),
            status="pending",
        )
        execution = AgentExecution(
            task_name="foundation_check",
            status="completed",
            input_summary="Initial check",
            output_summary="Schema verified",
        )
        approval = Approval(
            action_type="email_draft",
            action_description="Draft application email for Acme Tech",
            status="pending",
        )
        session.add_all([application, prep_task, execution, approval])
        session.commit()

        session.refresh(student)
        session.refresh(recruitment)

        assert len(student.applications) == 1
        assert student.applications[0].recruitment.company_name == "Acme Tech"
        assert len(recruitment.preparation_tasks) == 1
        assert recruitment.preparation_tasks[0].title == "Review System Design"
    finally:
        session.close()
        engine.dispose()
