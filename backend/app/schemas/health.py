"""Pydantic schemas for health and system status."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response schema for GET /api/health."""

    status: str
    app_name: str
    version: str
    environment: str
    database: str
    gemini_configured: bool
    gemini_model: str
