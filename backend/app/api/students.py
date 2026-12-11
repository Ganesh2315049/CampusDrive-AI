"""Student profile CRUD endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.models import Student
from app.schemas.agent import StudentCreate, StudentUpdate
from app.schemas.entities import StudentRead

router = APIRouter(prefix="/api/students", tags=["students"])


@router.get("", response_model=list[StudentRead], summary="List all student profiles")
def list_students(db: Session = Depends(get_db)) -> list[Student]:
    """Return all student profiles ordered by ID."""
    return list(db.execute(select(Student).order_by(Student.id.asc())).scalars().all())


@router.post(
    "",
    response_model=StudentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a student profile",
)
def create_student(payload: StudentCreate, db: Session = Depends(get_db)) -> Student:
    """Create and persist a new student profile."""
    student = Student(
        name=payload.name,
        email=payload.email,
        college=payload.college,
        batch=payload.batch,
        cgpa=payload.cgpa,
        skills=payload.skills,
        timezone=payload.timezone,
    )
    db.add(student)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A student with email '{payload.email}' already exists.",
        ) from exc
    db.refresh(student)
    return student


@router.get("/{student_id}", response_model=StudentRead, summary="Get a student profile by ID")
def get_student(student_id: int, db: Session = Depends(get_db)) -> Student:
    """Return a single student profile."""
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student {student_id} not found.",
        )
    return student


@router.put("/{student_id}", response_model=StudentRead, summary="Update a student profile")
def update_student(
    student_id: int,
    payload: StudentUpdate,
    db: Session = Depends(get_db),
) -> Student:
    """Update fields on an existing student profile."""
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student {student_id} not found.",
        )

    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(student, field, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email address is already in use by another student.",
        ) from exc
    db.refresh(student)
    return student
