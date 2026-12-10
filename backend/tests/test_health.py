"""Tests for the FastAPI health endpoint and CORS configuration."""

from fastapi.testclient import TestClient

from main import app


def test_health_endpoint_returns_ok() -> None:
    """GET /api/health returns 200 with expected status fields."""
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_name"] == "CampusDrive AI"
    assert payload["database"] == "connected"
    assert isinstance(payload["gemini_configured"], bool)
    assert "gemini_model" in payload


def test_cors_allows_vite_origin() -> None:
    """Preflight or GET request from Vite dev server receives CORS headers."""
    with TestClient(app) as client:
        response = client.get(
            "/api/health",
            headers={"Origin": "http://localhost:5173"},
        )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
