"""Modular PDF validation and text extraction service using PyMuPDF."""

import gc
import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pymupdf

MAX_PDF_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/x-pdf",
    "application/octet-stream",  # Some browsers/clients send generic binary MIME for PDFs
}


class PDFProcessingError(Exception):
    """Base exception for PDF validation and extraction failures."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class PDFTooLargeError(PDFProcessingError):
    """Raised when an uploaded PDF exceeds the 10 MB limit."""

    def __init__(self, message: str = "PDF file exceeds the maximum allowed size of 10 MB.") -> None:
        super().__init__(message, status_code=413)


class PDFValidationError(PDFProcessingError):
    """Raised when an uploaded file is not a valid PDF."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=400)


class PDFExtractionError(PDFProcessingError):
    """Raised when a PDF is corrupted or contains no extractable text."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422)


@dataclass(frozen=True)
class PDFExtractionResult:
    """Result of validating and extracting text from an uploaded PDF."""

    text: str
    page_count: int
    content_hash: str


class PDFService:
    """Validates uploaded PDFs and safely extracts text using PyMuPDF."""

    def __init__(self, max_size_bytes: int = MAX_PDF_SIZE_BYTES) -> None:
        self._max_size_bytes = max_size_bytes

    def validate_metadata(self, filename: str | None, content_type: str | None) -> None:
        """Validate filename extension and MIME type before inspecting content."""
        if not filename or not filename.lower().endswith(".pdf"):
            raise PDFValidationError("Only .pdf files are supported.")

        if content_type and content_type.lower() not in ALLOWED_MIME_TYPES:
            raise PDFValidationError(
                f"Invalid content type '{content_type}'. Only PDF files are allowed."
            )

    def extract_text(
        self,
        content: bytes,
        filename: str | None = None,
        content_type: str | None = None,
    ) -> PDFExtractionResult:
        """Validate PDF bytes, extract text via PyMuPDF, and clean up temp files."""
        self.validate_metadata(filename, content_type)

        if not content:
            raise PDFValidationError("Uploaded PDF file is empty.")

        if len(content) > self._max_size_bytes:
            raise PDFTooLargeError()

        # Verify PDF magic header within the first 1024 bytes (per PDF spec).
        if b"%PDF-" not in content[:1024]:
            raise PDFValidationError("Invalid PDF file: missing PDF header signature.")

        content_hash = hashlib.sha256(content).hexdigest()
        tmp_path: Path | None = None

        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_file:
                tmp_file.write(content)
                tmp_path = Path(tmp_file.name)

            extract_error: str | None = None
            try:
                with pymupdf.open(str(tmp_path), filetype="pdf") as document:
                    if document.is_encrypted:
                        raise PDFExtractionError(
                            "Encrypted or password-protected PDFs cannot be processed."
                        )

                    page_count = len(document)
                    if page_count == 0:
                        raise PDFExtractionError("PDF contains no pages.")

                    pages_text: list[str] = []
                    for page in document:
                        # Extract plain text only; never execute embedded scripts/actions.
                        text = page.get_text("text")
                        if text:
                            pages_text.append(text.strip())

                    extracted_text = "\n\n".join(part for part in pages_text if part).strip()
            except PDFProcessingError:
                raise
            except Exception:
                extract_error = (
                    "Unable to read PDF: the file appears to be corrupted or malformed."
                )

            if extract_error is not None:
                gc.collect()
                raise PDFExtractionError(extract_error)

            if not extracted_text:
                raise PDFExtractionError(
                    "PDF contains no extractable text (scanned/image-only PDFs are not supported)."
                )

            return PDFExtractionResult(
                text=extracted_text,
                page_count=page_count,
                content_hash=content_hash,
            )
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except PermissionError:
                    gc.collect()
                    tmp_path.unlink(missing_ok=True)
