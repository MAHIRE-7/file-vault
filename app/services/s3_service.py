"""Amazon S3 storage integration using Boto3.

All objects are stored privately (no public ACLs). Downloads are served only
through short-lived pre-signed URLs generated on the backend.
"""

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

_SAFE_KEY_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
_ASCII_FILENAME_CHARS = re.compile(r'[^A-Za-z0-9._ ()-]+')


class S3ServiceError(RuntimeError):
    """Raised when an Amazon S3 operation fails or is misconfigured."""


class S3Service:
    """Encapsulates private object operations against an Amazon S3 bucket."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._client: BaseClient | None = None

    @property
    def bucket_name(self) -> str:
        bucket = self._settings.s3_bucket_name.strip()
        if not bucket:
            raise S3ServiceError(
                "S3_BUCKET_NAME is not configured. Set it in your .env file."
            )
        return bucket

    def _get_client(self) -> BaseClient:
        """Lazily build and cache a configured Boto3 S3 client."""
        if self._client is not None:
            return self._client

        client_kwargs: dict = {
            "service_name": "s3",
            "region_name": self._settings.aws_default_region or "ap-south-1",
            "config": Config(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=30,
            ),
        }

        access_key = self._settings.aws_access_key_id.strip()
        secret_key = self._settings.aws_secret_access_key.strip()
        if access_key and secret_key:
            client_kwargs["aws_access_key_id"] = access_key
            client_kwargs["aws_secret_access_key"] = secret_key
        elif access_key or secret_key:
            raise S3ServiceError(
                "Both AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY must be set together."
            )

        self._client = boto3.client(**client_kwargs)
        return self._client

    @staticmethod
    def generate_s3_key(original_filename: str) -> str:
        """Build a collision-resistant, path-safe S3 object key."""
        base_name = Path(original_filename).name
        safe_name = _SAFE_KEY_CHARS.sub("_", base_name).strip("._") or "document"
        if len(safe_name) > 120:
            stem = Path(safe_name).stem[:100]
            suffix = Path(safe_name).suffix[:20]
            safe_name = f"{stem}{suffix}"

        now = datetime.now(timezone.utc)
        unique_id = uuid4().hex
        return f"documents/{now:%Y}/{now:%m}/{unique_id}_{safe_name}"

    @staticmethod
    def _build_content_disposition(filename: str) -> str:
        """Create a safe RFC 5987 Content-Disposition attachment header."""
        clean_name = Path(filename).name.replace("\r", "").replace("\n", "")
        ascii_fallback = _ASCII_FILENAME_CHARS.sub("_", clean_name).strip() or "document"
        encoded_utf8 = quote(clean_name, safe="")
        return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded_utf8}"

    def upload_file(
        self,
        data: bytes,
        s3_key: str,
        content_type: str,
    ) -> None:
        """Upload raw file bytes to the private S3 bucket."""
        bucket = self.bucket_name
        try:
            client = self._get_client()
            client.put_object(
                Bucket=bucket,
                Key=s3_key,
                Body=data,
                ContentType=content_type,
                ServerSideEncryption="AES256",
                # Intentionally omit ACL so the bucket stays strictly private.
            )
            logger.info("Uploaded object to S3: key=%s size=%d", s3_key, len(data))
        except NoCredentialsError as exc:
            logger.error("AWS credentials are missing for S3 upload.")
            raise S3ServiceError(
                "AWS credentials are missing or invalid. Check your .env file."
            ) from exc
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "Unknown")
            logger.error("S3 upload failed with ClientError code=%s", error_code)
            raise S3ServiceError(f"S3 upload failed ({error_code}).") from exc
        except BotoCoreError as exc:
            logger.error("S3 upload failed with BotoCoreError: %s", exc.__class__.__name__)
            raise S3ServiceError("Could not connect to Amazon S3 to upload the file.") from exc

    def generate_presigned_download_url(
        self,
        s3_key: str,
        original_filename: str,
        content_type: str,
        expires_in: int | None = None,
    ) -> str:
        """Generate a short-lived pre-signed GET URL for a private S3 object."""
        bucket = self.bucket_name
        expiry = expires_in or self._settings.presigned_url_expiry_seconds
        disposition = self._build_content_disposition(original_filename)

        try:
            client = self._get_client()
            url: str = client.generate_presigned_url(
                ClientMethod="get_object",
                Params={
                    "Bucket": bucket,
                    "Key": s3_key,
                    "ResponseContentDisposition": disposition,
                    "ResponseContentType": content_type,
                },
                ExpiresIn=expiry,
            )
            logger.info(
                "Generated pre-signed download URL: key=%s expires_in=%ds",
                s3_key,
                expiry,
            )
            return url
        except NoCredentialsError as exc:
            logger.error("AWS credentials missing while generating pre-signed URL.")
            raise S3ServiceError(
                "AWS credentials are missing or invalid. Check your .env file."
            ) from exc
        except (ClientError, BotoCoreError) as exc:
            logger.error(
                "Failed to generate pre-signed URL: %s", exc.__class__.__name__
            )
            raise S3ServiceError("Could not generate a download URL from S3.") from exc

    def delete_file(self, s3_key: str) -> None:
        """Delete an object from the private S3 bucket."""
        bucket = self.bucket_name
        try:
            client = self._get_client()
            client.delete_object(Bucket=bucket, Key=s3_key)
            logger.info("Deleted object from S3: key=%s", s3_key)
        except NoCredentialsError as exc:
            logger.error("AWS credentials missing for S3 delete.")
            raise S3ServiceError(
                "AWS credentials are missing or invalid. Check your .env file."
            ) from exc
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "Unknown")
            logger.error("S3 delete failed with ClientError code=%s", error_code)
            raise S3ServiceError(f"S3 delete failed ({error_code}).") from exc
        except BotoCoreError as exc:
            logger.error("S3 delete failed with BotoCoreError: %s", exc.__class__.__name__)
            raise S3ServiceError("Could not connect to Amazon S3 to delete the file.") from exc

    def check_connection(self) -> tuple[bool, str]:
        """Verify S3 bucket access with a lightweight HeadBucket call."""
        bucket = self._settings.s3_bucket_name.strip()
        if not bucket:
            return False, "not_configured"
        try:
            client = self._get_client()
            client.head_bucket(Bucket=bucket)
            return True, "connected"
        except NoCredentialsError:
            logger.warning("S3 health check failed: credentials missing.")
            return False, "credentials_missing"
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "ClientError")
            logger.warning("S3 health check failed: code=%s", error_code)
            return False, f"error:{error_code}"
        except BotoCoreError as exc:
            logger.warning("S3 health check failed: %s", exc.__class__.__name__)
            return False, "unreachable"
        except S3ServiceError:
            return False, "misconfigured"


s3_service = S3Service()
