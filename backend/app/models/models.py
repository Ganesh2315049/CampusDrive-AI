"""SQLAlchemy ORM models for CampusDrive AI."""

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Student(Base):
    """Student profile and academic details."""

    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    college: Mapped[str] = mapped_column(String(200), nullable=False)
    batch: Mapped[str] = mapped_column(String(32), nullable=False)
    cgpa: Mapped[float] = mapped_column(Float, nullable=False)
    skills: Mapped[str] = mapped_column(Text, default="", nullable=False)

    applications: Mapped[list["Application"]] = relationship(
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

    recruitment: Mapped["Recruitment"] = relationship(back_populates="preparation_tasks")


class AgentExecution(Base):
    """Audit log of autonomous agent workflow executions."""

    __tablename__ = "agent_executions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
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
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    action_description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
