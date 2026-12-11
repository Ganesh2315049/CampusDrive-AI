"""Student profile CRUD and self-service linking endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    get_current_student,
    get_current_user,
    require_student_owner,
    verify_csrf,
)
from app.database.session import get_db
from app.models.models import Student, User, UserSession
from app.schemas.agent import StudentCreate, StudentUpdate
from app.schemas.entities import StudentRead

router = APIRouter(prefix="/api/students", tags=["students"])


def _create_owned_student(db: Session, current_user: User, payload: StudentCreate) -> Student:
    """Create a Student profile strictly linked to current_user.id with normalized email."""
    existing_owned = db.execute(
        select(Student).where(Student.user_id == current_user.id)
    ).scalar_one_or_none()
    if existing_owned is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have a linked student profile.",
        )

    normalized_email = payload.email.strip().lower()
    email_taken = db.execute(
        select(Student).where(func.lower(Student.email) == normalized_email)
    ).scalar_one_or_none()
    if email_taken is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A student with email '{normalized_email}' already exists.",
        )

    student = Student(
        user_id=current_user.id,
        name=payload.name.strip(),
        email=normalized_email,
        college=payload.college.strip(),
        batch=payload.batch.strip(),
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
            detail=f"A student with email '{normalized_email}' already exists.",
        ) from exc
    db.refresh(student)
    return student


def _update_owned_student(db: Session, student: Student, payload: StudentUpdate) -> Student:
    """Update fields on an owned Student profile with case-insensitive email uniqueness."""
    updates = payload.model_dump(exclude_unset=True)
    if "email" in updates and updates["email"] is not None:
        normalized_email = updates["email"].strip().lower()
        conflict = db.execute(
            select(Student).where(
                func.lower(Student.email) == normalized_email,
                Student.id != student.id,
            )
        ).scalar_one_or_none()
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email address is already in use by another student.",
            )
        updates["email"] = normalized_email

    for field, value in updates.items():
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


@router.get("/me", response_model=StudentRead, summary="Get current user's linked student profile")
def get_my_student_profile(
    student: Student = Depends(get_current_student),
) -> Student:
    """Return the authenticated user's own linked student profile, or 404 if unlinked."""
    return student


@router.post(
    "/me",
    response_model=StudentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create and link a student profile for the current user",
)
def create_my_student_profile(
    payload: StudentCreate,
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
) -> Student:
    """Create a student profile strictly owned by the authenticated user."""
    return _create_owned_student(db, auth[0], payload)


@router.put("/me", response_model=StudentRead, summary="Update current user's linked student profile")
def update_my_student_profile(
    payload: StudentUpdate,
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
) -> Student:
    """Update only the authenticated user's own linked student profile."""
    current_user = auth[0]
    student = db.execute(
        select(Student).where(Student.user_id == current_user.id)
    ).scalar_one_or_none()
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No student profile is linked to the authenticated user.",
        )
    return _update_owned_student(db, student, payload)


@router.get("", response_model=list[StudentRead], summary="List current user's student profile")
def list_students(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Student]:
    """Return only the authenticated user's own linked student profile."""
    stmt = (
        select(Student)
        .where(Student.user_id == current_user.id)
        .order_by(Student.id.asc())
    )
    return list(db.execute(stmt).scalars().all())


@router.post(
    "",
    response_model=StudentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a student profile for the current user",
)
def create_student(
    payload: StudentCreate,
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
) -> Student:
    """Create a student profile strictly owned by the authenticated user."""
    return _create_owned_student(db, auth[0], payload)


@router.get("/{student_id}", response_model=StudentRead, summary="Get an owned student profile by ID")
def get_student(
    student_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Student:
    """Return a student profile only if owned by the authenticated user."""
    return require_student_owner(student_id, current_user, db, allow_admin=False)


@router.put("/{student_id}", response_model=StudentRead, summary="Update an owned student profile")
def update_student(
    student_id: int,
    payload: StudentUpdate,
    auth: tuple[User, UserSession] = Depends(verify_csrf),
    db: Session = Depends(get_db),
) -> Student:
    """Update a student profile only if owned by the authenticated user."""
    student = require_student_owner(student_id, auth[0], db, allow_admin=False)
    return _update_owned_student(db, student, payload)
