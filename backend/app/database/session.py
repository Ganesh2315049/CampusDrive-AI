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
    _ensure_user_columns(active_engine)
    _ensure_student_columns(active_engine)
    _ensure_recruitment_columns(active_engine)
    _ensure_preparation_task_columns(active_engine)
    _ensure_agent_and_approval_columns(active_engine)


def _ensure_user_columns(target_engine=None) -> None:
    """Add Milestone 6 password_hash column to existing SQLite users table if missing."""
    active_engine = target_engine or engine
    if not str(active_engine.url).startswith("sqlite"):
        return

    with active_engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(users)")).fetchall()
        existing = {row[1] for row in rows}
        if "password_hash" not in existing:
            conn.execute(text("ALTER TABLE users ADD COLUMN password_hash TEXT"))
        google_sub_notnull = any(row[1] == "google_sub" and row[3] == 1 for row in rows)
        if google_sub_notnull:
            conn.execute(text("PRAGMA foreign_keys=OFF"))
            conn.execute(
                text(
                    "CREATE TABLE users_migrated ("
                    "id INTEGER PRIMARY KEY, "
                    "email VARCHAR(255) NOT NULL UNIQUE, "
                    "google_sub VARCHAR(255) UNIQUE, "
                    "password_hash TEXT, "
                    "full_name VARCHAR(160) NOT NULL, "
                    "avatar_url VARCHAR(500), "
                    "role VARCHAR(20) NOT NULL DEFAULT 'USER', "
                    "is_active BOOLEAN NOT NULL DEFAULT 1, "
                    "created_at DATETIME NOT NULL, "
                    "last_login_at DATETIME NOT NULL)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO users_migrated (id, email, google_sub, password_hash, full_name, "
                    "avatar_url, role, is_active, created_at, last_login_at) "
                    "SELECT id, email, google_sub, password_hash, full_name, "
                    "avatar_url, role, is_active, created_at, last_login_at FROM users"
                )
            )
            conn.execute(text("DROP TABLE users"))
            conn.execute(text("ALTER TABLE users_migrated RENAME TO users"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_sub ON users (google_sub)"))
            conn.execute(text("PRAGMA foreign_keys=ON"))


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
        if "user_id" not in existing:
            conn.execute(text("ALTER TABLE students ADD COLUMN user_id INTEGER"))
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_students_user_id "
                "ON students (user_id)"
            )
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


def _ensure_agent_and_approval_columns(target_engine=None) -> None:
    """Add Milestone 6 student_id ownership columns to agent_executions and approvals."""
    active_engine = target_engine or engine
    if not str(active_engine.url).startswith("sqlite"):
        return

    with active_engine.begin() as conn:
        for table_name in ("agent_executions", "approvals"):
            rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            existing = {row[1] for row in rows}
            if "student_id" not in existing:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN student_id INTEGER"))
            conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS ix_{table_name}_student_id "
                    f"ON {table_name} (student_id)"
                )
            )
