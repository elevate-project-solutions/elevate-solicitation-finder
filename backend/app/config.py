from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# Loads configuration from env variables and .env file
class Settings(BaseSettings):
    app_name: str = "Elevate Solicitation Finder"
    app_env: str = "development"
    debug: bool = False

    # Deadline filter defaults to 30 days and cannot be negative
    min_days_until_deadline: int = Field(default=30, ge=0)

    # Optional because not in use yet
    openai_ai_key: str | None = None
    database_url: str | None = None

    # Authorized procurement portal sessions
    portal_sessions_enabled: bool = False

    portal_session_storage_dir: Path = Field(
        default_factory=lambda: Path.home() / ".elevate" / "portal_sessions"
    )

    portal_session_max_age_hours: int = Field(
        default=24,
        ge=1,
        le=168,
    )

    portal_session_keyring_service: str = "elevate-solicitation-finder"

    # Solicitation document acquisition
    document_downloads_enabled: bool = False

    document_storage_dir: Path = Field(
        default_factory=lambda: Path.home() / ".elevate" / "documents"
    )

    document_max_size_mb: int = Field(
        default=100,
        ge=1,
        le=500,
    )

    document_download_timeout_seconds: int = Field(
        default=180,
        ge=10,
        le=900,
    )

    document_download_max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
    )

    # ZIP archive extraction
    archive_extraction_enabled: bool = False

    archive_extraction_max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        # Prevents unrelated entries from breaking startup
        extra="ignore",
    )

    # Object storage configuration
    object_storage_enabled: bool = False
    object_storage_bucket: str = ""
    object_storage_region: str="us-east-2"
    object_storage_expected_owner: str = ""
    object_storage_aws_profile: str = ""

    object_storage_max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
    )


# Prevents program from repeatedly loading configuration every time
@lru_cache
def get_settings() -> Settings:
    return Settings()
