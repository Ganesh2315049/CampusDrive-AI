"""Autonomous recruitment agent execution and approval endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.models import AgentExecution, Approval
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
    db: Session = Depends(get_db),
    gemini_service: GeminiService = Depends(get_agent_gemini_service),
) -> AgentRunResponse:
    """Evaluate student eligibility and generate preparation tasks if eligible."""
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
def list_agent_executions(db: Session = Depends(get_db)) -> list[AgentExecution]:
    """Return all recorded agent executions ordered by newest first."""
    stmt = select(AgentExecution).order_by(
        AgentExecution.created_at.desc(), AgentExecution.id.desc()
    )
    return list(db.execute(stmt).scalars().all())


@router.get(
    "/approvals",
    response_model=list[ApprovalRead],
    summary="List human-in-the-loop approval requests",
)
def list_approvals(db: Session = Depends(get_db)) -> list[Approval]:
    """Return all recorded approval requests ordered by newest first."""
    stmt = select(Approval).order_by(Approval.created_at.desc(), Approval.id.desc())
    return list(db.execute(stmt).scalars().all())


@router.post(
    "/approvals/{approval_id}/decision",
    response_model=ApprovalRead,
    summary="Record human approval or rejection decision",
)
def decide_approval(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
) -> Approval:
    """Record a human decision on a pending approval without triggering external actions."""
    approval = db.get(Approval, approval_id)
    if approval is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Approval {approval_id} not found.",
        )
    approval.status = payload.status
    db.commit()
    db.refresh(approval)
    return approval
