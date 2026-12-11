"""Google Identity authentication, exact admin allowlisting, and session management."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import id_token as google_id_token
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.models import Student, User, UserSession

VALID_GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
ADMIN_ROLE = "ADMIN"
USER_ROLE = "USER"


class AuthError(Exception):
    """Base exception for authentication and session errors."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class AuthConfigError(AuthError):
    """Raised when Google Sign-In configuration is missing."""

    def __init__(self, message: str = "Google Sign-In is not configured on the server.") -> None:
        super().__init__(message, status_code=503)


class InvalidGoogleTokenError(AuthError):
    """Raised when a Google ID token is invalid, expired, or unverified."""

    def __init__(self, message: str = "Invalid or expired Google ID token.") -> None:
        super().__init__(message, status_code=401)


class InactiveUserError(AuthError):
    """Raised when an inactive user attempts to authenticate or use a session."""

    def __init__(self, message: str = "User account is inactive.") -> None:
        super().__init__(message, status_code=403)


class InvalidSessionError(AuthError):
    """Raised when a session token is missing, expired, or revoked."""

    def __init__(self, message: str = "Invalid or expired session.") -> None:
        super().__init__(message, status_code=401)


class InvalidCredentialsError(AuthError):
    """Raised when email/password login fails."""

    def __init__(self, message: str = "Invalid email or password.") -> None:
        super().__init__(message, status_code=401)


class RegistrationConflictError(AuthError):
    """Raised when registering with an already-used or reserved email."""

    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message, status_code=status_code)


PBKDF2_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt_hex = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_hex}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, iter_str, salt_hex, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


@dataclass(frozen=True)
class VerifiedGoogleIdentity:
    """Verified identity claims extracted from a Google ID token."""

    google_sub: str
    email: str
    full_name: str
    avatar_url: str | None


@dataclass(frozen=True)
class SessionBundle:
    """Created session record paired with plaintext cookies (never stored in DB)."""

    session: UserSession
    raw_token: str
    csrf_token: str


@dataclass(frozen=True)
class AuthResult:
    """Result of a successful Google login/registration."""

    user: User
    session_bundle: SessionBundle
    is_new_user: bool


