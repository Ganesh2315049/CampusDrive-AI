"""Google Calendar scheduling, proposal, approval-gated creation, and 409 recovery service."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import (
    AgentExecution,
    Approval,
    CalendarEventProposal,
    PreparationTask,
    Student,
)
from app.services.google_oauth_service import GoogleOAuthError, GoogleOAuthService

EVENT_ID_PATTERN = re.compile(r"^[a-v0-9]{5,1024}$")
CALENDAR_TASK_NAME = "google_calendar_sync"


class CalendarServiceError(Exception):
    """Base exception for Google Calendar service errors."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class CalendarValidationError(CalendarServiceError):
    """Raised when proposal or scheduling input is invalid."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message, status_code=status_code)


class CalendarApprovalRequiredError(CalendarServiceError):
    """Raised when attempting to create an event without explicit approval."""

    def __init__(
        self,
        message: str = "Explicit student approval is required before creating a Google Calendar event.",
    ) -> None:
        super().__init__(message, status_code=409)


class CalendarTimeoutError(CalendarServiceError):
    """Raised when a Google Calendar API request times out."""

    def __init__(self, message: str = "Google Calendar API request timed out.") -> None:
        super().__init__(message, status_code=504)


class CalendarAPIError(CalendarServiceError):
    """Raised when Google Calendar API returns an error."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message, status_code=status_code)


@dataclass(frozen=True)
class BusyInterval:
    """UTC busy time interval returned by Google Calendar FreeBusy API."""

    start: datetime
    end: datetime


@dataclass(frozen=True)
class UnschedulableTask:
    """Represents a pending task for which no suitable slot could be found."""

    task_id: int
    title: str
    reason: str


@dataclass(frozen=True)
class ProposalBatchResult:
    """Summary of a calendar proposal generation run."""

    proposals: list[CalendarEventProposal]
    unschedulable_tasks: list[UnschedulableTask]
    skipped_existing_count: int
    execution: AgentExecution


@dataclass(frozen=True)
class EventCreationResult:
    """Result of an approval-gated Google Calendar event creation."""

    proposal: CalendarEventProposal
    already_created: bool
    recovered: bool


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _parse_rfc3339(value: str) -> datetime:
    return _ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


