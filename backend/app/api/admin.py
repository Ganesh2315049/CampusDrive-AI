"""Read-only administrative overview and user-listing endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.security import require_admin
from app.database.session import get_db
from app.models.models import (
    Application,
    PreparationTask,
    Recruitment,
    Student,
    User,
)
from app.schemas.admin import (
    AdminOverviewResponse,
    AdminUserListResponse,
    AdminUserRead,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get(
    "/overview",
    response_model=AdminOverviewResponse,
    summary="Get campus-wide aggregate statistics (ADMIN only)",
)
def get_admin_overview(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminOverviewResponse:
    """Return campus-wide aggregate counts without exposing private student credentials."""
    total_users = db.execute(select(func.count(User.id))).scalar_one()
    active_users = db.execute(
        select(func.count(User.id)).where(User.is_active.is_(True))
    ).scalar_one()
    total_students = db.execute(select(func.count(Student.id))).scalar_one()
    linked_students = db.execute(
        select(func.count(Student.id)).where(Student.user_id.is_not(None))
    ).scalar_one()
    total_recruitments = db.execute(select(func.count(Recruitment.id))).scalar_one()
    total_applications = db.execute(select(func.count(Application.id))).scalar_one()
    eligible_applications = db.execute(
        select(func.count(Application.id)).where(Application.eligibility_status == "eligible")
    ).scalar_one()
    total_preparation_tasks = db.execute(select(func.count(PreparationTask.id))).scalar_one()

    return AdminOverviewResponse(
        total_users=total_users,
        active_users=active_users,
        total_students=total_students,
        linked_students=linked_students,
        unlinked_students=total_students - linked_students,
        total_recruitments=total_recruitments,
        total_applications=total_applications,
        eligible_applications=eligible_applications,
        total_preparation_tasks=total_preparation_tasks,
    )


@router.get(
    "/users",
    response_model=AdminUserListResponse,
    summary="List registered users with safe profile fields (ADMIN only)",
)
def list_admin_users(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUserListResponse:
    """Return a bounded list of users without exposing session hashes or OAuth tokens."""
    total = db.execute(select(func.count(User.id))).scalar_one()
    users = list(
        db.execute(
            select(User)
            .options(selectinload(User.student))
            .order_by(User.id.asc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    items = [
        AdminUserRead(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            is_active=u.is_active,
            created_at=u.created_at,
            last_login_at=u.last_login_at,
            student_id=u.student.id if u.student is not None else None,
        )
        for u in users
    ]
    return AdminUserListResponse(total=total, limit=limit, offset=offset, items=items)
