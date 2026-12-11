"""Preparation task listing and status update endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_optional_current_student, verify_csrf
from app.database.session import get_db
from app.models.models import PreparationTask, Student, User, UserSession
from app.schemas.agent import TaskStatusUpdate
from app.schemas.entities import PreparationTaskRead

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("", response_model=list[PreparationTaskRead], summary="List preparation tasks")
def list_tasks(
    recruitment_id: int | None = Query(default=None),
    student_id: int | None = Query(default=None),
    linked_student: Student | None = Depends(get_optional_current_student),
    db: Session = Depends(get_db),
) -> list[PreparationTask]:
    """Return preparation tasks strictly scoped to the authenticated user's linked student."""
    if student_id is not None and (linked_student is None or student_id != linked_student.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view another student's preparation tasks.",
        )
    if linked_student is None:
        return []

    stmt = select(PreparationTask).where(PreparationTask.student_id == linked_student.id)
    if recruitment_id is not None:
        stmt = stmt.where(PreparationTask.recruitment_id == recruitment_id)
    stmt = stmt.order_by(PreparationTask.due_date.asc(), PreparationTask.id.asc())
    return list(db.execute(stmt).scalars().all())


@router.patch(
    "/{task_id}",
    response_model=PreparationTaskRead,
    summary="Update preparation task status",
)
def update_task_status(
    task_id: int,
    payload: TaskStatusUpdate,
    _: tuple[User, UserSession] = Depends(verify_csrf),
    linked_student: Student | None = Depends(get_optional_current_student),
    db: Session = Depends(get_db),
) -> PreparationTask:
    """Update the completion status of a preparation task owned by the current student."""
    task = db.get(PreparationTask, task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preparation task {task_id} not found.",
        )
    if linked_student is None or task.student_id != linked_student.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to modify this preparation task.",
        )
    task.status = payload.status
    db.commit()
    db.refresh(task)
    return task
