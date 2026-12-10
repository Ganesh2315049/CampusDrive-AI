"""Preparation task listing and status update endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.models import PreparationTask
from app.schemas.agent import TaskStatusUpdate
from app.schemas.entities import PreparationTaskRead

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("", response_model=list[PreparationTaskRead], summary="List preparation tasks")
def list_tasks(
    recruitment_id: int | None = Query(default=None),
    student_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[PreparationTask]:
    """Return preparation tasks, optionally filtered by recruitment_id or student_id."""
    stmt = select(PreparationTask)
    if recruitment_id is not None:
        stmt = stmt.where(PreparationTask.recruitment_id == recruitment_id)
    if student_id is not None:
        stmt = stmt.where(PreparationTask.student_id == student_id)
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
    db: Session = Depends(get_db),
) -> PreparationTask:
    """Update the completion status of a preparation task."""
    task = db.get(PreparationTask, task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preparation task {task_id} not found.",
        )
    task.status = payload.status
    db.commit()
    db.refresh(task)
    return task