def _intervals_overlap(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


class CalendarService:
    """Coordinates FreeBusy availability, study slot proposals, and approval-gated event creation."""

    def __init__(self, oauth_service: GoogleOAuthService | None = None) -> None:
        self._oauth = oauth_service or GoogleOAuthService()

    @staticmethod
    def generate_deterministic_event_id(student_id: int, preparation_task_id: int) -> str:
        """Generate and validate a deterministic base32hex Google Calendar event ID."""
        digest = hashlib.sha256(
            f"student:{student_id}:task:{preparation_task_id}".encode("utf-8")
        ).hexdigest()[:32]
        event_id = f"cdai{digest}"
        if not EVENT_ID_PATTERN.fullmatch(event_id):
            raise CalendarValidationError("Generated deterministic event ID is invalid.", status_code=500)
        return event_id

    @staticmethod
    def _build_calendar_client(credentials: Any) -> Any:
        return build("calendar", "v3", credentials=credentials, cache_discovery=False)

    @staticmethod
    def _log_execution(
        db: Session,
        *,
        status: str,
        input_data: dict[str, Any],
        output_data: dict[str, Any],
    ) -> AgentExecution:
        raw_sid = input_data.get("student_id")
        student_id_val = int(raw_sid) if isinstance(raw_sid, int) else None
        execution = AgentExecution(
            student_id=student_id_val,
            task_name=CALENDAR_TASK_NAME,
            status=status,
            input_summary=json.dumps(input_data, default=str),
            output_summary=json.dumps(output_data, default=str),
        )
        db.add(execution)
        db.flush()
        return execution

    def get_busy_intervals(
        self,
        db: Session,
        student_id: int,
        time_min: datetime,
        time_max: datetime,
    ) -> list[BusyInterval]:
        """Query Google Calendar FreeBusy API for primary calendar busy intervals only."""
        start_utc = _ensure_utc(time_min)
        end_utc = _ensure_utc(time_max)
        if start_utc >= end_utc:
            raise CalendarValidationError("time_min must be earlier than time_max.")

        try:
            creds = self._oauth.get_valid_credentials(db, student_id)
        except GoogleOAuthError as exc:
            raise CalendarServiceError(exc.message, status_code=exc.status_code) from exc

        service = self._build_calendar_client(creds)
        body = {
            "timeMin": start_utc.isoformat(),
            "timeMax": end_utc.isoformat(),
            "items": [{"id": "primary"}],
        }

        try:
            response = service.freebusy().query(body=body).execute()
        except TimeoutError as exc:
            raise CalendarTimeoutError("Google Calendar FreeBusy request timed out.") from exc
        except HttpError as exc:
            status_code = getattr(exc.resp, "status", 502) if getattr(exc, "resp", None) else 502
            raise CalendarAPIError(
                f"Google Calendar FreeBusy API failed with HTTP {status_code}.",
                status_code=502 if status_code >= 500 else status_code,
            ) from exc
        except Exception as exc:
            raise CalendarAPIError("Unexpected error querying Google Calendar FreeBusy API.") from exc

        raw_busy = response.get("calendars", {}).get("primary", {}).get("busy", [])
        intervals: list[BusyInterval] = []
        for item in raw_busy:
            start_str = item.get("start")
            end_str = item.get("end")
            if start_str and end_str:
                intervals.append(
                    BusyInterval(
                        start=_parse_rfc3339(start_str),
                        end=_parse_rfc3339(end_str),
                    )
                )
        return intervals

    def _find_study_slot(
        self,
        *,
        now_utc: datetime,
        time_max_utc: datetime,
        due_date_utc: datetime | None,
        student_tz: ZoneInfo,
        busy_intervals: list[BusyInterval],
        study_start_hour: int,
        study_end_hour: int,
        duration_minutes: int,
    ) -> tuple[datetime, datetime] | None:
        """Find the earliest free study slot in the student's IANA timezone before due_date."""
        effective_end = min(time_max_utc, due_date_utc) if due_date_utc else time_max_utc
        if effective_end <= now_utc:
            return None

        duration = timedelta(minutes=duration_minutes)
        local_start_date = now_utc.astimezone(student_tz).date()
        local_end_date = effective_end.astimezone(student_tz).date()

        current_date = local_start_date
        while current_date <= local_end_date:
            window_start_local = datetime.combine(
                current_date, time(hour=study_start_hour, minute=0), tzinfo=student_tz
            )
            window_end_local = datetime.combine(
                current_date, time(hour=study_end_hour, minute=0), tzinfo=student_tz
            )

            candidate_local = window_start_local
            while candidate_local + duration <= window_end_local:
                cand_start_utc = candidate_local.astimezone(timezone.utc)
                cand_end_utc = (candidate_local + duration).astimezone(timezone.utc)

                if cand_start_utc >= now_utc and cand_end_utc <= effective_end:
                    has_conflict = any(
                        _intervals_overlap(cand_start_utc, cand_end_utc, b.start, b.end)
                        for b in busy_intervals
                    )
                    if not has_conflict:
                        return cand_start_utc, cand_end_utc

                candidate_local += duration

            current_date += timedelta(days=1)

        return None

    def propose_schedule(
        self,
        db: Session,
        student_id: int,
        *,
        study_start_hour: int = 18,
        study_end_hour: int = 21,
        session_duration_minutes: int = 60,
        lookahead_days: int = 14,
        now: datetime | None = None,
    ) -> ProposalBatchResult:
        """Convert pending PreparationTasks into approval-gated CalendarEventProposals."""
        if not (0 <= study_start_hour < study_end_hour <= 24):
            raise CalendarValidationError("study_start_hour must be less than study_end_hour (0-24).")
        if session_duration_minutes <= 0:
            raise CalendarValidationError("session_duration_minutes must be positive.")

        student = db.get(Student, student_id)
        if student is None:
            raise CalendarValidationError(f"Student {student_id} not found.", status_code=404)

        student_tz_name = student.timezone or "UTC"
        try:
            student_tz = ZoneInfo(student_tz_name)
        except Exception as exc:
            raise CalendarValidationError(f"Invalid student timezone '{student_tz_name}'.") from exc

        now_utc = _ensure_utc(now or datetime.now(timezone.utc))
        time_max_utc = now_utc + timedelta(days=lookahead_days)

        pending_tasks = list(
            db.execute(
                select(PreparationTask)
                .where(
                    PreparationTask.student_id == student_id,
                    PreparationTask.status != "completed",
                    PreparationTask.google_event_id.is_(None),
                )
                .order_by(PreparationTask.due_date.asc(), PreparationTask.id.asc())
            )
            .scalars()
            .all()
        )

        # Query FreeBusy once for the whole lookahead window.
        try:
            busy_intervals = self.get_busy_intervals(db, student_id, now_utc, time_max_utc)
        except CalendarServiceError as exc:
            self._log_execution(
                db,
                status="failed",
                input_data={"action": "propose_schedule", "student_id": student_id},
                output_data={"error": exc.message},
            )
            db.commit()
            raise

        created_proposals: list[CalendarEventProposal] = []
        unschedulable: list[UnschedulableTask] = []
        skipped_existing_count = 0

        for task in pending_tasks:
            existing_proposal = db.execute(
                select(CalendarEventProposal).where(
                    CalendarEventProposal.preparation_task_id == task.id
                )
            ).scalar_one_or_none()
            if existing_proposal is not None:
                skipped_existing_count += 1
                continue

            due_utc = _ensure_utc(task.due_date) if task.due_date else None
            slot = self._find_study_slot(
                now_utc=now_utc,
                time_max_utc=time_max_utc,
                due_date_utc=due_utc,
                student_tz=student_tz,
                busy_intervals=busy_intervals,
                study_start_hour=study_start_hour,
                study_end_hour=study_end_hour,
                duration_minutes=session_duration_minutes,
            )

            if slot is None:
                reason = (
                    "Task due date is in the past."
                    if (due_utc is not None and due_utc <= now_utc)
                    else "No free study slot available before task due date."
                )
                unschedulable.append(
                    UnschedulableTask(task_id=task.id, title=task.title, reason=reason)
                )
                continue

            slot_start_utc, slot_end_utc = slot
            busy_intervals.append(BusyInterval(start=slot_start_utc, end=slot_end_utc))

            deterministic_id = self.generate_deterministic_event_id(student_id, task.id)
            local_start = slot_start_utc.astimezone(student_tz).strftime("%Y-%m-%d %H:%M %Z")

            approval = Approval(
                student_id=student_id,
                action_type="google_calendar_event_creation",
                action_description=(
                    f"Create Google Calendar study event for '{task.title}' "
                    f"at {local_start} ({student_tz_name})."
                ),
                status="pending",
            )
            db.add(approval)
            db.flush()

            proposal = CalendarEventProposal(
                student_id=student_id,
                preparation_task_id=task.id,
                approval_id=approval.id,
                deterministic_event_id=deterministic_id,
                summary=f"Study: {task.title}"[:255],
                description=task.description or "",
                start_time=slot_start_utc,
                end_time=slot_end_utc,
                timezone=student_tz_name,
                status="pending_approval",
            )
            db.add(proposal)
            db.flush()
            created_proposals.append(proposal)

        execution = self._log_execution(
            db,
            status="completed",
            input_data={"action": "propose_schedule", "student_id": student_id},
            output_data={
                "proposals_created": len(created_proposals),
                "skipped_existing": skipped_existing_count,
                "unschedulable_count": len(unschedulable),
            },
        )
        db.commit()
        for prop in created_proposals:
            db.refresh(prop)
        db.refresh(execution)

        return ProposalBatchResult(
            proposals=created_proposals,
            unschedulable_tasks=unschedulable,
            skipped_existing_count=skipped_existing_count,
            execution=execution,
        )

    def _get_owned_proposal(
        self, db: Session, proposal_id: int, student_id: int
    ) -> CalendarEventProposal:
        proposal = db.get(CalendarEventProposal, proposal_id)
        if proposal is None or proposal.student_id != student_id:
            raise CalendarValidationError(
                f"Calendar proposal {proposal_id} not found for student {student_id}.",
                status_code=404,
            )
        return proposal

    def approve_and_create_event(
        self,
        db: Session,
        proposal_id: int,
        student_id: int,
    ) -> EventCreationResult:
        """Record explicit Approval and create the Google Calendar event."""
        proposal = self._get_owned_proposal(db, proposal_id, student_id)

        if proposal.status == "created" and proposal.google_event_id:
            return EventCreationResult(proposal=proposal, already_created=True, recovered=False)

        if proposal.status == "rejected":
            raise CalendarValidationError(
                "Cannot approve a rejected calendar event proposal.",
                status_code=409,
            )

        approval = db.get(Approval, proposal.approval_id) if proposal.approval_id else None
        if approval is None:
            raise CalendarApprovalRequiredError("Linked approval record is missing.")
        if approval.status == "rejected":
            raise CalendarValidationError("Linked approval has been rejected.", status_code=409)

        approval.status = "approved"
        db.flush()
        return self.create_event_for_approved_proposal(db, proposal_id, student_id)

    def create_event_for_approved_proposal(
        self,
        db: Session,
        proposal_id: int,
        student_id: int,
    ) -> EventCreationResult:
        """Create Google Calendar event only if linked Approval is explicitly approved."""
        proposal = self._get_owned_proposal(db, proposal_id, student_id)

        if proposal.status == "created" and proposal.google_event_id:
            return EventCreationResult(proposal=proposal, already_created=True, recovered=False)

        if proposal.status == "rejected":
            raise CalendarValidationError(
                "Cannot create event for a rejected proposal.",
                status_code=409,
            )

        approval = db.get(Approval, proposal.approval_id) if proposal.approval_id else None
        if approval is None or approval.status != "approved":
            raise CalendarApprovalRequiredError()

        task = db.get(PreparationTask, proposal.preparation_task_id)
        if task is not None and task.google_event_id:
            proposal.google_event_id = task.google_event_id
            proposal.status = "created"
            db.commit()
            return EventCreationResult(proposal=proposal, already_created=True, recovered=False)

        try:
            creds = self._oauth.get_valid_credentials(db, student_id)
        except GoogleOAuthError as exc:
            proposal.status = "failed"
            proposal.error_message = exc.message
            self._log_execution(
                db,
                status="failed",
                input_data={"action": "create_event", "proposal_id": proposal.id, "student_id": student_id},
                output_data={"error": exc.message},
            )
            db.commit()
            raise CalendarServiceError(exc.message, status_code=exc.status_code) from exc

        service = self._build_calendar_client(creds)
        event_body = {
            "id": proposal.deterministic_event_id,
            "summary": proposal.summary,
            "description": proposal.description,
            "start": {
                "dateTime": _ensure_utc(proposal.start_time).isoformat(),
                "timeZone": proposal.timezone,
            },
            "end": {
                "dateTime": _ensure_utc(proposal.end_time).isoformat(),
                "timeZone": proposal.timezone,
            },
        }

        recovered = False
        try:
            created_event = service.events().insert(calendarId="primary", body=event_body).execute()
        except TimeoutError as exc:
            proposal.status = "failed"
            proposal.error_message = "Google Calendar event creation timed out."
            self._log_execution(
                db,
                status="failed",
                input_data={
                    "action": "create_event",
                    "proposal_id": proposal.id,
                    "deterministic_event_id": proposal.deterministic_event_id,
                },
                output_data={"error": proposal.error_message},
            )
            db.commit()
            raise CalendarTimeoutError(proposal.error_message) from exc
        except HttpError as exc:
            http_status = getattr(exc.resp, "status", 502) if getattr(exc, "resp", None) else 502
            if http_status == 409:
                # Event already exists on Google Calendar with this deterministic ID; recover it.
                try:
                    created_event = (
                        service.events()
                        .get(calendarId="primary", eventId=proposal.deterministic_event_id)
                        .execute()
                    )
                    recovered = True
                except Exception as recover_exc:
                    proposal.status = "failed"
                    proposal.error_message = "409 conflict occurred and recovery lookup failed."
                    self._log_execution(
                        db,
                        status="failed",
                        input_data={
                            "action": "recover_409",
                            "proposal_id": proposal.id,
                            "deterministic_event_id": proposal.deterministic_event_id,
                        },
                        output_data={"error": proposal.error_message},
                    )
                    db.commit()
                    raise CalendarAPIError(proposal.error_message) from recover_exc
            else:
                proposal.status = "failed"
                proposal.error_message = f"Google Calendar API returned HTTP {http_status}."
                self._log_execution(
                    db,
                    status="failed",
                    input_data={
                        "action": "create_event",
                        "proposal_id": proposal.id,
                        "deterministic_event_id": proposal.deterministic_event_id,
                    },
                    output_data={"error": proposal.error_message},
                )
                db.commit()
                raise CalendarAPIError(
                    proposal.error_message,
                    status_code=502 if http_status >= 500 else http_status,
                ) from exc
        except Exception as exc:
            proposal.status = "failed"
            proposal.error_message = "Unexpected error calling Google Calendar API."
            self._log_execution(
                db,
                status="failed",
                input_data={"action": "create_event", "proposal_id": proposal.id},
                output_data={"error": proposal.error_message},
            )
            db.commit()
            raise CalendarAPIError(proposal.error_message) from exc

        google_id = created_event.get("id") or proposal.deterministic_event_id
        html_link = created_event.get("htmlLink")

        proposal.google_event_id = google_id
        proposal.google_event_link = html_link
        proposal.status = "created"
        proposal.error_message = None

        if task is not None:
            task.google_event_id = google_id

        self._log_execution(
            db,
            status="completed",
            input_data={
                "action": "recovered_from_409" if recovered else "create_event",
                "proposal_id": proposal.id,
                "student_id": student_id,
            },
            output_data={
                "google_event_id": google_id,
                "recovered": recovered,
            },
        )
        db.commit()
        db.refresh(proposal)
        return EventCreationResult(proposal=proposal, already_created=False, recovered=recovered)

    def reject_proposal(
        self,
        db: Session,
        proposal_id: int,
        student_id: int,
    ) -> CalendarEventProposal:
        """Reject a pending calendar proposal and record the decision."""
        proposal = self._get_owned_proposal(db, proposal_id, student_id)
        if proposal.status == "created":
            raise CalendarValidationError(
                "Cannot reject a proposal whose Google Calendar event was already created.",
                status_code=409,
            )

        proposal.status = "rejected"
        if proposal.approval_id:
            approval = db.get(Approval, proposal.approval_id)
            if approval is not None:
                approval.status = "rejected"

        self._log_execution(
            db,
            status="completed",
            input_data={"action": "reject_proposal", "proposal_id": proposal.id, "student_id": student_id},
            output_data={"status": "rejected"},
        )
        db.commit()
        db.refresh(proposal)
        return proposal
