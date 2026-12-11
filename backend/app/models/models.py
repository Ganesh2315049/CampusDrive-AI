"""SQLAlchemy ORM models for CampusDrive AI."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class User(Base):
    """Authenticated application user backed by Google Sign-In."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    google_sub: Mapped[str | None] = mapped_column(
        String(255), unique=True, index=True, nullable=True
    )
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    role: Mapped[str] = mapped_column(String(20), default="USER", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    last_login_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    student: Mapped["Student | None"] = relationship(
        back_populates="user",
        uselist=False,
    )


class UserSession(Base):
    """Server-side authenticated session storing only hashed session tokens."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    session_token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    csrf_token: Mapped[str] = mapped_column(String(128), nullable=False)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    user: Mapped["User"] = relationship(back_populates="sessions")


class Student(Base):
    """Student profile and academic details."""

    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    college: Mapped[str] = mapped_column(String(200), nullable=False)
    batch: Mapped[str] = mapped_column(String(32), nullable=False)
    cgpa: Mapped[float] = mapped_column(Float, nullable=False)
    skills: Mapped[str] = mapped_column(Text, default="", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)

    user: Mapped["User | None"] = relationship(back_populates="student")
    applications: Mapped[list["Application"]] = relationship(
        back_populates="student",
        cascade="all, delete-orphan",
    )
    oauth_token: Mapped["GoogleOAuthToken | None"] = relationship(
        back_populates="student",
        uselist=False,
        cascade="all, delete-orphan",
    )
    oauth_nonces: Mapped[list["OAuthStateNonce"]] = relationship(
        back_populates="student",
        cascade="all, delete-orphan",
    )
    calendar_proposals: Mapped[list["CalendarEventProposal"]] = relationship(
        back_populates="student",
        cascade="all, delete-orphan",
    )


class Recruitment(Base):
    """Campus recruitment opportunity extracted from notifications."""

    __tablename__ = "recruitments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    company_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(160), nullable=False)
    eligible_batch: Mapped[str | None] = mapped_column(String(64), nullable=True)
    minimum_cgpa: Mapped[float | None] = mapped_column(Float, nullable=True)
    required_skills: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    application_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    interview_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    salary_or_ctc: Mapped[str | None] = mapped_column(String(160), nullable=True)
    job_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    selection_process: Mapped[str | None] = mapped_column(Text, nullable=True)
    additional_information: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    applications: Mapped[list["Application"]] = relationship(
        back_populates="recruitment",
        cascade="all, delete-orphan",
    )
    preparation_tasks: Mapped[list["PreparationTask"]] = relationship(
        back_populates="recruitment",
        cascade="all, delete-orphan",
    )


class Application(Base):
    """Tracks a student's eligibility and application status for a recruitment drive."""

    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recruitment_id: Mapped[int] = mapped_column(
        ForeignKey("recruitments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    eligibility_status: Mapped[str] = mapped_column(String(50), default="unchecked", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    student: Mapped["Student"] = relationship(back_populates="applications")
    recruitment: Mapped["Recruitment"] = relationship(back_populates="applications")


class PreparationTask(Base):
    """Preparation checklist item linked to a recruitment opportunity."""

    __tablename__ = "preparation_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    recruitment_id: Mapped[int] = mapped_column(
        ForeignKey("recruitments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    google_event_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    recruitment: Mapped["Recruitment"] = relationship(back_populates="preparation_tasks")
    calendar_proposal: Mapped["CalendarEventProposal | None"] = relationship(
        back_populates="preparation_task",
        uselist=False,
        cascade="all, delete-orphan",
    )


class AgentExecution(Base):
    """Audit log of autonomous agent workflow executions."""

    __tablename__ = "agent_executions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    task_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    input_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    output_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )


class Approval(Base):
    """Human-in-the-loop approval requests for external or sensitive actions."""

    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    action_description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    calendar_proposal: Mapped["CalendarEventProposal | None"] = relationship(
        back_populates="approval",
        uselist=False,
    )


class OAuthStateNonce(Base):
    """One-time OAuth state nonce for CSRF and replay protection."""

    __tablename__ = "oauth_state_nonces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    nonce: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    student: Mapped["Student"] = relationship(back_populates="oauth_nonces")


class GoogleOAuthToken(Base):
    """Encrypted Google OAuth 2.0 credentials for a student."""

    __tablename__ = "google_oauth_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    google_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    access_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expiry: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scopes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    student: Mapped["Student"] = relationship(back_populates="oauth_token")


class CalendarEventProposal(Base):
    """Proposed or created Google Calendar event linked to a preparation task and approval."""

    __tablename__ = "calendar_event_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    preparation_task_id: Mapped[int] = mapped_column(
        ForeignKey("preparation_tasks.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    approval_id: Mapped[int | None] = mapped_column(
        ForeignKey("approvals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    deterministic_event_id: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        nullable=False,
        index=True,
    )
    summary: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending_approval", nullable=False)
    google_event_id: Mapped[str | None] = mapped_column(
        String(255),
        unique=True,
        nullable=True,
        index=True,
    )
    google_event_link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    student: Mapped["Student"] = relationship(back_populates="calendar_proposals")
    preparation_task: Mapped["PreparationTask"] = relationship(back_populates="calendar_proposal")
    approval: Mapped["Approval | None"] = relationship(back_populates="calendar_proposal")
