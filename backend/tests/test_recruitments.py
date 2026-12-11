"""Automated tests for Milestone 2 recruitment PDF upload, extraction, and persistence."""

import json
from collections.abc import Generator
from pathlib import Path
from unittest.mock import patch

import pymupdf
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.recruitments import get_gemini_service
from app.core.config import Settings
from app.database.session import Base, get_db
from app.models.models import Recruitment
from app.services.gemini_service import (
    GeminiAPIError,
    GeminiInvalidResponseError,
    GeminiRateLimitError,
    GeminiService,
    GeminiTimeoutError,
)
from app.services.pdf_service import MAX_PDF_SIZE_BYTES
from main import app
from tests.auth_test_helpers import authenticate_as_admin


def _make_pdf_bytes(text: str | None = None) -> bytes:
    """Create a real in-memory PDF using PyMuPDF."""
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture()
def isolated_db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provide an isolated SQLite test database session without touching dev DB."""
    db_path = tmp_path / "test_campusdrive.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()

    def _override_get_db() -> Generator[Session, None, None]:
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _full_extracted_payload() -> dict:
    return {
        "company_name": "Acme Robotics",
        "role": "Backend Engineer",
        "eligible_batch": "2026",
        "minimum_cgpa": 7.5,
        "required_skills": ["Python", "FastAPI", "SQL"],
        "location": "Bengaluru",
        "application_deadline": "2026-12-25T23:59:00Z",
        "interview_date": "2027-01-05T10:00:00Z",
        "salary_or_ctc": "18 LPA",
        "job_description": "Build distributed backend APIs.",
        "selection_process": "Online Test + 2 Technical Interviews",
        "additional_information": "Bring college ID card.",
    }


def test_valid_pdf_upload_and_persistence(isolated_db_session: Session) -> None:
    """Valid PDF upload extracts text, validates Gemini JSON, and persists to SQLite."""
    pdf_bytes = _make_pdf_bytes("Acme Robotics Campus Drive 2026 for Backend Engineer")
    mock_service = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(
        mock_service,
        "extract_recruitment_details",
        return_value=_full_extracted_payload(),
    ) as mock_extract:
        app.dependency_overrides[get_gemini_service] = lambda: mock_service
        with TestClient(app) as client:
            authenticate_as_admin(client, isolated_db_session)
            response = client.post(
                "/api/recruitments/upload",
                files={"file": ("acme_drive.pdf", pdf_bytes, "application/pdf")},
            )

    assert response.status_code == 201
    data = response.json()
    assert data["company_name"] == "Acme Robotics"
    assert data["role"] == "Backend Engineer"
    assert data["minimum_cgpa"] == 7.5
    assert data["required_skills"] == ["Python", "FastAPI", "SQL"]
    assert data["salary_or_ctc"] == "18 LPA"
    assert data["source_filename"] == "acme_drive.pdf"
    mock_extract.assert_called_once()

    persisted = isolated_db_session.execute(
        select(Recruitment).where(Recruitment.id == data["id"])
    ).scalar_one()
    assert persisted.company_name == "Acme Robotics"
    assert "Acme Robotics Campus Drive 2026" in (persisted.extracted_text or "")


def test_duplicate_pdf_upload_rejected(isolated_db_session: Session) -> None:
    """Uploading the exact same PDF twice returns 409 Conflict."""
    pdf_bytes = _make_pdf_bytes("Duplicate Drive Notification")
    mock_service = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(
        mock_service,
        "extract_recruitment_details",
        return_value=_full_extracted_payload(),
    ):
        app.dependency_overrides[get_gemini_service] = lambda: mock_service
        with TestClient(app) as client:
            authenticate_as_admin(client, isolated_db_session)
            first = client.post(
                "/api/recruitments/upload",
                files={"file": ("drive.pdf", pdf_bytes, "application/pdf")},
            )
            second = client.post(
                "/api/recruitments/upload",
                files={"file": ("drive.pdf", pdf_bytes, "application/pdf")},
            )

    assert first.status_code == 201
    assert second.status_code == 409


def test_invalid_file_type_rejected(isolated_db_session: Session) -> None:
    """Reject non-PDF extensions and spoofed .pdf files without PDF magic bytes."""
    with TestClient(app) as client:
        authenticate_as_admin(client, isolated_db_session)
        txt_resp = client.post(
            "/api/recruitments/upload",
            files={"file": ("notes.txt", b"plain text", "text/plain")},
        )
        spoof_resp = client.post(
            "/api/recruitments/upload",
            files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
        )

    assert txt_resp.status_code == 400
    assert spoof_resp.status_code == 400


def test_oversized_pdf_rejected(isolated_db_session: Session) -> None:
    """Files exceeding 10 MB are rejected with 413."""
    oversized_bytes = b"%PDF-1.4\n" + (b"0" * MAX_PDF_SIZE_BYTES)

    with TestClient(app) as client:
        authenticate_as_admin(client, isolated_db_session)
        response = client.post(
            "/api/recruitments/upload",
            files={"file": ("huge.pdf", oversized_bytes, "application/pdf")},
        )

    assert response.status_code == 413


def test_corrupted_pdf_rejected(isolated_db_session: Session) -> None:
    """Corrupted PDF content with valid header is rejected with 422."""
    corrupted_bytes = b"%PDF-1.4\n%%corrupted-stream-data-no-xref-or-pages"

    with TestClient(app) as client:
        authenticate_as_admin(client, isolated_db_session)
        response = client.post(
            "/api/recruitments/upload",
            files={"file": ("corrupted.pdf", corrupted_bytes, "application/pdf")},
        )

    assert response.status_code == 422


def test_textless_pdf_rejected(isolated_db_session: Session) -> None:
    """Valid PDF with no extractable text is rejected with 422."""
    blank_pdf_bytes = _make_pdf_bytes(text=None)

    with TestClient(app) as client:
        authenticate_as_admin(client, isolated_db_session)
        response = client.post(
            "/api/recruitments/upload",
            files={"file": ("blank.pdf", blank_pdf_bytes, "application/pdf")},
        )

    assert response.status_code == 422
    assert "no extractable text" in response.json()["detail"].lower()


@pytest.mark.parametrize(
    ("exc", "expected_status"),
    [
        (GeminiTimeoutError(), 504),
        (GeminiRateLimitError(), 429),
        (GeminiAPIError("Upstream 500"), 502),
    ],
)
def test_gemini_api_failures_handled(
    isolated_db_session: Session,
    exc: Exception,
    expected_status: int,
) -> None:
    """Gemini timeouts, rate limits, and upstream errors map to proper HTTP status codes."""
    pdf_bytes = _make_pdf_bytes("Valid recruitment text")
    mock_service = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(mock_service, "extract_recruitment_details", side_effect=exc):
        app.dependency_overrides[get_gemini_service] = lambda: mock_service
        with TestClient(app) as client:
            authenticate_as_admin(client, isolated_db_session)
            response = client.post(
                "/api/recruitments/upload",
                files={"file": ("drive.pdf", pdf_bytes, "application/pdf")},
            )

    assert response.status_code == expected_status
    assert isolated_db_session.execute(select(Recruitment)).scalars().all() == []


def test_invalid_gemini_json_rejected(isolated_db_session: Session) -> None:
    """Malformed Gemini output and missing required fields are rejected cleanly."""
    service = GeminiService(Settings(gemini_api_key="test-key"))

    # 1. Direct parser check for malformed JSON from mocked HTTP transport
    malformed_response = httpx.Response(
        200,
        json={"candidates": [{"content": {"parts": [{"text": "{not-valid-json"}]}}]},
    )
    with patch("httpx.Client.post", return_value=malformed_response):
        with pytest.raises(GeminiInvalidResponseError):
            service.extract_recruitment_details("Some PDF text")

    # 2. Endpoint check when Gemini returns JSON missing required company_name
    pdf_bytes = _make_pdf_bytes("Drive text without company")
    incomplete_payload = _full_extracted_payload()
    incomplete_payload["company_name"] = None

    with patch.object(service, "extract_recruitment_details", return_value=incomplete_payload):
        app.dependency_overrides[get_gemini_service] = lambda: service
        with TestClient(app) as client:
            authenticate_as_admin(client, isolated_db_session)
            response = client.post(
                "/api/recruitments/upload",
                files={"file": ("missing_company.pdf", pdf_bytes, "application/pdf")},
            )

    assert response.status_code == 422


def test_optional_missing_fields_preserved_as_null(isolated_db_session: Session) -> None:
    """Optional missing fields remain null/empty and are never fabricated."""
    pdf_bytes = _make_pdf_bytes("Minimal Drive: Beta Corp hiring QA Engineer")
    minimal_payload = {
        "company_name": "Beta Corp",
        "role": "QA Engineer",
        "eligible_batch": None,
        "minimum_cgpa": None,
        "required_skills": [],
        "location": None,
        "application_deadline": None,
        "interview_date": None,
        "salary_or_ctc": None,
        "job_description": None,
        "selection_process": None,
        "additional_information": None,
    }
    mock_service = GeminiService(Settings(gemini_api_key="test-key"))

    with patch.object(mock_service, "extract_recruitment_details", return_value=minimal_payload):
        app.dependency_overrides[get_gemini_service] = lambda: mock_service
        with TestClient(app) as client:
            authenticate_as_admin(client, isolated_db_session)
            response = client.post(
                "/api/recruitments/upload",
                files={"file": ("beta.pdf", pdf_bytes, "application/pdf")},
            )

    assert response.status_code == 201
    body = response.json()
    assert body["company_name"] == "Beta Corp"
    assert body["role"] == "QA Engineer"
    assert body["minimum_cgpa"] is None
    assert body["required_skills"] == []
    assert body["application_deadline"] is None
    assert body["salary_or_ctc"] is None


def test_list_and_detail_endpoints(isolated_db_session: Session) -> None:
    """GET /api/recruitments and GET /api/recruitments/{id} return saved records and 404."""
    record = Recruitment(
        company_name="Gamma Systems",
        role="Data Analyst",
        eligible_batch="2026",
        minimum_cgpa=7.0,
        required_skills=json.dumps(["SQL", "Python"]),
        location="Hyderabad",
        source_filename="gamma.pdf",
        extracted_text="Gamma Systems hiring Data Analyst",
        content_hash="abc123",
    )
    isolated_db_session.add(record)
    isolated_db_session.commit()
    isolated_db_session.refresh(record)

    with TestClient(app) as client:
        authenticate_as_admin(client, isolated_db_session)
        list_resp = client.get("/api/recruitments")
        detail_resp = client.get(f"/api/recruitments/{record.id}")
        missing_resp = client.get("/api/recruitments/999999")

    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert items[0]["company_name"] == "Gamma Systems"
    assert items[0]["required_skills"] == ["SQL", "Python"]

    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["id"] == record.id
    assert detail["extracted_text"] == "Gamma Systems hiring Data Analyst"

    assert missing_resp.status_code == 404
