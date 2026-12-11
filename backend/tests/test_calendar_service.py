"""Unit tests for CalendarService using mocked Google Calendar API responses."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from googleapiclient.errors import HttpError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database.session import Base
from app.models import (
    AgentExecution,
    Approval,
    CalendarEventProposal,
    GoogleOAuthToken,
    PreparationTask,
    Recruitment,
    Student,
)
from app.services.calendar_service import (
    EVENT_ID_PATTERN,
    CalendarApprovalRequiredError,
    CalendarService,
    CalendarTimeoutError,
    CalendarValidationError,
)
from app.services.google_oauth_service import GOOGLE_CALENDAR_SCOPES, GoogleOAuthService


def _make_settings() -> Settings:
    return Settings(
        google_client_id="test-client-id",
        google_client_secret="super-secret-client-value",
        google_redirect_uri="http://localhost:8000/api/calendar/auth/callback",
        token_encryption_key=Fernet.generate_key().decode("utf-8"),
        oauth_state_secret="super-secret-hmac-value",
    )


@pytest.fixture()
def calendar_env(tmp_path: Path):
    db_path = tmp_path / "test_calendar_service.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()

    settings = _make_settings()
    oauth_service = GoogleOAuthService(settings)
    calendar_service = CalendarService(oauth_service)

    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    student = Student(
        name="Aarav",
        email="aarav@example.edu",
        college="NIT",
        batch="2026",
        cgpa=8.5,
        skills="Python, SQL",
        timezone="Asia/Kolkata",
    )
    recruitment = Recruitment(company_name="Acme", role="Backend Engineer")
    session.add_all([student, recruitment])
    session.flush()

    token_row = GoogleOAuthToken(
        student_id=student.id,
        access_token_encrypted=oauth_service.encrypt_token("secret-access-token-xyz"),
        refresh_token_encrypted=oauth_service.encrypt_token("secret-refresh-token-xyz"),
        token_expiry=datetime.now(timezone.utc) + timedelta(hours=1),
        scopes=" ".join(GOOGLE_CALENDAR_SCOPES),
    )
    session.add(token_row)
    session.commit()
    session.refresh(student)
    session.refresh(recruitment)

    try:
        yield session, student, recruitment, calendar_service, now
    finally:
        session.close()
        engine.dispose()


def _mock_google_client(busy_list=None, insert_side_effect=None, get_return=None):
    client = MagicMock()
    client.freebusy.return_value.query.return_value.execute.return_value = {
        "calendars": {"primary": {"busy": busy_list or []}}
    }
    if insert_side_effect is not None:
        client.events.return_value.insert.return_value.execute.side_effect = insert_side_effect
    else:
        def _default_insert(calendarId, body):
            exec_mock = MagicMock()
            exec_mock.execute.return_value = {
                "id": body["id"],
                "htmlLink": f"https://calendar.google.com/event?eid={body['id']}",
            }
            return exec_mock

        client.events.return_value.insert.side_effect = _default_insert

    if get_return is not None:
        client.events.return_value.get.return_value.execute.return_value = get_return
    return client


def test_freebusy_availability_returns_busy_intervals(calendar_env) -> None:
    """FreeBusy query returns UTC BusyIntervals without reading event titles."""
    db, student, _, cal_service, now = calendar_env
    mock_client = _mock_google_client(
        busy_list=[
            {
                "start": "2026-12-10T12:30:00Z",
                "end": "2026-12-10T13:30:00Z",
            }
        ]
    )

    with patch.object(cal_service, "_build_calendar_client", return_value=mock_client):
        intervals = cal_service.get_busy_intervals(
            db, student.id, now, now + timedelta(days=2)
        )

    assert len(intervals) == 1
    assert intervals[0].start == datetime(2026, 12, 10, 12, 30, tzinfo=timezone.utc)
    assert intervals[0].end == datetime(2026, 12, 10, 13, 30, tzinfo=timezone.utc)
    mock_client.events.return_value.list.assert_not_called()


def test_propose_schedule_timezone_busy_avoidance_and_no_insert(calendar_env) -> None:
    """Proposals respect student IANA timezone, avoid busy slots, link Approval, and never insert."""
    db, student, recruitment, cal_service, now = calendar_env
    task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="Practice SQL",
        description="Review joins",
        due_date=now + timedelta(days=5),
        status="pending",
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    # Student is Asia/Kolkata (UTC+5:30). Study window 18:00-21:00 IST == 12:30-15:30 UTC.
    # Block 18:00-19:00 IST (12:30-13:30 UTC) so scheduler must pick 19:00-20:00 IST (13:30-14:30 UTC).
    mock_client = _mock_google_client(
        busy_list=[{"start": "2026-12-10T12:30:00Z", "end": "2026-12-10T13:30:00Z"}]
    )

    with patch.object(cal_service, "_build_calendar_client", return_value=mock_client):
        result = cal_service.propose_schedule(db, student.id, now=now)

    assert len(result.proposals) == 1
    prop = result.proposals[0]
    assert prop.status == "pending_approval"
    assert prop.timezone == "Asia/Kolkata"
    assert prop.start_time.replace(tzinfo=timezone.utc) == datetime(2026, 12, 10, 13, 30, tzinfo=timezone.utc)
    assert prop.end_time.replace(tzinfo=timezone.utc) == datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc)
    assert prop.approval_id is not None
    approval = db.get(Approval, prop.approval_id)
    assert approval is not None and approval.status == "pending"
    # Never write to Google Calendar during proposal generation
    mock_client.events.return_value.insert.assert_not_called()


def test_due_date_past_and_no_suitable_slot_handling(calendar_env) -> None:
    """Tasks with past due_date or fully busy windows are reported in unschedulable_tasks."""
    db, student, recruitment, cal_service, now = calendar_env
    past_task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="Expired Task",
        due_date=now - timedelta(hours=2),
        status="pending",
    )
    tight_task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="Blocked Task",
        due_date=now + timedelta(hours=8),
        status="pending",
    )
    db.add_all([past_task, tight_task])
    db.commit()

    # Block entire evening window on 2026-12-10
    mock_client = _mock_google_client(
        busy_list=[{"start": "2026-12-10T12:00:00Z", "end": "2026-12-10T18:00:00Z"}]
    )

    with patch.object(cal_service, "_build_calendar_client", return_value=mock_client):
        result = cal_service.propose_schedule(db, student.id, now=now)

    assert len(result.proposals) == 0
    assert len(result.unschedulable_tasks) == 2


def test_duplicate_proposal_prevention_and_deterministic_id(calendar_env) -> None:
    """Re-running propose_schedule skips tasks with existing proposals; event ID is valid and stable."""
    db, student, recruitment, cal_service, now = calendar_env
    task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="System Design",
        due_date=now + timedelta(days=5),
        status="pending",
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    id1 = cal_service.generate_deterministic_event_id(student.id, task.id)
    id2 = cal_service.generate_deterministic_event_id(student.id, task.id)
    assert id1 == id2
    assert EVENT_ID_PATTERN.fullmatch(id1)

    mock_client = _mock_google_client()
    with patch.object(cal_service, "_build_calendar_client", return_value=mock_client):
        first = cal_service.propose_schedule(db, student.id, now=now)
        second = cal_service.propose_schedule(db, student.id, now=now)

    assert len(first.proposals) == 1
    assert len(second.proposals) == 0
    assert second.skipped_existing_count == 1


def test_approval_gating_creation_and_idempotency(calendar_env) -> None:
    """Event creation requires explicit approval, updates task, and is idempotent on retry."""
    db, student, recruitment, cal_service, now = calendar_env
    task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="FastAPI Prep",
        due_date=now + timedelta(days=5),
        status="pending",
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    mock_client = _mock_google_client()
    with patch.object(cal_service, "_build_calendar_client", return_value=mock_client):
        prop = cal_service.propose_schedule(db, student.id, now=now).proposals[0]

        # Direct creation without approval must fail
        with pytest.raises(CalendarApprovalRequiredError):
            cal_service.create_event_for_approved_proposal(db, prop.id, student.id)

        # Explicit approval creates event once
        created = cal_service.approve_and_create_event(db, prop.id, student.id)
        assert created.already_created is False
        assert created.recovered is False
        assert created.proposal.status == "created"
        assert created.proposal.google_event_id == prop.deterministic_event_id

        db.refresh(task)
        assert task.google_event_id == prop.deterministic_event_id

        # Repeated approval returns existing event without calling insert again
        repeated = cal_service.approve_and_create_event(db, prop.id, student.id)
        assert repeated.already_created is True
        assert mock_client.events.return_value.insert.call_count == 1


def test_409_conflict_recovery_and_timeout_retry(calendar_env) -> None:
    """Timeout keeps deterministic ID; subsequent 409 Conflict recovers the existing Google event."""
    db, student, recruitment, cal_service, now = calendar_env
    task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="Docker Prep",
        due_date=now + timedelta(days=5),
        status="pending",
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    # 1. Propose
    mock_propose_client = _mock_google_client()
    with patch.object(cal_service, "_build_calendar_client", return_value=mock_propose_client):
        prop = cal_service.propose_schedule(db, student.id, now=now).proposals[0]

    # 2. First approval attempt times out after Google actually created the event
    timeout_client = _mock_google_client(insert_side_effect=TimeoutError("read timed out"))
    with patch.object(cal_service, "_build_calendar_client", return_value=timeout_client):
        with pytest.raises(CalendarTimeoutError):
            cal_service.approve_and_create_event(db, prop.id, student.id)

    db.refresh(prop)
    assert prop.status == "failed"

    # 3. Retry gets 409 Conflict -> recovers existing event via events.get
    resp_409 = MagicMock(status=409, reason="Conflict")
    err_409 = HttpError(resp_409, b'{"error":{"code":409,"message":"Duplicate"}}')
    recovery_client = _mock_google_client(
        insert_side_effect=err_409,
        get_return={
            "id": prop.deterministic_event_id,
            "htmlLink": f"https://calendar.google.com/event?eid={prop.deterministic_event_id}",
        },
    )
    with patch.object(cal_service, "_build_calendar_client", return_value=recovery_client):
        recovered = cal_service.approve_and_create_event(db, prop.id, student.id)

    assert recovered.recovered is True
    assert recovered.proposal.status == "created"
    assert recovered.proposal.google_event_id == prop.deterministic_event_id
    db.refresh(task)
    assert task.google_event_id == prop.deterministic_event_id


def test_rejection_and_sanitized_agent_execution_logs(calendar_env) -> None:
    """Rejecting prevents creation and AgentExecution logs never expose tokens or secrets."""
    db, student, recruitment, cal_service, now = calendar_env
    task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="DSA Practice",
        due_date=now + timedelta(days=5),
        status="pending",
    )
    db.add(task)
    db.commit()

    mock_client = _mock_google_client()
    with patch.object(cal_service, "_build_calendar_client", return_value=mock_client):
        prop = cal_service.propose_schedule(db, student.id, now=now).proposals[0]

    rejected = cal_service.reject_proposal(db, prop.id, student.id)
    assert rejected.status == "rejected"

    with pytest.raises(CalendarValidationError):
        cal_service.approve_and_create_event(db, prop.id, student.id)

    executions = db.execute(select(AgentExecution)).scalars().all()
    assert len(executions) >= 2
    serialized = " ".join(f"{e.input_summary} {e.output_summary}" for e in executions)
    assert "secret-access-token-xyz" not in serialized
    assert "secret-refresh-token-xyz" not in serialized
    assert "super-secret-client-value" not in serialized
    assert "super-secret-hmac-value" not in serialized
