"""API route tests for /api/calendar endpoints using mocked Google services."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.database.session import Base, get_db
from app.models import GoogleOAuthToken, OAuthStateNonce, PreparationTask, Recruitment, Student
from app.services.calendar_service import CalendarAPIError
from app.services.google_oauth_service import GOOGLE_CALENDAR_SCOPES, GoogleOAuthService
from main import app
from tests.auth_test_helpers import create_user_and_authenticate


def _make_settings() -> Settings:
    return Settings(
        google_client_id="test-client-id.apps.googleusercontent.com",
        google_client_secret="super-secret-client-secret-999",
        google_redirect_uri="http://localhost:8000/api/calendar/auth/callback",
        token_encryption_key=Fernet.generate_key().decode("utf-8"),
        oauth_state_secret="super-secret-hmac-key-999",
        frontend_base_url="http://localhost:5173",
    )


@pytest.fixture()
def route_env(tmp_path: Path) -> Generator[tuple[Session, Student, Student, Recruitment, Settings], None, None]:
    db_path = tmp_path / "test_calendar_routes.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    settings = _make_settings()

    student = Student(
        name="Aarav",
        email="aarav@example.edu",
        college="NIT",
        batch="2026",
        cgpa=8.5,
        skills="Python, SQL",
        timezone="Asia/Kolkata",
    )
    other_student = Student(
        name="Other Student",
        email="other@example.edu",
        college="BITS",
        batch="2026",
        cgpa=8.0,
        skills="Java",
        timezone="UTC",
    )
    recruitment = Recruitment(company_name="Acme", role="Backend Engineer")
    session.add_all([student, other_student, recruitment])
    session.commit()
    session.refresh(student)
    session.refresh(other_student)
    session.refresh(recruitment)

    def _override_db() -> Generator[Session, None, None]:
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        yield session, student, other_student, recruitment, settings
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _attach_token(session: Session, settings: Settings, student_id: int) -> None:
    oauth = GoogleOAuthService(settings)
    session.add(
        GoogleOAuthToken(
            student_id=student_id,
            google_email="student@gmail.com",
            access_token_encrypted=oauth.encrypt_token("secret-access-token-abc"),
            refresh_token_encrypted=oauth.encrypt_token("secret-refresh-token-abc"),
            token_expiry=datetime.now(timezone.utc) + timedelta(hours=1),
            scopes=" ".join(GOOGLE_CALENDAR_SCOPES),
        )
    )
    session.commit()


def _mock_google_client(busy_list=None, insert_side_effect=None):
    client = MagicMock()
    client.freebusy.return_value.query.return_value.execute.return_value = {
        "calendars": {"primary": {"busy": busy_list or []}}
    }
    if insert_side_effect is not None:
        client.events.return_value.insert.return_value.execute.side_effect = insert_side_effect
    else:
        def _insert(calendarId, body):
            m = MagicMock()
            m.execute.return_value = {
                "id": body["id"],
                "htmlLink": f"https://calendar.google.com/event?eid={body['id']}",
            }
            return m

        client.events.return_value.insert.side_effect = _insert
    return client


def _assert_no_secrets(text_blob: str, settings: Settings) -> None:
    assert "secret-access-token-abc" not in text_blob
    assert "secret-refresh-token-abc" not in text_blob
    assert settings.google_client_secret not in text_blob
    assert settings.token_encryption_key not in text_blob
    assert settings.oauth_state_secret not in text_blob


def test_oauth_url_callback_status_and_disconnect(route_env) -> None:
    """Cover auth URL, callback success, invalid/expired state, status, and disconnect."""
    session, student, _, _, settings = route_env

    with TestClient(app) as client:
        create_user_and_authenticate(
            client, session, email=student.email, student=student, settings=settings
        )
        # 1. Auth URL generation
        url_resp = client.get("/api/calendar/auth/url", params={"student_id": student.id})
        assert url_resp.status_code == 200
        auth_url = url_resp.json()["authorization_url"]
        state = parse_qs(urlparse(auth_url).query)["state"][0]
        _assert_no_secrets(url_resp.text, settings)

        # 2. Successful OAuth callback (mocked Flow)
        creds = MagicMock()
        creds.token = "secret-access-token-abc"
        creds.refresh_token = "secret-refresh-token-abc"
        creds.expiry = datetime.now(timezone.utc) + timedelta(hours=1)
        creds.scopes = GOOGLE_CALENDAR_SCOPES
        mock_flow = MagicMock()
        mock_flow.credentials = creds

        with patch("app.services.google_oauth_service.Flow.from_client_config", return_value=mock_flow):
            cb_resp = client.get(
                "/api/calendar/auth/callback",
                params={"code": "fake-auth-code", "state": state},
                follow_redirects=False,
            )
        assert cb_resp.status_code == 302
        assert cb_resp.headers["location"] == "http://localhost:5173/calendar?calendar_auth=success"
        _assert_no_secrets(cb_resp.headers["location"], settings)

        # 3. Invalid & expired state handling
        bad_cb = client.get(
            "/api/calendar/auth/callback",
            params={"code": "c", "state": "tampered.state"},
            follow_redirects=False,
        )
        assert bad_cb.status_code == 302
        assert "calendar_auth=error&reason=invalid_state" in bad_cb.headers["location"]

        # Expired state
        url_resp2 = client.get("/api/calendar/auth/url", params={"student_id": student.id})
        state2 = parse_qs(urlparse(url_resp2.json()["authorization_url"]).query)["state"][0]
        nonce_row = session.query(OAuthStateNonce).order_by(OAuthStateNonce.id.desc()).first()
        nonce_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        session.commit()

        exp_cb = client.get(
            "/api/calendar/auth/callback",
            params={"code": "c", "state": state2},
            follow_redirects=False,
        )
        assert exp_cb.status_code == 302
        assert "calendar_auth=error&reason=invalid_state" in exp_cb.headers["location"]

        # 4. Connection status (never exposes tokens)
        status_resp = client.get("/api/calendar/status", params={"student_id": student.id})
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["configured"] is True
        assert status_data["connected"] is True
        assert "access_token" not in status_resp.text
        assert "refresh_token" not in status_resp.text
        _assert_no_secrets(status_resp.text, settings)

        # 5. Disconnect
        with patch("app.services.google_oauth_service.httpx.Client"):
            disc_resp = client.post("/api/calendar/auth/disconnect", params={"student_id": student.id})
        assert disc_resp.status_code == 200
        assert disc_resp.json()["disconnected"] is True

        status_after = client.get("/api/calendar/status", params={"student_id": student.id})
        assert status_after.json()["connected"] is False


def test_availability_propose_list_detail_approve_and_idempotency(route_env) -> None:
    """Cover availability, proposal creation (no insert), list/detail, approval, and idempotency."""
    session, student, _, recruitment, settings = route_env
    _attach_token(session, settings, student.id)

    task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="Practice SQL",
        description="Review joins and indexes",
        due_date=datetime.now(timezone.utc) + timedelta(days=5),
        status="pending",
    )
    session.add(task)
    session.commit()

    mock_client = _mock_google_client(
        busy_list=[{"start": "2026-12-10T12:30:00Z", "end": "2026-12-10T13:30:00Z"}]
    )

    with patch("app.services.calendar_service.CalendarService._build_calendar_client", return_value=mock_client):
        with TestClient(app) as client:
            create_user_and_authenticate(
                client, session, email=student.email, student=student, settings=settings
            )
            # 6. Availability retrieval (busy intervals only, no private details)
            avail_resp = client.get("/api/calendar/availability", params={"student_id": student.id})
            assert avail_resp.status_code == 200
            avail = avail_resp.json()
            assert avail["timezone"] == "Asia/Kolkata"
            assert len(avail["busy_intervals"]) == 1
            assert set(avail["busy_intervals"][0].keys()) == {"start", "end", "start_local", "end_local"}
            _assert_no_secrets(avail_resp.text, settings)

            # 7. Schedule proposal creation (must NOT call events.insert)
            prop_resp = client.post(
                "/api/calendar/propose",
                json={"student_id": student.id, "study_start_hour": 18, "study_end_hour": 21},
            )
            assert prop_resp.status_code == 200
            batch = prop_resp.json()
            assert len(batch["proposals"]) == 1
            proposal_id = batch["proposals"][0]["id"]
            assert batch["proposals"][0]["status"] == "pending_approval"
            assert batch["proposals"][0]["timezone"] == "Asia/Kolkata"
            mock_client.events.return_value.insert.assert_not_called()

            # 8. Proposal listing & individual retrieval
            list_resp = client.get("/api/calendar/proposals", params={"student_id": student.id})
            assert list_resp.status_code == 200
            assert len(list_resp.json()) == 1

            detail_resp = client.get(
                f"/api/calendar/proposals/{proposal_id}",
                params={"student_id": student.id},
            )
            assert detail_resp.status_code == 200
            assert detail_resp.json()["id"] == proposal_id

            # 9. Approval of pending proposal
            approve_resp = client.post(
                f"/api/calendar/proposals/{proposal_id}/approve",
                json={"student_id": student.id},
            )
            assert approve_resp.status_code == 200
            approved = approve_resp.json()
            assert approved["already_created"] is False
            assert approved["proposal"]["status"] == "created"
            created_event_id = approved["proposal"]["google_event_id"]
            assert created_event_id is not None
            _assert_no_secrets(approve_resp.text, settings)

            # Verify PreparationTask.google_event_id updated via /api/tasks
            tasks_resp = client.get("/api/tasks", params={"student_id": student.id})
            assert tasks_resp.status_code == 200
            assert tasks_resp.json()[0]["google_event_id"] == created_event_id

            # Verify Approval status and AgentExecution audit logs
            approvals = client.get("/api/agent/approvals").json()
            assert any(a["status"] == "approved" for a in approvals)
            executions = client.get("/api/agent/executions").json()
            assert len(executions) >= 2
            assert all(e["task_name"] == "google_calendar_sync" for e in executions)
            _assert_no_secrets(str(executions), settings)

            # 11. Repeated approval idempotency
            repeat_resp = client.post(
                f"/api/calendar/proposals/{proposal_id}/approve",
                json={"student_id": student.id},
            )
            assert repeat_resp.status_code == 200
            assert repeat_resp.json()["already_created"] is True
            assert mock_client.events.return_value.insert.call_count == 1


def test_rejection_prevents_event_creation(route_env) -> None:
    """Rejecting a proposal prevents future event creation."""
    session, student, _, recruitment, settings = route_env
    _attach_token(session, settings, student.id)

    task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="Mock Interview",
        due_date=datetime.now(timezone.utc) + timedelta(days=5),
        status="pending",
    )
    session.add(task)
    session.commit()

    mock_client = _mock_google_client()
    with patch("app.services.calendar_service.CalendarService._build_calendar_client", return_value=mock_client):
        with TestClient(app) as client:
            create_user_and_authenticate(
                client, session, email=student.email, student=student, settings=settings
            )
            prop_id = client.post("/api/calendar/propose", json={"student_id": student.id}).json()["proposals"][0]["id"]

            reject_resp = client.post(
                f"/api/calendar/proposals/{prop_id}/reject",
                json={"student_id": student.id},
            )
            assert reject_resp.status_code == 200
            assert reject_resp.json()["proposal"]["status"] == "rejected"

            approvals = client.get("/api/agent/approvals").json()
            assert any(a["status"] == "rejected" for a in approvals)
            executions = client.get("/api/agent/executions").json()
            assert any("rejected" in e["output_summary"] for e in executions)

            approve_rejected = client.post(
                f"/api/calendar/proposals/{prop_id}/approve",
                json={"student_id": student.id},
            )
            assert approve_rejected.status_code == 409
            mock_client.events.return_value.insert.assert_not_called()


def test_missing_records_and_ownership_mismatch(route_env) -> None:
    """Missing student/proposal returns 404; mismatched student_id returns 403."""
    session, student, other_student, recruitment, settings = route_env
    _attach_token(session, settings, student.id)

    task = PreparationTask(
        recruitment_id=recruitment.id,
        student_id=student.id,
        title="System Design",
        due_date=datetime.now(timezone.utc) + timedelta(days=5),
        status="pending",
    )
    session.add(task)
    session.commit()

    mock_client = _mock_google_client()
    with patch("app.services.calendar_service.CalendarService._build_calendar_client", return_value=mock_client):
        with TestClient(app) as client:
            create_user_and_authenticate(
                client, session, email=student.email, student=student, settings=settings
            )
            # Missing student
            assert client.get("/api/calendar/status", params={"student_id": 99999}).status_code == 404
            assert client.post("/api/calendar/propose", json={"student_id": 99999}).status_code == 404

            # Missing proposal
            assert (
                client.get("/api/calendar/proposals/99999", params={"student_id": student.id}).status_code
                == 404
            )

            prop_id = client.post("/api/calendar/propose", json={"student_id": student.id}).json()["proposals"][0]["id"]

            # Ownership mismatch -> 403
            assert (
                client.get(
                    f"/api/calendar/proposals/{prop_id}",
                    params={"student_id": other_student.id},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    f"/api/calendar/proposals/{prop_id}/approve",
                    json={"student_id": other_student.id},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    f"/api/calendar/proposals/{prop_id}/reject",
                    json={"student_id": other_student.id},
                ).status_code
                == 403
            )


def test_missing_google_config_and_provider_failures(route_env) -> None:
    """Missing Google configuration returns 503/not_configured; provider failures return safe errors."""
    session, student, _, _, settings = route_env

    # 14. Missing Google configuration
    unconfigured = Settings(_env_file=None)
    app.dependency_overrides[get_settings] = lambda: unconfigured
    with TestClient(app) as client:
        create_user_and_authenticate(
            client, session, email=student.email, student=student, settings=unconfigured
        )
        status_resp = client.get("/api/calendar/status", params={"student_id": student.id})
        assert status_resp.status_code == 200
        assert status_resp.json()["configured"] is False

        url_resp = client.get("/api/calendar/auth/url", params={"student_id": student.id})
        assert url_resp.status_code == 503

        cb_resp = client.get(
            "/api/calendar/auth/callback",
            params={"code": "abc", "state": "xyz"},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert "calendar_auth=error&reason=invalid_state" in cb_resp.headers["location"] or "calendar_auth=error&reason=not_configured" in cb_resp.headers["location"]

    # 15. Provider failure handling
    app.dependency_overrides[get_settings] = lambda: settings
    _attach_token(session, settings, student.id)
    with patch(
        "app.services.calendar_service.CalendarService.get_busy_intervals",
        side_effect=CalendarAPIError("Google Calendar FreeBusy API failed with HTTP 503.", status_code=502),
    ):
        with TestClient(app) as client:
            create_user_and_authenticate(
                client, session, email=student.email, student=student, settings=settings
            )
            avail_err = client.get("/api/calendar/availability", params={"student_id": student.id})
            assert avail_err.status_code == 502
            _assert_no_secrets(avail_err.text, settings)
