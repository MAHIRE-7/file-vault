"""REST API endpoints for uploading, listing, inspecting, downloading, and deleting documents."""

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import ALLOWED_MIME_TYPES, get_settings
from app.database import get_db
from app.models import Document
from app.schemas import (
    DeleteResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentSummary,
    DownloadUrlResponse,
)
from app.services.s3_service import S3ServiceError, s3_service

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/documents", tags=["Documents"])

_CHUNK_SIZE = 1024 * 1024  # 1 MiB chunks for safe size enforcement


def _sanitize_filename(raw_filename: str | None) -> str:
    """Extract a clean display filename without directory traversal segments."""
    if not raw_filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A filename is required for upload.",
        )
    cleaned = Path(raw_filename.replace("\\", "/")).name.strip()
    cleaned = cleaned.replace("\x00", "").replace("\r", "").replace("\n", "")
    if not cleaned or cleaned in {".", ".."}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename.",
        )
    if len(cleaned) > 255:
        suffix = Path(cleaned).suffix[:20]
        stem = Path(cleaned).stem[: 255 - len(suffix)]
        cleaned = f"{stem}{suffix}"
    return cleaned


def _normalize_content_type(content_type: str | None) -> str:
    """Strip parameters (such as charset) and lowercase a MIME type."""
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def _validate_file_signature(extension: str, data: bytes) -> bool:
    """Verify basic file signatures so spoofed extensions are rejected."""
    if extension == ".pdf":
        return data.startswith(b"%PDF-")
    if extension == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in {".jpg", ".jpeg"}:
        return data.startswith(b"\xff\xd8\xff")
    if extension == ".docx":
        return data.startswith((b"PK\x03\x04", b"PK\x05\x06"))
    if extension == ".txt":
        sample = data[:4096]
        if b"\x00" in sample:
            return False
        try:
            sample.decode("utf-8")
        except UnicodeDecodeError:
            # Allow UTF-8 boundary split at the end of a truncated sample
            if len(data) > 4096:
                try:
                    sample[:-3].decode("utf-8")
                    return True
                except UnicodeDecodeError:
                    return False
            return False
        return True
    return False


def _escape_like(term: str) -> str:
    """Escape LIKE/ILIKE wildcard characters for safe literal substring search."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_summary(db: Session) -> DocumentSummary:
    """Compute overall vault statistics directly in PostgreSQL."""
    total_documents, total_storage_bytes = db.execute(
        select(func.count(Document.id), func.coalesce(func.sum(Document.file_size), 0))
    ).one()

    seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
    recent_uploads_count = db.execute(
        select(func.count(Document.id)).where(Document.uploaded_at >= seven_days_ago)
    ).scalar_one()

    filenames = db.execute(select(Document.filename)).scalars().all()
    type_counts: dict[str, int] = {}
    for name in filenames:
        ext = Path(name).suffix.lower().lstrip(".") or "other"
        type_counts[ext] = type_counts.get(ext, 0) + 1

    return DocumentSummary(
        total_documents=int(total_documents or 0),
        total_storage_bytes=int(total_storage_bytes or 0),
        recent_uploads_count=int(recent_uploads_count or 0),
        type_counts=type_counts,
    )


async def _read_upload_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    """Read uploaded content incrementally while enforcing max_bytes."""
    buffer = bytearray()
    total = 0
    while True:
        chunk = await upload.read(_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=(
                    f"File exceeds the maximum allowed size of "
                    f"{settings.max_upload_size_mb} MB."
                ),
            )
        buffer.extend(chunk)
    return bytes(buffer)


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document to Amazon S3 and save metadata in PostgreSQL",
)
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Validate an uploaded document, store it privately in S3, and record metadata."""
    filename = _sanitize_filename(file.filename)
    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported file type '{extension or 'unknown'}'. "
                f"Allowed types: {settings.allowed_extensions_display}."
            ),
        )

    content_type = _normalize_content_type(file.content_type)
    allowed_mimes = ALLOWED_MIME_TYPES[extension]
    if content_type not in allowed_mimes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid MIME type '{content_type or 'missing'}' for "
                f"'{extension}' file."
            ),
        )

    # Canonicalize image/jpg -> image/jpeg
    canonical_mime = "image/jpeg" if content_type == "image/jpg" else content_type

    file_bytes = await _read_upload_bounded(file, settings.max_upload_size_bytes)
    await file.close()

    if len(file_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty files cannot be uploaded.",
        )

    if not _validate_file_signature(extension, file_bytes):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"File contents do not match the declared '{extension}' format."
            ),
        )

    s3_key = s3_service.generate_s3_key(filename)

    try:
        s3_service.upload_file(
            data=file_bytes,
            s3_key=s3_key,
            content_type=canonical_mime,
        )
    except S3ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    document = Document(
        filename=filename,
        s3_key=s3_key,
        content_type=canonical_mime,
        file_size=len(file_bytes),
    )

    try:
        db.add(document)
        db.commit()
        db.refresh(document)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Database insert failed after S3 upload; rolling back S3 object.")
        try:
            s3_service.delete_file(s3_key)
        except S3ServiceError:
            logger.error("Orphaned S3 object cleanup failed for key=%s", s3_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save document metadata to the database.",
        ) from exc

    logger.info(
        "Document uploaded successfully: id=%d filename=%r size=%d",
        document.id,
        document.filename,
        document.file_size,
    )
    return DocumentResponse.model_validate(document)


