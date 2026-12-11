"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Centralized application settings backed by environment variables."""

    app_name: str = "CampusDrive AI"
    app_env: str = "development"
    app_version: str = "0.1.0"

    database_url: str = "sqlite:///./campusdrive.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/calendar/auth/callback"
    token_encryption_key: str = ""
    oauth_state_secret: str = ""
    frontend_base_url: str = "http://localhost:5173"

    admin_email: str = "2315049@nec.edu.in"
    session_ttl_hours: int = 24
    auth_cookie_name: str = "cdai_session"
    csrf_cookie_name: str = "cdai_csrf"

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def gemini_configured(self) -> bool:
        """Return True if a non-placeholder Gemini API key is present."""
        key = self.gemini_api_key.strip()
        return bool(key) and key != "your_gemini_api_key_here"

    @property
    def google_auth_configured(self) -> bool:
        """Return True if a non-placeholder Google Client ID is present for identity login."""
        client_id = self.google_client_id.strip()
        return bool(client_id) and client_id != "your_google_client_id_here"

    @property
    def google_calendar_configured(self) -> bool:
        """Return True if all required Google Calendar OAuth and encryption settings are present."""
        placeholders = {
            "",
            "your_google_client_id_here",
            "your_google_client_secret_here",
            "your_fernet_token_encryption_key_here",
            "your_oauth_state_hmac_secret_here",
        }
        required_values = (
            self.google_client_id.strip(),
            self.google_client_secret.strip(),
            self.google_redirect_uri.strip(),
            self.token_encryption_key.strip(),
            self.oauth_state_secret.strip(),
        )
        return all(value not in placeholders for value in required_values)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
