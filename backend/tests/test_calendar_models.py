"""Tests for Milestone 4 database models, uniqueness constraints, and SQLite migrations."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.database.session import Base, init_db
from app.models import (
    Approval,
    CalendarEventProposal,
    GoogleOAuthToken,
    OAuthStateNonce,
    PreparationTask,
    Recruitment,
    Student,
)
from app.schemas.agent import StudentCreate


def _create_isolated_session(tmp_path: Path):
    db_path = tmp_path / "test_cal_models.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, SessionLocal()


def test_create_calendar_models_and_relationships(tmp_path: Path) -> None:
    """Verify OAuthStateNonce, GoogleOAuthToken, and CalendarEventProposal persist cleanly."""
    engine, session = _create_isolated_session(tmp_path)
    try:
        now = datetime.now(timezone.utc)
        student = Student(
            name="Aarav Sharma",
            email="aarav@college.edu",
            college="NIT Trichy",
            batch="2026",
            cgpa=8.5,
            skills="Python, SQL",
        )
        recruitment = Recruitment(
            company_name="Acme Tech",
            role="Backend Engineer",
            eligible_batch="2026",
            minimum_cgpa=7.5,
        )
        session.add_all([student, recruitment])
        session.flush()

        task = PreparationTask(
            recruitment_id=recruitment.id,
            student_id=student.id,
            title="Practice SQL Joins",
            description="Review indexing and joins.",
            due_date=now + timedelta(days=3),
            status="pending",
            google_event_id="cdai1234567890",
        )
        approval = Approval(
            action_type="google_calendar_event_creation",
            action_description="Create calendar event for Practice SQL Joins",
            status="pending",
        )
        nonce = OAuthStateNonce(
            nonce="nonce_abc123",
            student_id=student.id,
            expires_at=now + timedelta(minutes=10),
        )
        token = GoogleOAuthToken(
            student_id=student.id,
            google_email="aarav@gmail.com",
            access_token_encrypted="enc_access_token",
            refresh_token_encrypted="enc_refresh_token",
            token_expiry=now + timedelta(hours=1),
            scopes="https://www.googleapis.com/auth/calendar.events",
        )
        session.add_all([task, approval, nonce, token])
        session.flush()

        proposal = CalendarEventProposal(
            student_id=student.id,
            preparation_task_id=task.id,
            approval_id=approval.id,
            deterministic_event_id="cdai00000000000000000000000000000001",
            summary="Study: Practice SQL Joins",
            description="Review indexing and joins.",
            start_time=now + timedelta(days=1),
            end_time=now + timedelta(days=1, hours=1),
            timezone="Asia/Kolkata",
            status="pending_approval",
            google_event_id="cdai00000000000000000000000000000001",
        )
        session.add(proposal)
        session.commit()
        session.refresh(student)
        session.refresh(task)

        assert student.timezone == "UTC"
        assert student.oauth_token is not None
        assert student.oauth_token.google_email == "aarav@gmail.com"
        assert len(student.oauth_nonces) == 1
        assert len(student.calendar_proposals) == 1
        assert task.google_event_id == "cdai1234567890"
        assert task.calendar_proposal is not None
        assert task.calendar_proposal.approval_id == approval.id
    finally:
        session.close()
        engine.dispose()


def test_student_timezone_default_and_update(tmp_path: Path) -> None:
    """Verify Student.timezone defaults to UTC, updates cleanly, and rejects invalid IANA zones."""
    engine, session = _create_isolated_session(tmp_path)
    try:
        student = Student(
            name="Diya Nair",
            email="diya@college.edu",
            college="IIIT Hyderabad",
            batch="2026",
            cgpa=9.0,
            skills="Python",
        )
        session.add(student)
        session.commit()
        session.refresh(student)
        assert student.timezone == "UTC"

        student.timezone = "Asia/Kolkata"
        session.commit()
        session.refresh(student)
        assert student.timezone == "Asia/Kolkata"

        valid_schema = StudentCreate(
            name="Diya",
            email="diya2@college.edu",
            college="IIIT",
            batch="2026",
            cgpa=9.0,
            timezone="Asia/Kolkata",
        )
        assert valid_schema.timezone == "Asia/Kolkata"

        with pytest.raises(ValidationError):
            StudentCreate(
                name="Diya",
                email="diya3@college.edu",
                college="IIIT",
                batch="2026",
                cgpa=9.0,
                timezone="Invalid/Timezone_Name",
            )
    finally:
        session.close()
        engine.dispose()


def test_calendar_uniqueness_constraints(tmp_path: Path) -> None:
    """Verify uniqueness constraints on nonce, token.student_id, and proposal keys."""
    engine, session = _create_isolated_session(tmp_path)
    try:
        now = datetime.now(timezone.utc)
        student = Student(
            name="Rohan",
            email="rohan@college.edu",
            college="BITS",
            batch="2026",
            cgpa=8.0,
            skills="SQL",
        )
        recruitment = Recruitment(company_name="Beta", role="SDE")
        session.add_all([student, recruitment])
        session.flush()

        task1 = PreparationTask(recruitment_id=recruitment.id, student_id=student.id, title="T1")
        task2 = PreparationTask(recruitment_id=recruitment.id, student_id=student.id, title="T2")
        session.add_all([task1, task2])
        session.flush()

        # 1. Duplicate OAuthStateNonce.nonce
        session.add(
            OAuthStateNonce(nonce="dup_nonce", student_id=student.id, expires_at=now + timedelta(minutes=5))
        )
        session.commit()
        session.add(
            OAuthStateNonce(nonce="dup_nonce", student_id=student.id, expires_at=now + timedelta(minutes=5))
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # 2. Duplicate GoogleOAuthToken.student_id
        session.add(
            GoogleOAuthToken(
                student_id=student.id,
                access_token_encrypted="enc1",
                token_expiry=now + timedelta(hours=1),
            )
        )
        session.commit()
        session.add(
            GoogleOAuthToken(
                student_id=student.id,
                access_token_encrypted="enc2",
                token_expiry=now + timedelta(hours=1),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # 3. Duplicate CalendarEventProposal.preparation_task_id
        session.add(
            CalendarEventProposal(
                student_id=student.id,
                preparation_task_id=task1.id,
                deterministic_event_id="cdai111",
                summary="S1",
                start_time=now,
                end_time=now + timedelta(hours=1),
                google_event_id="g111",
            )
        )
        session.commit()
        session.add(
            CalendarEventProposal(
                student_id=student.id,
                preparation_task_id=task1.id,
                deterministic_event_id="cdai222",
                summary="S2",
                start_time=now,
                end_time=now + timedelta(hours=1),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # 4. Duplicate CalendarEventProposal.deterministic_event_id
        session.add(
            CalendarEventProposal(
                student_id=student.id,
                preparation_task_id=task2.id,
                deterministic_event_id="cdai111",
                summary="S3",
                start_time=now,
                end_time=now + timedelta(hours=1),
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()
        engine.dispose()


def test_sqlite_migration_upgrades_legacy_schema(tmp_path: Path) -> None:
    """Verify init_db safely migrates an existing pre-Milestone-4 SQLite schema."""
    db_path = tmp_path / "legacy_campusdrive.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    # Create legacy Milestone 1/2/3 tables without students.timezone or preparation_tasks.google_event_id
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE students (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(120) NOT NULL,
                    email VARCHAR(255) NOT NULL UNIQUE,
                    college VARCHAR(200) NOT NULL,
                    batch VARCHAR(32) NOT NULL,
                    cgpa FLOAT NOT NULL,
                    skills TEXT NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE recruitments (
                    id INTEGER PRIMARY KEY,
                    company_name VARCHAR(160) NOT NULL,
                    role VARCHAR(160) NOT NULL,
                    eligible_batch VARCHAR(64),
                    minimum_cgpa FLOAT,
                    required_skills TEXT NOT NULL,
                    location VARCHAR(160),
                    application_deadline DATETIME,
                    interview_date DATETIME,
                    source_filename VARCHAR(255),
                    created_at DATETIME NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE preparation_tasks (
                    id INTEGER PRIMARY KEY,
                    recruitment_id INTEGER NOT NULL,
                    title VARCHAR(200) NOT NULL,
                    description TEXT NOT NULL,
                    due_date DATETIME,
                    status VARCHAR(50) NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO students (id, name, email, college, batch, cgpa, skills) "
                "VALUES (1, 'Legacy Student', 'legacy@college.edu', 'NIT', '2026', 8.2, 'Python')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO recruitments (id, company_name, role, required_skills, created_at) "
                "VALUES (1, 'Legacy Corp', 'SDE', '[]', '2026-12-01T00:00:00Z')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO preparation_tasks (id, recruitment_id, title, description, status) "
                "VALUES (1, 1, 'Legacy Task', 'Desc', 'pending')"
            )
        )

    # Run Milestone 4 init_db migration
    init_db(target_engine=engine)

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"oauth_state_nonces", "google_oauth_tokens", "calendar_event_proposals"}.issubset(tables)

    student_cols = {col["name"] for col in inspector.get_columns("students")}
    assert "timezone" in student_cols

    task_cols = {col["name"] for col in inspector.get_columns("preparation_tasks")}
    assert {"student_id", "google_event_id"}.issubset(task_cols)

    with engine.connect() as conn:
        tz = conn.execute(text("SELECT timezone FROM students WHERE id = 1")).scalar_one()
        assert tz == "UTC"
        title = conn.execute(text("SELECT title FROM preparation_tasks WHERE id = 1")).scalar_one()
        assert title == "Legacy Task"

    engine.dispose()
