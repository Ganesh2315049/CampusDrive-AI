"""Pydantic schemas for Google Calendar OAuth, availability, proposals, and approvals."""

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _to_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _format_in_timezone(dt: datetime, tz_name: str) -> str:
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("UTC")
    return _to_utc(dt).astimezone(tz).isoformat()


class CalendarAuthUrlResponse(BaseModel):
    """Response containing the Google OAuth 2.0 consent URL."""

    student_id: int
    authorization_url: str


class CalendarConnectionStatusResponse(BaseModel):
    """Safe Google Calendar connection status without exposing tokens or secrets."""

    student_id: int
    configured: bool
    connected: bool
    google_email: str | None = None
    token_expiry: datetime | None = None
    scopes: list[str] = Field(default_factory=list)


class CalendarDisconnectResponse(BaseModel):
    """Response after disconnecting Google Calendar credentials."""

    student_id: int
    disconnected: bool


class BusyIntervalRead(BaseModel):
    """Single busy interval from FreeBusy API (no private event details)."""

    start: datetime
    end: datetime
    start_local: str | None = None
    end_local: str | None = None


class CalendarAvailabilityResponse(BaseModel):
    """Busy intervals for a student's primary calendar in a date range."""

    student_id: int
    timezone: str
    time_min: datetime
    time_max: datetime
    busy_intervals: list[BusyIntervalRead] = Field(default_factory=list)


class ScheduleProposalRequest(BaseModel):
    """Request to propose study schedule events for pending preparation tasks."""

    student_id: int = Field(..., gt=0)
    study_start_hour: int = Field(default=18, ge=0, le=23)
    study_end_hour: int = Field(default=21, ge=1, le=24)
    session_duration_minutes: int = Field(default=60, ge=15, le=240)
    lookahead_days: int = Field(default=14, ge=1, le=60)

    @model_validator(mode="after")
    def validate_study_window(self) -> "ScheduleProposalRequest":
        if self.study_start_hour >= self.study_end_hour:
            raise ValueError("study_start_hour must be less than study_end_hour")
        return self


class CalendarEventProposalRead(BaseModel):
    """Public representation of a CalendarEventProposal record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    student_id: int
    preparation_task_id: int
    approval_id: int | None = None
    deterministic_event_id: str
    summary: str
    description: str
    start_time: datetime
    end_time: datetime
    start_time_local: str | None = None
    end_time_local: str | None = None
    timezone: str
    status: str
    google_event_id: str | None = None
    google_event_link: str | None = None
    error_message: str | None = None
    created_at: datetime

    @field_validator("timezone", mode="before")
    @classmethod
    def validate_iana_timezone(cls, value: Any) -> str:
        tz = str(value or "UTC").strip() or "UTC"
        try:
            ZoneInfo(tz)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: '{tz}'") from exc
        return tz

    @field_validator("start_time", "end_time", "created_at", mode="before")
    @classmethod
    def ensure_utc_datetime(cls, value: Any) -> datetime:
        if isinstance(value, datetime):
            return _to_utc(value)
        return value

    @model_validator(mode="after")
    def populate_local_times(self) -> "CalendarEventProposalRead":
        if self.start_time_local is None:
            self.start_time_local = _format_in_timezone(self.start_time, self.timezone)
        if self.end_time_local is None:
            self.end_time_local = _format_in_timezone(self.end_time, self.timezone)
        return self


class UnschedulableTaskRead(BaseModel):
    """Task that could not be scheduled within the requested window."""

    task_id: int
    title: str
    reason: str


class ScheduleProposalBatchResponse(BaseModel):
    """Response from generating calendar event proposals."""

    student_id: int
    timezone: str
    proposals: list[CalendarEventProposalRead] = Field(default_factory=list)
    unschedulable_tasks: list[UnschedulableTaskRead] = Field(default_factory=list)
    skipped_existing_count: int
    execution_id: int


class ProposalDecisionRequest(BaseModel):
    """Request payload to approve or reject a calendar event proposal."""

    student_id: int = Field(..., gt=0)


class ProposalActionResponse(BaseModel):
    """Response after approving or rejecting a calendar event proposal."""

    proposal: CalendarEventProposalRead
    already_created: bool = False
    recovered: bool = False
