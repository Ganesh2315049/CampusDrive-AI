"""Pydantic schemas for core CampusDrive AI domain entities."""

import json
from datetime import date, datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_optional_str(value: Any) -> str | None:
    """Normalize empty or whitespace-only strings to None."""
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return str(value).strip() or None


def _parse_skills(value: Any) -> list[str]:
    """Normalize skills from JSON string, comma-separated string, or list."""
    if value is None:
        return []
    items: list[Any]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                loaded = json.loads(stripped)
                items = loaded if isinstance(loaded, list) else [stripped]
            except json.JSONDecodeError:
                items = stripped.split(",")
        else:
            items = stripped.split(",")
    elif isinstance(value, list):
        items = value
    else:
        raise ValueError("required_skills must be a list of strings")

    seen: set[str] = set()
    cleaned: list[str] = []
    for item in items:
        skill = str(item).strip()
        if skill and skill.lower() not in seen:
            seen.add(skill.lower())
            cleaned.append(skill)
    return cleaned


def _parse_optional_datetime(value: Any) -> datetime | None:
    """Parse ISO-8601 date or datetime strings into timezone-aware UTC datetimes."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        normalized = stripped.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise ValueError(f"Invalid ISO date/datetime format: '{value}'") from exc
    raise ValueError("Date value must be an ISO-8601 string or null")


class StudentRead(BaseModel):
    """Public representation of a Student record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    college: str
    batch: str
    cgpa: float
    skills: str
    timezone: str = "UTC"


class RecruitmentExtractedData(BaseModel):
    """Validated structured recruitment details extracted by Gemini."""

    company_name: str = Field(..., min_length=1, max_length=160)
    role: str = Field(..., min_length=1, max_length=160)
    eligible_batch: str | None = Field(default=None, max_length=64)
    minimum_cgpa: float | None = Field(default=None, ge=0.0, le=10.0)
    required_skills: list[str] = Field(default_factory=list)
    location: str | None = Field(default=None, max_length=160)
    application_deadline: datetime | None = None
    interview_date: datetime | None = None
    salary_or_ctc: str | None = Field(default=None, max_length=160)
    job_description: str | None = None
    selection_process: str | None = None
    additional_information: str | None = None

    @field_validator("company_name", "role", mode="before")
    @classmethod
    def validate_required_text(cls, value: Any) -> str:
        cleaned = _clean_optional_str(value)
        if not cleaned:
            raise ValueError("Field is required and cannot be empty or null")
        return cleaned

    @field_validator(
        "eligible_batch",
        "location",
        "salary_or_ctc",
        "job_description",
        "selection_process",
        "additional_information",
        mode="before",
    )
    @classmethod
    def normalize_optional_text(cls, value: Any) -> str | None:
        return _clean_optional_str(value)

    @field_validator("minimum_cgpa", mode="before")
    @classmethod
    def normalize_cgpa(cls, value: Any) -> float | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("minimum_cgpa must be a valid number between 0.0 and 10.0") from exc
        if numeric < 0.0 or numeric > 10.0:
            raise ValueError("minimum_cgpa must be between 0.0 and 10.0")
        return round(numeric, 2)

    @field_validator("required_skills", mode="before")
    @classmethod
    def normalize_skills(cls, value: Any) -> list[str]:
        return _parse_skills(value)

    @field_validator("application_deadline", "interview_date", mode="before")
    @classmethod
    def normalize_dates(cls, value: Any) -> datetime | None:
        return _parse_optional_datetime(value)


class RecruitmentRead(BaseModel):
    """Public representation of a persisted Recruitment record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    company_name: str
    role: str
    eligible_batch: str | None = None
    minimum_cgpa: float | None = None
    required_skills: list[str] = Field(default_factory=list)
    location: str | None = None
    application_deadline: datetime | None = None
    interview_date: datetime | None = None
    salary_or_ctc: str | None = None
    job_description: str | None = None
    selection_process: str | None = None
    additional_information: str | None = None
    source_filename: str | None = None
    created_at: datetime

    @field_validator("required_skills", mode="before")
    @classmethod
    def deserialize_skills(cls, value: Any) -> list[str]:
        return _parse_skills(value)


class RecruitmentDetailRead(RecruitmentRead):
    """Detailed Recruitment representation including extracted source text."""

    extracted_text: str | None = None


class ApplicationRead(BaseModel):
    """Public representation of an Application record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    student_id: int
    recruitment_id: int
    status: str
    eligibility_status: str
    created_at: datetime


class PreparationTaskRead(BaseModel):
    """Public representation of a PreparationTask record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    recruitment_id: int
    student_id: int | None = None
    title: str
    description: str
    due_date: datetime | None
    status: str
    google_event_id: str | None = None


class AgentExecutionRead(BaseModel):
    """Public representation of an AgentExecution record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    task_name: str
    status: str
    input_summary: str
    output_summary: str
    created_at: datetime


class ApprovalRead(BaseModel):
    """Public representation of an Approval record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    action_type: str
    action_description: str
    status: str
    created_at: datetime