@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List uploaded documents with optional search and sorting",
)
def list_documents(
    search: str | None = Query(default=None, max_length=255),
    file_type: str | None = Query(default=None, max_length=20),
    sort: Literal["newest", "oldest", "name", "size"] = Query(default="newest"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    """Return documents matching the optional filters plus overall vault statistics."""
    stmt = select(Document)

    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        stmt = stmt.where(Document.filename.ilike(pattern, escape="\\"))

    if file_type and file_type.strip():
        ext = file_type.strip().lower().lstrip(".")
        if ext == "jpg":
            stmt = stmt.where(
                Document.filename.ilike("%.jpg") | Document.filename.ilike("%.jpeg")
            )
        elif ext in {"pdf", "png", "jpeg", "docx", "txt"}:
            stmt = stmt.where(Document.filename.ilike(f"%.{ext}"))

    order_map = {
        "newest": Document.uploaded_at.desc(),
        "oldest": Document.uploaded_at.asc(),
        "name": func.lower(Document.filename).asc(),
        "size": Document.file_size.desc(),
    }
    stmt = stmt.order_by(order_map[sort], Document.id.desc()).limit(limit)

    documents = db.execute(stmt).scalars().all()
    summary = _build_summary(db)

    return DocumentListResponse(
        items=[DocumentResponse.model_validate(doc) for doc in documents],
        filtered_count=len(documents),
        summary=summary,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    summary="Get metadata for a single document",
)
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Fetch metadata for one document by its database ID."""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    return DocumentResponse.model_validate(document)


@router.get(
    "/{document_id}/download",
    response_model=DownloadUrlResponse,
    summary="Generate a short-lived S3 pre-signed download URL",
)
def download_document(
    document_id: int,
    db: Session = Depends(get_db),
) -> DownloadUrlResponse:
    """Generate a temporary pre-signed URL so the browser downloads directly from S3."""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    try:
        download_url = s3_service.generate_presigned_download_url(
            s3_key=document.s3_key,
            original_filename=document.filename,
            content_type=document.content_type,
        )
    except S3ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return DownloadUrlResponse(
        id=document.id,
        filename=document.filename,
        download_url=download_url,
        expires_in=settings.presigned_url_expiry_seconds,
    )


@router.delete(
    "/{document_id}",
    response_model=DeleteResponse,
    summary="Delete a document from both Amazon S3 and PostgreSQL",
)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
) -> DeleteResponse:
    """Delete the file from S3 first, then remove its metadata record from PostgreSQL."""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    deleted_filename = document.filename
    deleted_id = document.id

    try:
        s3_service.delete_file(document.s3_key)
    except S3ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to delete file from S3; database record kept. {exc}",
        ) from exc

    try:
        db.delete(document)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception(
            "Database delete failed after S3 deletion for document id=%d", deleted_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="File removed from S3, but deleting metadata from PostgreSQL failed.",
        ) from exc

    logger.info("Document deleted: id=%d filename=%r", deleted_id, deleted_filename)
    return DeleteResponse(
        message="Document deleted successfully.",
        id=deleted_id,
        filename=deleted_filename,
    )
