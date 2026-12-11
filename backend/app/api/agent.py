"""Autonomous recruitment agent execution and approval endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import (
    get_optional_current_student,
    require_student_owner,
    verify_csrf,
)
from app.database.session import get_db
from app.models.models import AgentExecution, Approval, Student, User, UserSession
from app.schemas.agent import AgentRunRequest, AgentRunResponse, ApprovalDecisionRequest
from app.schemas.entities import AgentExecutionRead, ApprovalRead
from app.services.agent_service import AgentExecutionError, RecruitmentAgentOrchestrator
from app.services.gemini_service import GeminiService

router = APIRouter(prefix="/api/agent", tags=["agent"])


def get_agent_gemini_service() -> GeminiService:
    """Dependency provider for GeminiService used by the agent orchestrator."""
    return GeminiService()


@router.post(
    "/run",
    response_model=AgentRunResponse,
    summary="Run eligibility evaluation and preparation plan agent",
)
def run_recruitment_agent(
    payload: AgentRunRequest,
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
    gemini_service: GeminiService = Depends(get_agent_gemini_service),
) -> AgentRunResponse:
    """Evaluate student eligibility and generate preparation tasks for the owned student."""
    current_user = auth[0]
    require_student_owner(payload.student_id, current_user, db, allow_admin=False)
    orchestrator = RecruitmentAgentOrchestrator(gemini_service=gemini_service)
    try:
        return orchestrator.run(
            db=db,
            student_id=payload.student_id,
            recruitment_id=payload.recruitment_id,
        )
    except AgentExecutionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get(
    "/executions",
    response_model=list[AgentExecutionRead],
    summary="List agent execution audit logs",
)
def list_agent_executions(
    linked_student: Student | None = Depends(get_optional_current_student),
    db: Session = Depends(get_db),
) -> list[AgentExecution]:
    """Return agent executions belonging strictly to the authenticated user's linked student."""
    if linked_student is None:
        return []
    stmt = (
        select(AgentExecution)
        .where(AgentExecution.student_id == linked_student.id)
        .order_by(AgentExecution.created_at.desc(), AgentExecution.id.desc())
    )
    return list(db.execute(stmt).scalars().all())


@router.get(
    "/approvals",
    response_model=list[ApprovalRead],
    summary="List human-in-the-loop approval requests",
)
def list_approvals(
    linked_student: Student | None = Depends(get_optional_current_student),
    db: Session = Depends(get_db),
) -> list[Approval]:
    """Return approval requests belonging strictly to the authenticated user's linked student."""
    if linked_student is None:
        return []
    stmt = (
        select(Approval)
        .where(Approval.student_id == linked_student.id)
        .order_by(Approval.created_at.desc(), Approval.id.desc())
    )
    return list(db.execute(stmt).scalars().all())


@router.post(
    "/approvals/{approval_id}/decision",
    response_model=ApprovalRead,
    summary="Record human approval or rejection decision",
)
def decide_approval(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    _: tuple[User, UserSession] = Depends(verify_csrf),
    linked_student: Student | None = Depends(get_optional_current_student),
    db: Session = Depends(get_db),
) -> Approval:
    """Record a human decision on an owned pending approval without triggering external actions."""
    approval = db.get(Approval, approval_id)
    if approval is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Approval {approval_id} not found.",
        )
    if linked_student is None or approval.student_id != linked_student.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to act on this approval request.",
        )
    if (
        approval.calendar_proposal is not None
        and approval.calendar_proposal.student_id != linked_student.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to act on this approval request.",
        )
    approval.status = payload.status
    db.commit()
    db.refresh(approval)
    return approval
