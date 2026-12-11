"""Authentication API routes for Google Sign-In, session inspection, and logout."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import (
    clear_auth_cookies,
    get_auth_service,
    get_current_user,
    set_auth_cookies,
    validate_request_origin,
    verify_csrf,
)
from app.database.session import get_db
from app.models.models import User, UserSession
from app.schemas.auth import (
    AuthUserRead,
    GoogleLoginRequest,
    GoogleLoginResponse,
    LogoutResponse,
    PasswordLoginRequest,
    PasswordRegisterRequest,
)
from app.services.auth_service import AuthError, AuthService

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/google",
    response_model=GoogleLoginResponse,
    dependencies=[Depends(validate_request_origin)],
    summary="Authenticate or register via Google Identity ID token",
)
def google_login(
    payload: GoogleLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> GoogleLoginResponse:
    """Verify Google ID token, upsert user with backend-assigned role, and set session cookies."""
    try:
        result = auth_service.authenticate_with_google(db, payload.credential)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    set_auth_cookies(
        response=response,
        settings=settings,
        raw_session_token=result.session_bundle.raw_token,
        csrf_token=result.session_bundle.csrf_token,
    )
    return GoogleLoginResponse(
        user=AuthUserRead.model_validate(result.user),
        csrf_token=result.session_bundle.csrf_token,
        is_new_user=result.is_new_user,
    )


@router.post(
    "/register",
    response_model=GoogleLoginResponse,
    status_code=201,
    dependencies=[Depends(validate_request_origin)],
    summary="Register a new USER account with name, email, and password",
)
def register_with_password(
    payload: PasswordRegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> GoogleLoginResponse:
    """Register a new USER account with a salted PBKDF2 password hash and set session cookies."""
    try:
        result = auth_service.register_with_password(
            db,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    set_auth_cookies(
        response=response,
        settings=settings,
        raw_session_token=result.session_bundle.raw_token,
        csrf_token=result.session_bundle.csrf_token,
    )
    return GoogleLoginResponse(
        user=AuthUserRead.model_validate(result.user),
        csrf_token=result.session_bundle.csrf_token,
        is_new_user=result.is_new_user,
    )


@router.post(
    "/login",
    response_model=GoogleLoginResponse,
    dependencies=[Depends(validate_request_origin)],
    summary="Sign in with email and password",
)
def login_with_password(
    payload: PasswordLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> GoogleLoginResponse:
    """Authenticate an existing user via email and password and set session cookies."""
    try:
        result = auth_service.login_with_password(
            db,
            email=payload.email,
            password=payload.password,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    set_auth_cookies(
        response=response,
        settings=settings,
        raw_session_token=result.session_bundle.raw_token,
        csrf_token=result.session_bundle.csrf_token,
    )
    return GoogleLoginResponse(
        user=AuthUserRead.model_validate(result.user),
        csrf_token=result.session_bundle.csrf_token,
        is_new_user=result.is_new_user,
    )


@router.get(
    "/me",
    response_model=AuthUserRead,
    summary="Get the currently authenticated user profile",
)
def get_me(
    current_user: User = Depends(get_current_user),
) -> AuthUserRead:
    """Return safe profile details for the authenticated session user."""
    return AuthUserRead.model_validate(current_user)


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Revoke the current session and clear auth cookies",
)
def logout(
    request: Request,
    response: Response,
    _: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> LogoutResponse:
    """Revoke the active server-side session and clear session/CSRF cookies."""
    raw_token = request.cookies.get(settings.auth_cookie_name) or ""
    auth_service.revoke_session(db, raw_token)
    clear_auth_cookies(response=response, settings=settings)
    return LogoutResponse(message="Logged out successfully.")
