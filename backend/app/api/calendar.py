"""Google Calendar OAuth, availability, proposal, and approval-gated event endpoints."""

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import get_current_user, require_student_owner, verify_csrf
from app.database.session import get_db
from app.models.models import CalendarEventProposal, Student, User, UserSession
from app.schemas.calendar import (
    BusyIntervalRead,
    CalendarAuthUrlResponse,
    CalendarAvailabilityResponse,
    CalendarConnectionStatusResponse,
    CalendarDisconnectResponse,
    CalendarEventProposalRead,
    ProposalActionResponse,
    ProposalDecisionRequest,
    ScheduleProposalBatchResponse,
    ScheduleProposalRequest,
    UnschedulableTaskRead,
)
from app.services.calendar_service import CalendarService, CalendarServiceError
from app.services.google_oauth_service import (
    GoogleOAuthConfigError,
    GoogleOAuthError,
    GoogleOAuthService,
    GoogleOAuthStateError,
)

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


def get_oauth_service(
    settings: Settings = Depends(get_settings),
) -> GoogleOAuthService:
    """Dependency provider for GoogleOAuthService."""
    return GoogleOAuthService(settings=settings)


def get_calendar_service(
    oauth_service: GoogleOAuthService = Depends(get_oauth_service),
) -> CalendarService:
    """Dependency provider for CalendarService."""
    return CalendarService(oauth_service=oauth_service)


def _require_student(db: Session, student_id: int, current_user: User) -> Student:
    return require_student_owner(student_id, current_user, db, allow_admin=False)


def _require_owned_proposal(
    db: Session,
    proposal_id: int,
    student_id: int,
) -> CalendarEventProposal:
    proposal = db.get(CalendarEventProposal, proposal_id)
    if proposal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Calendar proposal {proposal_id} not found.",
        )
    if proposal.student_id != student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Calendar proposal does not belong to the specified student.",
        )
    return proposal


def _format_local(dt: datetime, tz_name: str) -> str:
    utc_dt = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("UTC")
    return utc_dt.astimezone(tz).isoformat()


def _build_frontend_redirect(settings: Settings, params: dict[str, str]) -> str:
    base = settings.frontend_base_url.rstrip("/")
    return f"{base}/calendar?{urlencode(params)}"


@router.get(
    "/auth/url",
    response_model=CalendarAuthUrlResponse,
    summary="Generate Google OAuth 2.0 authorization URL",
)
def get_google_auth_url(
    student_id: int = Query(..., gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    oauth_service: GoogleOAuthService = Depends(get_oauth_service),
) -> CalendarAuthUrlResponse:
    """Generate a one-time HMAC-signed Google OAuth consent URL for a student."""
    _require_student(db, student_id, current_user)
    try:
        auth_url = oauth_service.create_authorization_url(db, student_id)
    except GoogleOAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return CalendarAuthUrlResponse(student_id=student_id, authorization_url=auth_url)


@router.get(
    "/auth/callback",
    summary="Handle Google OAuth 2.0 callback",
)
def google_auth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    oauth_service: GoogleOAuthService = Depends(get_oauth_service),
) -> RedirectResponse:
    """Verify OAuth state, exchange code for encrypted tokens, and redirect safely."""
    if error:
        safe_reason = "access_denied" if error == "access_denied" else "oauth_error"
        return RedirectResponse(
            url=_build_frontend_redirect(
                settings, {"calendar_auth": "error", "reason": safe_reason}
            ),
            status_code=status.HTTP_302_FOUND,
        )

    if not code or not state:
        return RedirectResponse(
            url=_build_frontend_redirect(
                settings, {"calendar_auth": "error", "reason": "invalid_request"}
            ),
            status_code=status.HTTP_302_FOUND,
        )

    try:
        oauth_service.handle_callback(db, code=code, state=state)
    except GoogleOAuthStateError:
        return RedirectResponse(
            url=_build_frontend_redirect(
                settings, {"calendar_auth": "error", "reason": "invalid_state"}
            ),
            status_code=status.HTTP_302_FOUND,
        )
    except GoogleOAuthConfigError:
        return RedirectResponse(
            url=_build_frontend_redirect(
                settings, {"calendar_auth": "error", "reason": "not_configured"}
            ),
            status_code=status.HTTP_302_FOUND,
        )
    except GoogleOAuthError:
        return RedirectResponse(
            url=_build_frontend_redirect(
                settings, {"calendar_auth": "error", "reason": "oauth_failed"}
            ),
            status_code=status.HTTP_302_FOUND,
        )

    return RedirectResponse(
        url=_build_frontend_redirect(settings, {"calendar_auth": "success"}),
        status_code=status.HTTP_302_FOUND,
    )


