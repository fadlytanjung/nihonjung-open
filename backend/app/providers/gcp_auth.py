"""Shared Google Cloud credentials for every GCP client (GCS, Speech-to-Text, Text-to-Speech).

Credentials come from a **service account**, NOT the gcloud CLI — relying on gcloud breaks inside
the Cloud Build → Artifact Registry → Cloud Run pipeline. `GCS_CREDENTIALS_PATH` holds either an
**inline service-account JSON** (starts with `{`) or a **file path** (e.g. `/run/secrets/sa.json`).
Empty → ADC / Cloud Run Workload Identity (the `nihonjung-run` runtime SA). There is no per-service
API key: the voice providers (ADR-019) authenticate exactly like storage does.
"""

from __future__ import annotations

import json

from app.core.config import get_settings


def load_gcp_credentials():
    """Service-account creds from inline JSON or a file path; None -> ADC/Workload Identity."""
    raw = (get_settings().gcs_credentials_path or "").strip()
    if not raw:
        return None
    from google.oauth2 import service_account

    if raw.startswith("{"):
        return service_account.Credentials.from_service_account_info(json.loads(raw))
    return service_account.Credentials.from_service_account_file(raw)
