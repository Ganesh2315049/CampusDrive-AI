"""Recruitment notification upload, listing, and detail endpoints."""

import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_admin, verify_csrf
from app.database.session import get_db
from app.models.models import Recruitment, User, UserSession
from app.schemas.entities import (
    RecruitmentDetailRead,
    RecruitmentExtractedData,
    RecruitmentRead,
)
from app.services.gemini_service import GeminiService, GeminiServiceError
from app.services.pdf_service import MAX_PDF_SIZE_BYTES, PDFProcessingError, PDFService

router = APIRouter(prefix="/api/recruitments", tags=["recruitments"])


def get_pdf_service() -> PDFService:
    """Dependency provider for PDFService."""
    return PDFService()


def get_gemini_service() -> GeminiService:
    """Dependency provider for GeminiService."""
    return GeminiService()


@router.post(
    "/upload",
    response_model=RecruitmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a recruitment PDF and extract structured details",
)
async def upload_recruitment_pdf(
    file: UploadFile = File(...),
    _: tuple[User, UserSession] = Depends(verify_csrf),
    __: User = Depends(require_admin),
    db: Session = Depends(get_db),
    pdf_service: PDFService = Depends(get_pdf_service),
    gemini_service: GeminiService = Depends(get_gemini_service),
) -> Recruitment:
    """Validate an uploaded PDF, extract text, parse via Gemini, and persist to SQLite."""
    safe_filename = Path(file.filename).name if file.filename else None

    # Validate filename/MIME before reading large payloads.
    try:
        pdf_service.validate_metadata(safe_filename, file.content_type)
        content = await file.read(MAX_PDF_SIZE_BYTES + 1)
        if len(content) > MAX_PDF_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="PDF file exceeds the maximum allowed size of 10 MB.",
            )
        extraction = pdf_service.extract_text(
            content=content,
            filename=safe_filename,
            content_type=file.content_type,
        )
    except PDFProcessingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    finally:
        await file.close()

    # Prevent accidental duplicate submissions of the exact same PDF.
    existing = db.execute(
        select(Recruitment).where(Recruitment.content_hash == extraction.content_hash)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This recruitment PDF has already been uploaded (record ID {existing.id}).",
        )

    try:
        raw_extracted = gemini_service.extract_recruitment_details(extraction.text)
    except GeminiServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    try:
        validated = RecruitmentExtractedData.model_validate(raw_extracted)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Extracted recruitment data failed validation: {exc.errors()}",
        ) from exc

    recruitment = Recruitment(
        company_name=validated.company_name,
        role=validated.role,
        eligible_batch=validated.eligible_batch,
        minimum_cgpa=validated.minimum_cgpa,
        required_skills=json.dumps(validated.required_skills),
        location=validated.location,
        application_deadline=validated.application_deadline,
        interview_date=validated.interview_date,
        salary_or_ctc=validated.salary_or_ctc,
        job_description=validated.job_description,
        selection_process=validated.selection_process,
        additional_information=validated.additional_information,
        source_filename=safe_filename,
        extracted_text=extraction.text,
        content_hash=extraction.content_hash,
    )

    db.add(recruitment)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate recruitment submission detected.",
        ) from exc

    db.refresh(recruitment)
    return recruitment


@router.get(
    "",
    response_model=list[RecruitmentRead],
    summary="List all saved recruitment opportunities",
)
def list_recruitments(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Recruitment]:
    """Return all saved recruitment opportunities ordered by newest first."""
    stmt = select(Recruitment).order_by(Recruitment.created_at.desc(), Recruitment.id.desc())
    return list(db.execute(stmt).scalars().all())


@router.get(
    "/{recruitment_id}",
    response_model=RecruitmentDetailRead,
    summary="Get full details for a recruitment opportunity",
)
def get_recruitment(
    recruitment_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Recruitment:
    """Return a single recruitment opportunity by ID."""
    recruitment = db.get(Recruitment, recruitment_id)
    if recruitment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Recruitment opportunity {recruitment_id} not found.",
        )
    return recruitment
