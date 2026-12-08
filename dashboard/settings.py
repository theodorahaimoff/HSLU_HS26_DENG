"""Settings and the BigQuery client of the dashboard.

The dashboard only READS the curated dataset, with its own read-only service account
(terraform/main.tf: rail-weather-dashboard, BigQuery Data Viewer on the curated dataset + Job User).
It never uses the pipeline key: a leaked dashboard key can't change or delete data.

Settings come from environment variables: in Docker Compose the service sets them, on your own machine
they are read from the repository's .env file (variables that are already set are not overwritten).
On Streamlit Community Cloud there is no key file: the key is a [gcp_service_account] table in the app's
secrets, and the other settings are top-level secrets, which Streamlit also exposes as environment variables.
"""
import os
from dataclasses import dataclass
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from google.cloud import bigquery
from google.oauth2 import service_account

REPO = Path(__file__).resolve().parent.parent
# Running a query is creating a job, which the read-only OAuth scopes don't allow. What the account may
# do is limited by its IAM roles (read only), not by the scope.
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


class SettingsError(Exception):
    """A setting or the key is missing; the message says what to do."""


@dataclass(frozen=True)
class Settings:
    project: str
    region: str
    curated: str
    key_file: Path | None
    key_info: dict | None = None

    def table(self, name: str) -> str:
        return f"`{self.project}.{self.curated}.{name}`"


def _key_from_secrets() -> dict | None:
    try:
        return dict(st.secrets["gcp_service_account"]) if "gcp_service_account" in st.secrets else None
    except FileNotFoundError:  # no secrets file: the normal case locally and in Docker Compose
        return None


def get_settings() -> Settings:
    key_info = _key_from_secrets()  # first: loading the secrets also sets the environment variables
    load_dotenv(REPO / ".env")
    project = os.environ.get("GCP_PROJECT_ID", "")
    if not project or project == "your-gcp-project-id":
        raise SettingsError("GCP_PROJECT_ID is not set: fill in .env (values from 'terraform output').")
    key_file = None
    if key_info is None:
        key = os.environ.get("DASHBOARD_CREDENTIALS", "")
        if not key:
            raise SettingsError("DASHBOARD_CREDENTIALS is not set: path to the key of the dashboard service account "
                                "(README, section 7, Dashboard).")
        key_file = Path(key) if Path(key).is_absolute() else REPO / key
        if not key_file.is_file():
            raise SettingsError(f"Key file {key_file} not found: create it with gcloud (README, section 7, Dashboard).")
    return Settings(
        project=project,
        region=os.environ.get("GCP_REGION") or "europe-west6",
        curated=os.environ.get("BQ_DATASET") or "rail_weather",
        key_file=key_file,
        key_info=key_info,
    )


def get_client(settings: Settings) -> bigquery.Client:
    if settings.key_info:
        credentials = service_account.Credentials.from_service_account_info(settings.key_info, scopes=SCOPES)
    else:
        credentials = service_account.Credentials.from_service_account_file(str(settings.key_file), scopes=SCOPES)
    return bigquery.Client(project=settings.project, credentials=credentials, location=settings.region)