@router.get(
    "/status",
    response_model=CalendarConnectionStatusResponse,
    summary="Get Google Calendar connection status",
)
def get_calendar_status(
    student_id: int = Query(..., gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    oauth_service: GoogleOAuthService = Depends(get_oauth_service),
) -> CalendarConnectionStatusResponse:
    """Return connection metadata for a student without exposing tokens or secrets."""
    _require_student(db, student_id, current_user)
    conn_status = oauth_service.get_connection_status(db, student_id)
    return CalendarConnectionStatusResponse(
        student_id=student_id,
        configured=settings.google_calendar_configured,
        connected=conn_status.connected,
        google_email=conn_status.google_email,
        token_expiry=conn_status.token_expiry,
        scopes=conn_status.scopes,
    )


@router.post(
    "/auth/disconnect",
    response_model=CalendarDisconnectResponse,
    summary="Disconnect Google Calendar credentials",
)
def disconnect_calendar(
    student_id: int = Query(..., gt=0),
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
    oauth_service: GoogleOAuthService = Depends(get_oauth_service),
) -> CalendarDisconnectResponse:
    """Revoke (best-effort) and delete stored Google OAuth credentials for a student."""
    _require_student(db, student_id, auth[0])
    disconnected = oauth_service.disconnect(db, student_id)
    return CalendarDisconnectResponse(student_id=student_id, disconnected=disconnected)


@router.get(
    "/availability",
    response_model=CalendarAvailabilityResponse,
    summary="Read Google Calendar busy intervals via FreeBusy API",
)
def get_calendar_availability(
    student_id: int = Query(..., gt=0),
    time_min: datetime | None = Query(default=None),
    time_max: datetime | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    calendar_service: CalendarService = Depends(get_calendar_service),
) -> CalendarAvailabilityResponse:
    """Return busy intervals only (never private event titles or descriptions)."""
    student = _require_student(db, student_id, current_user)
    now_utc = datetime.now(timezone.utc)
    start_utc = (
        (time_min if time_min.tzinfo else time_min.replace(tzinfo=timezone.utc))
        if time_min is not None
        else now_utc
    )
    end_utc = (
        (time_max if time_max.tzinfo else time_max.replace(tzinfo=timezone.utc))
        if time_max is not None
        else (start_utc + timedelta(days=14))
    )

    if start_utc >= end_utc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="time_min must be earlier than time_max.",
        )

    try:
        intervals = calendar_service.get_busy_intervals(db, student_id, start_utc, end_utc)
    except CalendarServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    tz_name = student.timezone or "UTC"
    return CalendarAvailabilityResponse(
        student_id=student_id,
        timezone=tz_name,
        time_min=start_utc,
        time_max=end_utc,
        busy_intervals=[
            BusyIntervalRead(
                start=b.start,
                end=b.end,
                start_local=_format_local(b.start, tz_name),
                end_local=_format_local(b.end, tz_name),
            )
            for b in intervals
        ],
    )


