"""Smart Recruitment Priority Engine API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_student_owner
from app.database.session import get_db
from app.models.models import User
from app.schemas.priority import PriorityOverviewResponse
from app.services.priority_service import PriorityService, PriorityServiceError

router = APIRouter(prefix="/api/priority", tags=["priority"])


def get_priority_service() -> PriorityService:
    """Dependency provider for PriorityService."""
    return PriorityService()


@router.get(
    "/recommendations",
    response_model=PriorityOverviewResponse,
    summary="Get ranked recruitment priority recommendations for a student",
)
def get_priority_recommendations(
    student_id: int = Query(..., gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    priority_service: PriorityService = Depends(get_priority_service),
) -> PriorityOverviewResponse:
    """Return deterministic, explainable recruitment priority rankings (read-only)."""
    require_student_owner(student_id, current_user, db, allow_admin=False)
    try:
        return priority_service.get_recommendations_for_student(db, student_id)
    except PriorityServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
