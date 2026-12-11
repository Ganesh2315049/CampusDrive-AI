"""Google OAuth 2.0 service with one-time HMAC state and Fernet token encryption."""

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.models import GoogleOAuthToken, OAuthStateNonce, Student

GOOGLE_CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.freebusy",
]
GOOGLE_AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URI = "https://oauth2.googleapis.com/revoke"
STATE_TTL_MINUTES = 10
REFRESH_BUFFER_SECONDS = 60


class GoogleOAuthError(Exception):
    """Base exception for Google OAuth 2.0 failures."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class GoogleOAuthConfigError(GoogleOAuthError):
    """Raised when Google OAuth or encryption configuration is missing or invalid."""

    def __init__(
        self,
        message: str = "Google Calendar OAuth is not configured on the server.",
    ) -> None:
        super().__init__(message, status_code=503)


class GoogleOAuthStateError(GoogleOAuthError):
    """Raised when OAuth state is invalid, expired, unknown, or replayed."""

    def __init__(self, message: str = "Invalid or expired OAuth state.") -> None:
        super().__init__(message, status_code=400)


class GoogleOAuthNotConnectedError(GoogleOAuthError):
    """Raised when a student has not connected their Google Calendar."""

    def __init__(self, message: str = "Google Calendar is not connected for this student.") -> None:
        super().__init__(message, status_code=404)


class GoogleOAuthTokenError(GoogleOAuthError):
    """Raised when exchanging, decrypting, or refreshing Google OAuth tokens fails."""

    def __init__(self, message: str = "Failed to process Google OAuth credentials.") -> None:
        super().__init__(message, status_code=502)


@dataclass(frozen=True)
class GoogleConnectionStatus:
    """Safe connection metadata without exposing tokens or secrets."""

    connected: bool
    google_email: str | None
    token_expiry: datetime | None
    scopes: list[str]


def _ensure_utc(dt: datetime | None) -> datetime | None:
    """Attach UTC timezone to naive datetimes read from SQLite."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class GoogleOAuthService:
    """Manages Google OAuth 2.0 authorization, state verification, and encrypted tokens."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _get_fernet(self) -> Fernet:
        if not self._settings.google_calendar_configured:
            raise GoogleOAuthConfigError()
        key_bytes = self._settings.token_encryption_key.strip().encode("utf-8")
        try:
            return Fernet(key_bytes)
        except Exception as exc:
            raise GoogleOAuthConfigError(
                "TOKEN_ENCRYPTION_KEY is invalid. Must be a valid 32-byte url-safe base64 Fernet key."
            ) from exc

    def _get_state_secret(self) -> bytes:
        if not self._settings.google_calendar_configured:
            raise GoogleOAuthConfigError()
        secret = self._settings.oauth_state_secret.strip()
        if not secret:
            raise GoogleOAuthConfigError("OAUTH_STATE_SECRET is not configured.")
        return secret.encode("utf-8")

    def encrypt_token(self, plaintext_token: str) -> str:
        """Encrypt a plaintext OAuth token using Fernet."""
        fernet = self._get_fernet()
        return fernet.encrypt(plaintext_token.encode("utf-8")).decode("utf-8")

    def decrypt_token(self, encrypted_token: str) -> str:
        """Decrypt an encrypted OAuth token without leaking token values on error."""
        fernet = self._get_fernet()
        try:
            return fernet.decrypt(encrypted_token.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise GoogleOAuthTokenError(
                "Stored Google OAuth token could not be decrypted."
            ) from exc

    def _build_client_config(self) -> dict[str, Any]:
        if not self._settings.google_calendar_configured:
            raise GoogleOAuthConfigError()
        return {
            "web": {
                "client_id": self._settings.google_client_id.strip(),
                "client_secret": self._settings.google_client_secret.strip(),
                "auth_uri": GOOGLE_AUTH_URI,
                "token_uri": GOOGLE_TOKEN_URI,
                "redirect_uris": [self._settings.google_redirect_uri.strip()],
            }
        }

    def _sign_state_payload(self, payload_b64: str) -> str:
        secret = self._get_state_secret()
        return hmac.new(secret, payload_b64.encode("utf-8"), hashlib.sha256).hexdigest()

    def create_authorization_url(self, db: Session, student_id: int) -> str:
        """Generate a Google OAuth 2.0 consent URL with a one-time HMAC-signed state."""
        self._get_fernet()  # Fail fast if encryption key is invalid/missing.
        student = db.get(Student, student_id)
        if student is None:
            raise GoogleOAuthError(f"Student {student_id} not found.", status_code=404)

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=STATE_TTL_MINUTES)
        nonce = secrets.token_urlsafe(32)

        nonce_row = OAuthStateNonce(
            nonce=nonce,
            student_id=student_id,
            expires_at=expires_at,
        )
        db.add(nonce_row)
        db.commit()

        payload = {
            "student_id": student_id,
            "nonce": nonce,
            "exp": int(expires_at.timestamp()),
        }
        payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("utf-8")
        signature = self._sign_state_payload(payload_b64)
        signed_state = f"{payload_b64}.{signature}"

        flow = Flow.from_client_config(
            self._build_client_config(),
            scopes=GOOGLE_CALENDAR_SCOPES,
            redirect_uri=self._settings.google_redirect_uri.strip(),
            autogenerate_code_verifier=False,
        )
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            prompt="consent",
            state=signed_state,
        )
        return auth_url

    def verify_and_consume_state(self, db: Session, state: str) -> int:
        """Verify HMAC signature, expiry, and atomically consume the one-time nonce."""
        if not state or "." not in state:
            raise GoogleOAuthStateError("Malformed OAuth state.")

        payload_b64, provided_sig = state.rsplit(".", 1)
        expected_sig = self._sign_state_payload(payload_b64)
        if not hmac.compare_digest(provided_sig, expected_sig):
            raise GoogleOAuthStateError("Invalid OAuth state signature.")

        try:
            payload_json = base64.urlsafe_b64decode(payload_b64.encode("utf-8")).decode("utf-8")
            payload = json.loads(payload_json)
            student_id = int(payload["student_id"])
            nonce = str(payload["nonce"])
            exp_ts = int(payload["exp"])
        except Exception as exc:
            raise GoogleOAuthStateError("Invalid OAuth state payload.") from exc

        now = datetime.now(timezone.utc)
        if exp_ts < int(now.timestamp()):
            raise GoogleOAuthStateError("OAuth state has expired.")

        # Atomically mark nonce used only if unused and unexpired.
        stmt = (
            update(OAuthStateNonce)
            .where(
                OAuthStateNonce.nonce == nonce,
                OAuthStateNonce.student_id == student_id,
                OAuthStateNonce.used_at.is_(None),
                OAuthStateNonce.expires_at >= now,
            )
            .values(used_at=now)
        )
        result = db.execute(stmt)
        db.commit()

        if result.rowcount != 1:
            raise GoogleOAuthStateError("OAuth state is unknown, expired, or already used.")

        return student_id

    def handle_callback(self, db: Session, code: str, state: str) -> GoogleConnectionStatus:
        """Verify state, exchange authorization code, and store encrypted tokens."""
        student_id = self.verify_and_consume_state(db, state)
        student = db.get(Student, student_id)
        if student is None:
            raise GoogleOAuthError(f"Student {student_id} not found.", status_code=404)

        flow = Flow.from_client_config(
            self._build_client_config(),
            scopes=GOOGLE_CALENDAR_SCOPES,
            redirect_uri=self._settings.google_redirect_uri.strip(),
            autogenerate_code_verifier=False,
        )
        try:
            flow.fetch_token(code=code)
            credentials = flow.credentials
        except Exception as exc:
            raise GoogleOAuthTokenError("Failed to exchange authorization code with Google.") from exc

        if not credentials or not credentials.token:
            raise GoogleOAuthTokenError("Google did not return an access token.")

        expiry = _ensure_utc(credentials.expiry) or (
            datetime.now(timezone.utc) + timedelta(hours=1)
        )
        scopes_list = list(credentials.scopes or GOOGLE_CALENDAR_SCOPES)
        scopes_str = " ".join(scopes_list)

        access_encrypted = self.encrypt_token(credentials.token)
        refresh_encrypted = (
            self.encrypt_token(credentials.refresh_token)
            if credentials.refresh_token
            else None
        )

        existing = db.execute(
            select(GoogleOAuthToken).where(GoogleOAuthToken.student_id == student_id)
        ).scalar_one_or_none()

        if existing is None:
            token_row = GoogleOAuthToken(
                student_id=student_id,
                google_email=None,
                access_token_encrypted=access_encrypted,
                refresh_token_encrypted=refresh_encrypted,
                token_expiry=expiry,
                scopes=scopes_str,
            )
            db.add(token_row)
            db.commit()
            db.refresh(token_row)
        else:
            existing.access_token_encrypted = access_encrypted
            # Preserve previously stored refresh token if Google omitted a replacement.
            if refresh_encrypted is not None:
                existing.refresh_token_encrypted = refresh_encrypted
            existing.token_expiry = expiry
            existing.scopes = scopes_str
            db.commit()
            db.refresh(existing)
            token_row = existing

        return GoogleConnectionStatus(
            connected=True,
            google_email=token_row.google_email,
            token_expiry=_ensure_utc(token_row.token_expiry),
            scopes=scopes_list,
        )

    def get_valid_credentials(self, db: Session, student_id: int) -> Credentials:
        """Return valid Google Credentials, refreshing automatically if expiring within 60s."""
        token_row = db.execute(
            select(GoogleOAuthToken).where(GoogleOAuthToken.student_id == student_id)
        ).scalar_one_or_none()
        if token_row is None:
            raise GoogleOAuthNotConnectedError()

        access_token = self.decrypt_token(token_row.access_token_encrypted)
        refresh_token = (
            self.decrypt_token(token_row.refresh_token_encrypted)
            if token_row.refresh_token_encrypted
            else None
        )
        expiry = _ensure_utc(token_row.token_expiry)
        scopes = [s for s in token_row.scopes.split() if s] or list(GOOGLE_CALENDAR_SCOPES)

        creds = Credentials(
            token=access_token,
            refresh_token=refresh_token,
            token_uri=GOOGLE_TOKEN_URI,
            client_id=self._settings.google_client_id.strip(),
            client_secret=self._settings.google_client_secret.strip(),
            scopes=scopes,
            expiry=expiry.replace(tzinfo=None) if expiry else None,
        )

        now = datetime.now(timezone.utc)
        needs_refresh = expiry is None or expiry <= (now + timedelta(seconds=REFRESH_BUFFER_SECONDS))

        if needs_refresh:
            if not refresh_token:
                raise GoogleOAuthTokenError(
                    "Google access token expired and no refresh token is available."
                )
            try:
                creds.refresh(GoogleAuthRequest())
            except GoogleAuthError as exc:
                raise GoogleOAuthTokenError("Failed to refresh Google OAuth token.") from exc
            except Exception as exc:
                raise GoogleOAuthTokenError("Network error while refreshing Google OAuth token.") from exc

            if not creds.token:
                raise GoogleOAuthTokenError("Google refresh did not return a new access token.")

            new_expiry = _ensure_utc(creds.expiry) or (now + timedelta(hours=1))
            token_row.access_token_encrypted = self.encrypt_token(creds.token)
            if creds.refresh_token:
                token_row.refresh_token_encrypted = self.encrypt_token(creds.refresh_token)
            token_row.token_expiry = new_expiry
            db.commit()

        return creds

    def get_connection_status(self, db: Session, student_id: int) -> GoogleConnectionStatus:
        """Return safe connection status without exposing tokens."""
        token_row = db.execute(
            select(GoogleOAuthToken).where(GoogleOAuthToken.student_id == student_id)
        ).scalar_one_or_none()
        if token_row is None:
            return GoogleConnectionStatus(
                connected=False,
                google_email=None,
                token_expiry=None,
                scopes=[],
            )
        return GoogleConnectionStatus(
            connected=True,
            google_email=token_row.google_email,
            token_expiry=_ensure_utc(token_row.token_expiry),
            scopes=[s for s in token_row.scopes.split() if s],
        )

    def disconnect(self, db: Session, student_id: int) -> bool:
        """Best-effort revoke Google credentials and delete stored token row."""
        token_row = db.execute(
            select(GoogleOAuthToken).where(GoogleOAuthToken.student_id == student_id)
        ).scalar_one_or_none()
        if token_row is None:
            return False

        token_to_revoke: str | None = None
        try:
            if token_row.refresh_token_encrypted:
                token_to_revoke = self.decrypt_token(token_row.refresh_token_encrypted)
            else:
                token_to_revoke = self.decrypt_token(token_row.access_token_encrypted)
        except GoogleOAuthError:
            token_to_revoke = None

        if token_to_revoke:
            try:
                with httpx.Client(timeout=10.0) as client:
                    client.post(GOOGLE_REVOKE_URI, params={"token": token_to_revoke})
            except Exception:
                # Revocation is best-effort; never leak tokens or block local disconnect.
                pass

        db.delete(token_row)
        db.commit()
        return True
