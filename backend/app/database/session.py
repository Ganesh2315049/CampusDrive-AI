"""Database engine, session management, and table initialization."""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


settings = get_settings()

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and ensure it is closed after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(target_engine=None) -> None:
    """Create all database tables and apply lightweight SQLite column upgrades."""
    # Import models so SQLAlchemy registers all metadata before create_all.
    from app.models import models  # noqa: F401

    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine)
    _ensure_student_columns(active_engine)
    _ensure_recruitment_columns(active_engine)
    _ensure_preparation_task_columns(active_engine)


def _ensure_student_columns(target_engine=None) -> None:
    """Add Milestone 4 columns to existing SQLite students table if missing."""
    active_engine = target_engine or engine
    if not str(active_engine.url).startswith("sqlite"):
        return

    with active_engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(students)")).fetchall()
        existing = {row[1] for row in rows}
        if "timezone" not in existing:
            conn.execute(
                text("ALTER TABLE students ADD COLUMN timezone VARCHAR(64) NOT NULL DEFAULT 'UTC'")
            )


def _ensure_recruitment_columns(target_engine=None) -> None:
    """Add Milestone 2 columns to existing SQLite recruitments table if missing."""
    active_engine = target_engine or engine
    if not str(active_engine.url).startswith("sqlite"):
        return

    expected_columns = {
        "salary_or_ctc": "VARCHAR(160)",
        "job_description": "TEXT",
        "selection_process": "TEXT",
        "additional_information": "TEXT",
        "extracted_text": "TEXT",
        "content_hash": "VARCHAR(64)",
    }

    with active_engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(recruitments)")).fetchall()
        existing = {row[1] for row in rows}
        for col_name, col_type in expected_columns.items():
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE recruitments ADD COLUMN {col_name} {col_type}"))
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_recruitments_content_hash "
                "ON recruitments (content_hash)"
            )
        )


def _ensure_preparation_task_columns(target_engine=None) -> None:
    """Add Milestone 3 and 4 columns to existing SQLite preparation_tasks table if missing."""
    active_engine = target_engine or engine
    if not str(active_engine.url).startswith("sqlite"):
        return

    with active_engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(preparation_tasks)")).fetchall()
        existing = {row[1] for row in rows}
        if "student_id" not in existing:
            conn.execute(text("ALTER TABLE preparation_tasks ADD COLUMN student_id INTEGER"))
        if "google_event_id" not in existing:
            conn.execute(
                text("ALTER TABLE preparation_tasks ADD COLUMN google_event_id VARCHAR(255)")
            )
