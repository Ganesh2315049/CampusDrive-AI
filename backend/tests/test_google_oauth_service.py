"""Unit tests for GoogleOAuthService using mocked Google network calls."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database.session import Base
from app.models import GoogleOAuthToken, OAuthStateNonce, Student
from app.services.google_oauth_service import (
    GOOGLE_CALENDAR_SCOPES,
    GoogleOAuthConfigError,
    GoogleOAuthNotConnectedError,
    GoogleOAuthService,
    GoogleOAuthStateError,
)


def _make_settings() -> Settings:
    return Settings(
        google_client_id="test-client-id.apps.googleusercontent.com",
        google_client_secret="test-client-secret",
        google_redirect_uri="http://localhost:8000/api/calendar/auth/callback",
        token_encryption_key=Fernet.generate_key().decode("utf-8"),
        oauth_state_secret="test-hmac-secret-value-12345",
        frontend_base_url="http://localhost:5173",
    )


@pytest.fixture()
def db_and_student(tmp_path: Path):
    db_path = tmp_path / "test_oauth.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()

    student = Student(
        name="Test Student",
        email="student@example.edu",
        college="Test Institute",
        batch="2026",
        cgpa=8.5,
        skills="Python, SQL",
        timezone="Asia/Kolkata",
    )
    session.add(student)
    session.commit()
    session.refresh(student)

    try:
        yield session, student
    finally:
        session.close()
        engine.dispose()


def test_authorization_url_and_required_scopes(db_and_student) -> None:
    """Generated OAuth URL includes least-privilege scopes, offline access, and signed state."""
    db, student = db_and_student
    service = GoogleOAuthService(_make_settings())

    auth_url = service.create_authorization_url(db, student.id)
    parsed = urlparse(auth_url)
    params = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert "accounts.google.com" in parsed.netloc
    assert params["redirect_uri"] == ["http://localhost:8000/api/calendar/auth/callback"]
    assert params["access_type"] == ["offline"]
    assert params["prompt"] == ["consent"]

    scopes = set(params["scope"][0].split())
    assert set(GOOGLE_CALENDAR_SCOPES).issubset(scopes)
    assert "https://www.googleapis.com/auth/calendar.readonly" not in scopes
    assert "code_challenge" not in params
    assert "include_granted_scopes" not in params
    assert "state" in params and "." in params["state"][0]

    nonces = db.execute(select(OAuthStateNonce)).scalars().all()
    assert len(nonces) == 1
    assert nonces[0].student_id == student.id
    assert nonces[0].used_at is None


def test_valid_state_verification_and_replay_rejection(db_and_student) -> None:
    """Valid state verifies once and rejects any replay attempt."""
    db, student = db_and_student
    service = GoogleOAuthService(_make_settings())

    auth_url = service.create_authorization_url(db, student.id)
    state = parse_qs(urlparse(auth_url).query)["state"][0]

    verified_student_id = service.verify_and_consume_state(db, state)
    assert verified_student_id == student.id

    with pytest.raises(GoogleOAuthStateError, match="already used|unknown|expired"):
        service.verify_and_consume_state(db, state)


def test_invalid_signature_rejected(db_and_student) -> None:
    """Tampered state signature is rejected."""
    db, student = db_and_student
    service = GoogleOAuthService(_make_settings())

    auth_url = service.create_authorization_url(db, student.id)
    state = parse_qs(urlparse(auth_url).query)["state"][0]
    payload_b64, _ = state.rsplit(".", 1)
    tampered_state = f"{payload_b64}.{'0' * 64}"

    with pytest.raises(GoogleOAuthStateError, match="signature"):
        service.verify_and_consume_state(db, tampered_state)


def test_expired_state_rejected(db_and_student) -> None:
    """Expired state is rejected even with a valid signature."""
    db, student = db_and_student
    service = GoogleOAuthService(_make_settings())

    auth_url = service.create_authorization_url(db, student.id)
    state = parse_qs(urlparse(auth_url).query)["state"][0]

    # Force DB nonce expiration into the past
    nonce_row = db.execute(select(OAuthStateNonce)).scalar_one()
    nonce_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()

    with pytest.raises(GoogleOAuthStateError, match="expired|unknown"):
        service.verify_and_consume_state(db, state)


def test_token_encryption_and_decryption() -> None:
    """Tokens are encrypted with Fernet and decrypted cleanly without exposing plaintext."""
    service = GoogleOAuthService(_make_settings())
    raw = "ya29.super-secret-access-token"
    encrypted = service.encrypt_token(raw)

    assert encrypted != raw
    assert raw not in encrypted
    assert service.decrypt_token(encrypted) == raw


def test_callback_exchange_and_refresh_token_preservation(db_and_student) -> None:
    """Callback stores encrypted tokens and preserves existing refresh token when omitted."""
    db, student = db_and_student
    service = GoogleOAuthService(_make_settings())

    # First consent flow returns access + refresh token
    state1 = parse_qs(urlparse(service.create_authorization_url(db, student.id)).query)["state"][0]
    creds1 = MagicMock()
    creds1.token = "access-token-1"
    creds1.refresh_token = "refresh-token-1"
    creds1.expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    creds1.scopes = GOOGLE_CALENDAR_SCOPES

    mock_flow1 = MagicMock()
    mock_flow1.credentials = creds1

    with patch(
        "app.services.google_oauth_service.Flow.from_client_config",
        return_value=mock_flow1,
    ) as mock_from_cfg:
        status1 = service.handle_callback(db, code="auth-code-1", state=state1)

    assert mock_from_cfg.call_args.kwargs.get("autogenerate_code_verifier") is False
    assert status1.connected is True
    token_row = db.execute(
        select(GoogleOAuthToken).where(GoogleOAuthToken.student_id == student.id)
    ).scalar_one()
    assert token_row.access_token_encrypted != "access-token-1"
    assert service.decrypt_token(token_row.access_token_encrypted) == "access-token-1"
    assert service.decrypt_token(token_row.refresh_token_encrypted) == "refresh-token-1"

    # Second flow omits refresh_token; existing refresh token must be preserved
    state2 = parse_qs(urlparse(service.create_authorization_url(db, student.id)).query)["state"][0]
    creds2 = MagicMock()
    creds2.token = "access-token-2"
    creds2.refresh_token = None
    creds2.expiry = datetime.now(timezone.utc) + timedelta(hours=1)
    creds2.scopes = GOOGLE_CALENDAR_SCOPES

    mock_flow2 = MagicMock()
    mock_flow2.credentials = creds2

    with patch("app.services.google_oauth_service.Flow.from_client_config", return_value=mock_flow2):
        service.handle_callback(db, code="auth-code-2", state=state2)

    db.refresh(token_row)
    assert service.decrypt_token(token_row.access_token_encrypted) == "access-token-2"
    assert service.decrypt_token(token_row.refresh_token_encrypted) == "refresh-token-1"


def test_token_refresh_and_persistence(db_and_student) -> None:
    """Expiring access token triggers refresh and persists new encrypted token and expiry."""
    db, student = db_and_student
    service = GoogleOAuthService(_make_settings())

    soon_expiry = datetime.now(timezone.utc) + timedelta(seconds=30)
    token_row = GoogleOAuthToken(
        student_id=student.id,
        access_token_encrypted=service.encrypt_token("old-access"),
        refresh_token_encrypted=service.encrypt_token("valid-refresh"),
        token_expiry=soon_expiry,
        scopes=" ".join(GOOGLE_CALENDAR_SCOPES),
    )
    db.add(token_row)
    db.commit()

    future_expiry = datetime.now(timezone.utc) + timedelta(hours=1)

    def _fake_refresh(self, _request):
        self.token = "new-refreshed-access"
        self.expiry = future_expiry.replace(tzinfo=None)

    with patch("google.oauth2.credentials.Credentials.refresh", new=_fake_refresh):
        creds = service.get_valid_credentials(db, student.id)

    assert creds.token == "new-refreshed-access"
    db.refresh(token_row)
    assert service.decrypt_token(token_row.access_token_encrypted) == "new-refreshed-access"
    assert service.decrypt_token(token_row.refresh_token_encrypted) == "valid-refresh"


def test_missing_and_invalid_configuration_handling(db_and_student) -> None:
    """Missing OAuth config or invalid Fernet key raises GoogleOAuthConfigError."""
    db, student = db_and_student

    unconfigured = GoogleOAuthService(Settings(_env_file=None))
    with pytest.raises(GoogleOAuthConfigError):
        unconfigured.create_authorization_url(db, student.id)

    bad_key_settings = _make_settings()
    bad_key_settings.token_encryption_key = "not-a-valid-fernet-key"
    bad_service = GoogleOAuthService(bad_key_settings)
    with pytest.raises(GoogleOAuthConfigError):
        bad_service.encrypt_token("abc")


def test_disconnect_handles_revocation_failure_safely(db_and_student) -> None:
    """Revocation network failures do not leak tokens or block local token deletion."""
    db, student = db_and_student
    service = GoogleOAuthService(_make_settings())

    db.add(
        GoogleOAuthToken(
            student_id=student.id,
            access_token_encrypted=service.encrypt_token("secret-access"),
            refresh_token_encrypted=service.encrypt_token("secret-refresh"),
            token_expiry=datetime.now(timezone.utc) + timedelta(hours=1),
            scopes=" ".join(GOOGLE_CALENDAR_SCOPES),
        )
    )
    db.commit()

    with patch("httpx.Client.post", side_effect=httpx.ConnectError("network down")):
        disconnected = service.disconnect(db, student.id)

    assert disconnected is True
    assert service.get_connection_status(db, student.id).connected is False
    with pytest.raises(GoogleOAuthNotConnectedError):
        service.get_valid_credentials(db, student.id)
