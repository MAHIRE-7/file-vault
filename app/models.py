"""SQLAlchemy ORM models for Document Vault."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Document(Base):
    """Metadata record for a document stored privately in Amazon S3."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True, autoincrement=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    s3_key: Mapped[str] = mapped_column(
        String(512), nullable=False, unique=True, index=True
    )
    content_type: Mapped[str] = mapped_column(String(127), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:
        return (
            f"<Document id={self.id} filename={self.filename!r} "
            f"size={self.file_size}>"
        )