@router.post(
    "/propose",
    response_model=ScheduleProposalBatchResponse,
    summary="Propose Google Calendar study events for pending tasks",
)
def propose_calendar_schedule(
    payload: ScheduleProposalRequest,
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
    calendar_service: CalendarService = Depends(get_calendar_service),
) -> ScheduleProposalBatchResponse:
    """Generate approval-gated calendar proposals without calling events.insert."""
    student = _require_student(db, payload.student_id, auth[0])
    try:
        batch = calendar_service.propose_schedule(
            db,
            payload.student_id,
            study_start_hour=payload.study_start_hour,
            study_end_hour=payload.study_end_hour,
            session_duration_minutes=payload.session_duration_minutes,
            lookahead_days=payload.lookahead_days,
        )
    except CalendarServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return ScheduleProposalBatchResponse(
        student_id=payload.student_id,
        timezone=student.timezone or "UTC",
        proposals=[CalendarEventProposalRead.model_validate(p) for p in batch.proposals],
        unschedulable_tasks=[
            UnschedulableTaskRead(
                task_id=item.task_id,
                title=item.title,
                reason=item.reason,
            )
            for item in batch.unschedulable_tasks
        ],
        skipped_existing_count=batch.skipped_existing_count,
        execution_id=batch.execution.id,
    )


@router.get(
    "/proposals",
    response_model=list[CalendarEventProposalRead],
    summary="List calendar event proposals for a student",
)
def list_calendar_proposals(
    student_id: int = Query(..., gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CalendarEventProposalRead]:
    """Return all calendar event proposals belonging to a student."""
    _require_student(db, student_id, current_user)
    stmt = (
        select(CalendarEventProposal)
        .where(CalendarEventProposal.student_id == student_id)
        .order_by(CalendarEventProposal.start_time.asc(), CalendarEventProposal.id.asc())
    )
    rows = list(db.execute(stmt).scalars().all())
    return [CalendarEventProposalRead.model_validate(row) for row in rows]


@router.get(
    "/proposals/{proposal_id}",
    response_model=CalendarEventProposalRead,
    summary="Get a single calendar event proposal",
)
def get_calendar_proposal(
    proposal_id: int,
    student_id: int = Query(..., gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventProposalRead:
    """Return a single calendar proposal after checking student association."""
    _require_student(db, student_id, current_user)
    proposal = _require_owned_proposal(db, proposal_id, student_id)
    return CalendarEventProposalRead.model_validate(proposal)


@router.post(
    "/proposals/{proposal_id}/approve",
    response_model=ProposalActionResponse,
    summary="Explicitly approve a proposal and create Google Calendar event",
)
def approve_calendar_proposal(
    proposal_id: int,
    payload: ProposalDecisionRequest,
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
    calendar_service: CalendarService = Depends(get_calendar_service),
) -> ProposalActionResponse:
    """Record explicit Approval and create the Google Calendar event (idempotent)."""
    _require_student(db, payload.student_id, auth[0])
    _require_owned_proposal(db, proposal_id, payload.student_id)

    try:
        result = calendar_service.approve_and_create_event(
            db, proposal_id=proposal_id, student_id=payload.student_id
        )
    except CalendarServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return ProposalActionResponse(
        proposal=CalendarEventProposalRead.model_validate(result.proposal),
        already_created=result.already_created,
        recovered=result.recovered,
    )


@router.post(
    "/proposals/{proposal_id}/reject",
    response_model=ProposalActionResponse,
    summary="Reject a pending calendar event proposal",
)
def reject_calendar_proposal(
    proposal_id: int,
    payload: ProposalDecisionRequest,
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
    calendar_service: CalendarService = Depends(get_calendar_service),
) -> ProposalActionResponse:
    """Reject a calendar event proposal without creating any Google Calendar event."""
    _require_student(db, payload.student_id, auth[0])
    _require_owned_proposal(db, proposal_id, payload.student_id)

    try:
        proposal = calendar_service.reject_proposal(
            db, proposal_id=proposal_id, student_id=payload.student_id
        )
    except CalendarServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return ProposalActionResponse(
        proposal=CalendarEventProposalRead.model_validate(proposal),
        already_created=False,
        recovered=False,
    )
