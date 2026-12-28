"""Pydantic schemas for API requests and responses."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentResponse(BaseModel):
    """Public metadata returned for a stored document."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    s3_key: str
    content_type: str
    file_size: int
    uploaded_at: datetime


class DocumentSummary(BaseModel):
    """Aggregate dashboard statistics computed from PostgreSQL."""

    total_documents: int
    total_storage_bytes: int
    recent_uploads_count: int
    type_counts: dict[str, int]


class DocumentListResponse(BaseModel):
    """Paginated/filtered document list paired with global vault statistics."""

    items: list[DocumentResponse]
    filtered_count: int
    summary: DocumentSummary


class DownloadUrlResponse(BaseModel):
    """Short-lived pre-signed Amazon S3 download URL response."""

    id: int
    filename: str
    download_url: str
    expires_in: int


class DeleteResponse(BaseModel):
    """Confirmation returned after deleting a document from S3 and PostgreSQL."""

    message: str
    id: int
    filename: str


class HealthResponse(BaseModel):
    """Application, database, and object storage health report."""

    status: str
    app_name: str
    environment: str
    database: str
    s3: str
    max_upload_size_mb: int
    details: dict[str, str] | None = None
