"""Dashboard summary endpoint."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.models import (
    AgentExecution,
    Application,
    PreparationTask,
    Recruitment,
)
from app.schemas.agent import DashboardSummaryResponse
from app.schemas.entities import AgentExecutionRead, RecruitmentRead

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get(
    "/summary",
    response_model=DashboardSummaryResponse,
    summary="Get dashboard counts, upcoming deadlines, and recent agent executions",
)
def get_dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummaryResponse:
    """Aggregate real counts from SQLite for the main Dashboard page."""
    now = datetime.now(timezone.utc)

    total_opportunities = db.execute(select(func.count(Recruitment.id))).scalar_one()
    eligible_opportunities = db.execute(
        select(func.count(func.distinct(Application.recruitment_id))).where(
            Application.eligibility_status == "eligible"
        )
    ).scalar_one()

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

    pending_preparation_tasks = db.execute(
        select(func.count(PreparationTask.id)).where(PreparationTask.status != "completed")
    ).scalar_one()

    recent_executions = list(
        db.execute(
            select(AgentExecution)
            .order_by(AgentExecution.created_at.desc(), AgentExecution.id.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )

    return DashboardSummaryResponse(
        total_opportunities=total_opportunities,
        eligible_opportunities=eligible_opportunities,
        upcoming_deadlines_count=upcoming_deadlines_count,
        pending_preparation_tasks=pending_preparation_tasks,
        upcoming_deadlines=[RecruitmentRead.model_validate(r) for r in upcoming_deadlines],
        recent_executions=[AgentExecutionRead.model_validate(e) for e in recent_executions],
    )
