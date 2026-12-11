"""Dashboard summary endpoint."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import get_current_user, get_optional_current_student
from app.database.session import get_db
from app.models.models import (
    AgentExecution,
    Application,
    PreparationTask,
    Recruitment,
    Student,
    User,
)
from app.schemas.agent import DashboardSummaryResponse
from app.schemas.entities import AgentExecutionRead, RecruitmentRead
from app.services.auth_service import ADMIN_ROLE

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get(
    "/summary",
    response_model=DashboardSummaryResponse,
    summary="Get dashboard counts, upcoming deadlines, and recent agent executions",
)
def get_dashboard_summary(
    current_user: User = Depends(get_current_user),
    linked_student: Student | None = Depends(get_optional_current_student),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Aggregate counts from SQLite scoped to the user's role and ownership."""
    now = datetime.now(timezone.utc)

    total_opportunities = db.execute(select(func.count(Recruitment.id))).scalar_one()

    if current_user.role == ADMIN_ROLE:
        eligible_opportunities = db.execute(
            select(func.count(func.distinct(Application.recruitment_id))).where(
                Application.eligibility_status == "eligible"
            )
        ).scalar_one()
        pending_preparation_tasks = db.execute(
            select(func.count(PreparationTask.id)).where(PreparationTask.status != "completed")
        ).scalar_one()
    elif linked_student is not None:
        eligible_opportunities = db.execute(
            select(func.count(func.distinct(Application.recruitment_id))).where(
                Application.student_id == linked_student.id,
                Application.eligibility_status == "eligible",
            )
        ).scalar_one()
        pending_preparation_tasks = db.execute(
            select(func.count(PreparationTask.id)).where(
                PreparationTask.student_id == linked_student.id,
                PreparationTask.status != "completed",
            )
        ).scalar_one()
    else:
        eligible_opportunities = 0
        pending_preparation_tasks = 0

    upcoming_stmt = (
        select(Recruitment)
        .where(
            Recruitment.application_deadline.is_not(None),
            Recruitment.application_deadline >= now,
        )
        .order_by(Recruitment.application_deadline.asc())
        .limit(5)
    )
    upcoming_deadlines = list(db.execute(upcoming_stmt).scalars().all())
    upcoming_deadlines_count = db.execute(
        select(func.count(Recruitment.id)).where(
            Recruitment.application_deadline.is_not(None),
            Recruitment.application_deadline >= now,
        )
    ).scalar_one()

    if linked_student is not None:
        recent_executions = list(
            db.execute(
                select(AgentExecution)
                .where(AgentExecution.student_id == linked_student.id)
                .order_by(AgentExecution.created_at.desc(), AgentExecution.id.desc())
                .limit(5)
            )
            .scalars()
            .all()
        )
    else:
        recent_executions = []

    return DashboardSummaryResponse(
        total_opportunities=total_opportunities,
        eligible_opportunities=eligible_opportunities,
        upcoming_deadlines_count=upcoming_deadlines_count,
        pending_preparation_tasks=pending_preparation_tasks,
        upcoming_deadlines=[RecruitmentRead.model_validate(r) for r in upcoming_deadlines],
        recent_executions=[AgentExecutionRead.model_validate(e) for e in recent_executions],
    )
