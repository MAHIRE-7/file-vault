"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

ALLOWED_MIME_TYPES: dict[str, set[str]] = {
    ".pdf": {"application/pdf"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg", "image/jpg"},
    ".jpeg": {"image/jpeg", "image/jpg"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    },
    ".txt": {"text/plain"},
}


class Settings(BaseSettings):
    """Typed runtime settings loaded from .env and process environment."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="Document Vault")
    app_env: str = Field(default="development")
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000, ge=1, le=65535)

    database_url: str = Field(
        default="postgresql+psycopg://username:password@localhost:5432/document_vault"
    )

    aws_access_key_id: str = Field(default="")
    aws_secret_access_key: str = Field(default="")
    aws_default_region: str = Field(default="ap-south-1")
    s3_bucket_name: str = Field(default="")

    max_upload_size_mb: int = Field(default=20, ge=1, le=500)
    presigned_url_expiry_seconds: int = Field(default=300, ge=60, le=3600)

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def allowed_extensions(self) -> set[str]:
        return set(ALLOWED_MIME_TYPES.keys())

    @property
    def allowed_extensions_display(self) -> str:
        return ", ".join(ext.lstrip(".").upper() for ext in sorted(ALLOWED_MIME_TYPES))


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
