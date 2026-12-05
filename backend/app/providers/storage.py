"""GCS storage for source files (the sliced/full artifact we ingested).

Credentials are the shared service-account creds from `providers/gcp_auth.py`
(`GCS_CREDENTIALS_PATH`: inline JSON or a file path; empty → ADC / Workload Identity). The same SA
JSON is stored in Secret Manager (and in the local `.env`), so uploads and V4 signed URLs work
identically locally and in prod.
"""
import asyncio
import logging
from datetime import datetime, timedelta

from app.core.config import get_settings
from app.providers.gcp_auth import load_gcp_credentials

log = logging.getLogger(__name__)


def _date_prefix() -> str:
    """Generate YYYY_MM_DD prefix for date-based folder organization."""
    return datetime.now().strftime("%Y_%m_%d")


class GcsStorage:
    """Bucket-scoped client; lazily built so importing the module needs no creds/network."""

    def __init__(self) -> None:
        self._bucket = None

    def _ensure(self):
        if self._bucket is not None:
            return self._bucket
        from google.cloud import storage  # type: ignore[import-untyped]

        s = get_settings()
        creds = load_gcp_credentials()
        self._client = (
            storage.Client(project=s.gcs_project or None, credentials=creds)
            if creds
            else storage.Client(project=s.gcs_project or None)
        )
        self._bucket = self._client.bucket(s.gcs_bucket)
        return self._bucket

    async def upload(self, key: str, data: bytes, content_type: str) -> str | None:
        """Store bytes at `key`; returns `gs://bucket/key`. None if no bucket configured."""
        if not get_settings().gcs_bucket:
            return None

        def _up() -> str:
            self._ensure().blob(key).upload_from_string(data, content_type=content_type)
            return f"gs://{get_settings().gcs_bucket}/{key}"

        uri = await asyncio.to_thread(_up)
        log.info("stored source file at %s", uri)
        return uri

    async def signed_url(self, key: str, expiration: int | None = None) -> str:
        """V4 GET signed URL (the SA private key signs locally — no IAM round-trip)."""
        exp = expiration or get_settings().gcs_signed_url_expiration

        def _su() -> str:
            return self._ensure().blob(key).generate_signed_url(
                version="v4", expiration=timedelta(seconds=exp), method="GET",
            )

        return await asyncio.to_thread(_su)

    async def delete(self, key: str) -> None:
        def _del() -> None:
            self._ensure().blob(key).delete()

        await asyncio.to_thread(_del)

    async def download(self, key: str) -> bytes:
        """Download bytes from `key`."""

        def _down() -> bytes:
            return self._ensure().blob(key).download_as_bytes()

        return await asyncio.to_thread(_down)
