"""The data lake: raw files in Google Cloud Storage, as Parquet.

Layout (one object per table and operating day, so a rerun overwrites exactly that object):

    raw/stops/stops.parquet                                          full snapshot of the stop list
    raw/stop_events/operating_day=YYYY-MM-DD/stop_events.parquet     rail rows at our stops, one day
    raw/weather_hourly/operating_day=YYYY-MM-DD/weather_hourly.parquet   hourly weather, one day

The files hold the same rows and columns as the raw tables in PostgreSQL (values unchanged, D6) plus
the load time. They are uploaded straight from memory: no local file is needed (D17).
"""
import io
from datetime import date, datetime, timezone
from functools import lru_cache

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from google.api_core.exceptions import Forbidden, NotFound
from google.cloud import storage

from ingestion.gcp import get_credentials, get_settings

STOPS_PATH = "raw/stops/stops.parquet"


def day_path(table: str, day: date) -> str:
    return f"raw/{table}/operating_day={day.isoformat()}/{table}.parquet"


@lru_cache(maxsize=1)
def _bucket() -> storage.Bucket:
    settings = get_settings()
    client = storage.Client(project=settings.project, credentials=get_credentials())
    return client.bucket(settings.bucket)


def uri(path: str) -> str:
    return f"gs://{get_settings().bucket}/{path}"


def check_access() -> None:
    """Test access before downloading anything large (like check_connection for PostgreSQL).

    Lists one object instead of reading the bucket itself: the pipeline role (objectAdmin) works on
    objects only, it deliberately cannot read bucket settings (least privilege, terraform/main.tf).
    """
    try:
        next(iter(_bucket().list_blobs(max_results=1)), None)
    except Forbidden as problem:
        raise SystemExit(f"No access to bucket {_bucket().name}: check the key and the roles. {problem}") from problem
    except NotFound as problem:
        raise SystemExit(f"Bucket {_bucket().name} not found: run terraform apply and check GCS_BUCKET in .env.") from problem


def write_table(rows: pd.DataFrame, path: str) -> int:
    """Upload rows as one Parquet object, replacing any earlier version, and check what arrived.

    Replacing is one step: the new object becomes visible when the upload is finished, so a reader
    sees the old or the new version, never half a file. Returns the number of rows written.
    """
    rows = rows.copy()
    rows["ingested_at"] = datetime.now(timezone.utc)
    buffer = io.BytesIO()
    pq.write_table(pa.Table.from_pandas(rows, preserve_index=False), buffer,
                   compression="snappy", coerce_timestamps="us")
    buffer.seek(0)
    blob = _bucket().blob(path)
    blob.upload_from_file(buffer, content_type="application/octet-stream")
    stored = row_count(path)
    if stored != len(rows):
        raise ValueError(f"{path}: {stored} rows stored but {len(rows)} uploaded.")
    return stored


def read_table(path: str) -> pd.DataFrame:
    blob = _bucket().blob(path)
    if not blob.exists():
        raise SystemExit(f"{uri(path)} does not exist: run the matching load first (stops before the daily run).")
    return pq.read_table(io.BytesIO(blob.download_as_bytes())).to_pandas()


def exists(path: str) -> bool:
    return _bucket().blob(path).exists()


def row_count(path: str) -> int:
    """Rows in a Parquet object, read from the file footer."""
    blob = _bucket().blob(path)
    if not blob.exists():
        raise SystemExit(f"{uri(path)} does not exist.")
    return pq.read_metadata(io.BytesIO(blob.download_as_bytes())).num_rows