def _ensure_utc(dt: datetime | None) -> datetime | None:
    """Attach UTC timezone to naive datetimes loaded from SQLite."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def hash_session_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of an opaque session token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class AuthService:
    """Handles Google ID token verification, RBAC role assignment, and server-side sessions."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def resolve_role(self, normalized_email: str) -> str:
        """Assign ADMIN only to the exact allowlisted email; USER to all others."""
        admin_email = (self._settings.admin_email or "2315049@nec.edu.in").strip().lower()
        return ADMIN_ROLE if normalized_email == admin_email else USER_ROLE

    def verify_google_id_token(self, raw_token: str) -> VerifiedGoogleIdentity:
        """Verify a Google ID token and return normalized identity claims."""
        if not self._settings.google_auth_configured:
            raise AuthConfigError()

        token_str = (raw_token or "").strip()
        if not token_str:
            raise InvalidGoogleTokenError("Google ID token is required.")

        client_id = self._settings.google_client_id.strip()
        try:
            claims: dict[str, Any] = google_id_token.verify_oauth2_token(
                token_str,
                GoogleAuthRequest(),
                client_id,
            )
        except Exception as exc:
            raise InvalidGoogleTokenError("Failed to verify Google ID token.") from exc

        issuer = claims.get("iss")
        if issuer not in VALID_GOOGLE_ISSUERS:
            raise InvalidGoogleTokenError("Invalid Google token issuer.")

        audience = claims.get("aud")
        if audience != client_id:
            raise InvalidGoogleTokenError("Google token audience mismatch.")

        if claims.get("email_verified") is not True:
            raise InvalidGoogleTokenError("Google account email is not verified.")

        sub = str(claims.get("sub") or "").strip()
        raw_email = str(claims.get("email") or "").strip()
        if not sub or not raw_email:
            raise InvalidGoogleTokenError("Google token missing required identity claims.")

        normalized_email = raw_email.lower()
        full_name = str(claims.get("name") or normalized_email.split("@")[0]).strip()
        avatar_url_raw = claims.get("picture")
        avatar_url = str(avatar_url_raw).strip() if avatar_url_raw else None

        return VerifiedGoogleIdentity(
            google_sub=sub,
            email=normalized_email,
            full_name=full_name,
            avatar_url=avatar_url,
        )

    def _link_matching_unclaimed_student(self, db: Session, user: User) -> None:
        """Link an unclaimed Student record only if its normalized email matches the verified user."""
        if user.student is not None:
            return

        existing_student = db.execute(
            select(Student).where(
                func.lower(Student.email) == user.email.lower(),
                Student.user_id.is_(None),
            )
        ).scalar_one_or_none()
        if existing_student is not None:
            existing_student.user_id = user.id

    def get_or_register_user(
        self,
        db: Session,
        identity: VerifiedGoogleIdentity,
        *,
        now: datetime | None = None,
    ) -> tuple[User, bool]:
        """Find or register a User from verified Google claims and enforce backend role."""
        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        assert now_utc is not None

        assigned_role = self.resolve_role(identity.email)

        user = db.execute(
            select(User).where(User.google_sub == identity.google_sub)
        ).scalar_one_or_none()

        is_new_user = False
        if user is None:
            user = db.execute(
                select(User).where(func.lower(User.email) == identity.email)
            ).scalar_one_or_none()

        if user is None:
            is_new_user = True
            user = User(
                email=identity.email,
                google_sub=identity.google_sub,
                full_name=identity.full_name,
                avatar_url=identity.avatar_url,
                role=assigned_role,
                is_active=True,
                created_at=now_utc,
                last_login_at=now_utc,
            )
            db.add(user)
            db.flush()
        else:
            if not user.is_active:
                raise InactiveUserError()
            user.google_sub = identity.google_sub
            user.email = identity.email
            user.full_name = identity.full_name
            user.avatar_url = identity.avatar_url
            user.role = assigned_role
            user.last_login_at = now_utc

        self._link_matching_unclaimed_student(db, user)
        db.commit()
        db.refresh(user)
        return user, is_new_user

    def create_session(
        self,
        db: Session,
        user: User,
        *,
        now: datetime | None = None,
    ) -> SessionBundle:
        """Create a server-side session storing only the SHA-256 hash of the session token."""
        if not user.is_active:
            raise InactiveUserError()

        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        assert now_utc is not None

        raw_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_hex(32)
        token_hash = hash_session_token(raw_token)
        ttl_hours = max(1, int(self._settings.session_ttl_hours or 24))
        expires_at = now_utc + timedelta(hours=ttl_hours)

        session = UserSession(
            session_token_hash=token_hash,
            csrf_token=csrf_token,
            user_id=user.id,
            expires_at=expires_at,
            created_at=now_utc,
            last_seen_at=now_utc,
        )
        db.add(session)
        db.commit()
        db.refresh(session)

        return SessionBundle(
            session=session,
            raw_token=raw_token,
            csrf_token=csrf_token,
        )

    def validate_session(
        self,
        db: Session,
        raw_token: str,
        *,
        now: datetime | None = None,
    ) -> tuple[User, UserSession]:
        """Validate an opaque session token and return the active User and UserSession."""
        token_str = (raw_token or "").strip()
        if not token_str:
            raise InvalidSessionError("Session token is missing.")

        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        assert now_utc is not None

        token_hash = hash_session_token(token_str)
        session = db.execute(
            select(UserSession).where(UserSession.session_token_hash == token_hash)
        ).scalar_one_or_none()
        if session is None:
            raise InvalidSessionError()

        if session.revoked_at is not None:
            raise InvalidSessionError("Session has been revoked.")

        expires_at = _ensure_utc(session.expires_at)
        if expires_at is None or expires_at <= now_utc:
            raise InvalidSessionError("Session has expired.")

        user = db.get(User, session.user_id)
        if user is None:
            raise InvalidSessionError("Session user not found.")
        if not user.is_active:
            raise InactiveUserError()

        session.last_seen_at = now_utc
        db.commit()
        db.refresh(session)
        return user, session

    def revoke_session(
        self,
        db: Session,
        raw_token: str,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Revoke a single session by its raw opaque token."""
        token_str = (raw_token or "").strip()
        if not token_str:
            return False

        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        assert now_utc is not None

        token_hash = hash_session_token(token_str)
        session = db.execute(
            select(UserSession).where(UserSession.session_token_hash == token_hash)
        ).scalar_one_or_none()
        if session is None or session.revoked_at is not None:
            return False

        session.revoked_at = now_utc
        db.commit()
        return True

    def revoke_all_user_sessions(
        self,
        db: Session,
        user_id: int,
        *,
        now: datetime | None = None,
    ) -> int:
        """Revoke all active sessions belonging to a user."""
        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        assert now_utc is not None

        result = db.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now_utc)
        )
        db.commit()
        return int(result.rowcount or 0)

    def authenticate_with_google(
        self,
        db: Session,
        raw_id_token: str,
        *,
        now: datetime | None = None,
    ) -> AuthResult:
        """Verify Google ID token, register/update user with backend role, and issue session."""
        identity = self.verify_google_id_token(raw_id_token)
        user, is_new_user = self.get_or_register_user(db, identity, now=now)
        session_bundle = self.create_session(db, user, now=now)
        return AuthResult(
            user=user,
            session_bundle=session_bundle,
            is_new_user=is_new_user,
        )

    def register_with_password(
        self,
        db: Session,
        *,
        full_name: str,
        email: str,
        password: str,
        now: datetime | None = None,
    ) -> AuthResult:
        """Register a new USER account with email + hashed password and issue a session."""
        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        assert now_utc is not None

        normalized_email = email.strip().lower()
        clean_name = full_name.strip()
        if not clean_name:
            raise RegistrationConflictError("Full name is required.", status_code=422)
        if len(password) < 8:
            raise RegistrationConflictError(
                "Password must be at least 8 characters long.", status_code=422
            )

        admin_email = (self._settings.admin_email or "2315049@nec.edu.in").strip().lower()
        if normalized_email == admin_email:
            raise RegistrationConflictError(
                "Admin account must sign in with verified Google Identity.",
                status_code=403,
            )

        existing = db.execute(
            select(User).where(func.lower(User.email) == normalized_email)
        ).scalar_one_or_none()
        if existing is not None:
            raise RegistrationConflictError(
                "An account with this email already exists. Please sign in instead.",
                status_code=409,
            )

        user = User(
            email=normalized_email,
            google_sub=None,
            password_hash=hash_password(password),
            full_name=clean_name,
            avatar_url=None,
            role=USER_ROLE,
            is_active=True,
            created_at=now_utc,
            last_login_at=now_utc,
        )
        db.add(user)
        db.flush()
        db.commit()
        db.refresh(user)

        session_bundle = self.create_session(db, user, now=now_utc)
        return AuthResult(user=user, session_bundle=session_bundle, is_new_user=True)

    def login_with_password(
        self,
        db: Session,
        *,
        email: str,
        password: str,
        now: datetime | None = None,
    ) -> AuthResult:
        """Authenticate an existing user with email + password and issue a session."""
        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        assert now_utc is not None

        normalized_email = email.strip().lower()
        user = db.execute(
            select(User).where(func.lower(User.email) == normalized_email)
        ).scalar_one_or_none()

        if user is None or not user.password_hash or not verify_password(password, user.password_hash):
            raise InvalidCredentialsError()

        if not user.is_active:
            raise InactiveUserError()

        user.last_login_at = now_utc
        db.commit()
        db.refresh(user)

        session_bundle = self.create_session(db, user, now=now_utc)
        return AuthResult(user=user, session_bundle=session_bundle, is_new_user=False)
