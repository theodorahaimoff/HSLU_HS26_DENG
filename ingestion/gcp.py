"""Settings and credentials for the cloud path (Google Cloud Storage and BigQuery).

Settings come from environment variables. In Kestra the flow sets them; on your own machine they are
read from the repository's .env file (variables that are already set are not overwritten).

Credentials are the key of the pipeline service account (least privilege, see terraform/main.tf):
- on your own machine: GOOGLE_APPLICATION_CREDENTIALS = path to the key file (relative paths start at
  the repository folder);
- in Kestra: the flow passes the content of the key as GCP_SERVICE_ACCOUNT_JSON from a Kestra secret,
  so the task container needs no mounted file.
There is no fallback to your personal gcloud login on purpose: the pipeline must run with the rights
of the service account only, otherwise a missing permission would stay unnoticed until the cloud run.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from google.oauth2 import service_account

REPO = Path(__file__).resolve().parent.parent
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


@dataclass(frozen=True)
class Settings:
    project: str
    region: str
    bucket: str
    raw: str          # BigQuery dataset of the raw zone
    staging: str      # BigQuery dataset of the staging views
    curated: str      # BigQuery dataset of the curated tables


def _setting(name: str, default: str | None = None) -> str:
    value = os.environ.get(name) or default
    if not value:
        raise SystemExit(f"Missing setting {name}: copy .env.example to .env and fill it in "
                         "(the values come from 'terraform output').")
    return value


def get_settings() -> Settings:
    load_dotenv(REPO / ".env")
    return Settings(
        project=_setting("GCP_PROJECT_ID"),
        region=_setting("GCP_REGION", "europe-west6"),
        bucket=_setting("GCS_BUCKET"),
        raw=_setting("BQ_DATASET_RAW", "rail_weather_raw"),
        staging=_setting("BQ_DATASET_STAGING", "rail_weather_staging"),
        curated=_setting("BQ_DATASET", "rail_weather"),
    )


def get_credentials() -> service_account.Credentials:
    """Credentials of the pipeline service account. Fails fast with a clear message."""
    load_dotenv(REPO / ".env")
    key_content = os.environ.get("GCP_SERVICE_ACCOUNT_JSON")
    if key_content:
        return service_account.Credentials.from_service_account_info(json.loads(key_content), scopes=SCOPES)
    key_file = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if not key_file:
        raise SystemExit("No credentials: set GOOGLE_APPLICATION_CREDENTIALS (path to the service account "
                         "key) in .env, or GCP_SERVICE_ACCOUNT_JSON in the Kestra flow.")
    path = Path(key_file)
    path = path if path.is_absolute() else REPO / path
    if not path.is_file():
        raise SystemExit(f"Key file {path} not found: create it with gcloud, see the README (section 7).")
    return service_account.Credentials.from_service_account_file(str(path), scopes=SCOPES)
