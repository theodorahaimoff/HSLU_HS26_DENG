"""BigQuery helpers shared by the cloud scripts: client, SQL files with settings filled in, jobs."""
from datetime import date
from functools import lru_cache
from pathlib import Path
from string import Template

from google.cloud import bigquery

from ingestion.gcp import REPO, get_credentials, get_settings

BQ_SCHEMA_SQL = REPO / "sql" / "bigquery" / "schema.sql"
BQ_TRANSFORMATIONS = REPO / "transformations" / "bigquery"


@lru_cache(maxsize=1)
def get_client() -> bigquery.Client:
    settings = get_settings()
    return bigquery.Client(project=settings.project, credentials=get_credentials(), location=settings.region)


def table_id(zone: str, table: str, partition_day: date | None = None) -> str:
    """Full table name. zone is raw, staging or curated. A partition day gives the decorator table$YYYYMMDD."""
    name = f"{get_settings().project}.{getattr(get_settings(), zone)}.{table}"
    return f"{name}${partition_day:%Y%m%d}" if partition_day else name


def render(path: Path) -> str:
    """Read a SQL file and fill in the project and dataset names ($project, $raw, $staging, $curated)."""
    settings = get_settings()
    return Template(path.read_text(encoding="utf-8")).substitute(
        project=settings.project, raw=settings.raw, staging=settings.staging, curated=settings.curated)


def run_sql(sql: str, day: date | None = None) -> bigquery.job.QueryJob:
    """Run a statement or script and wait for it. @day is passed when a day is given."""
    parameters = [bigquery.ScalarQueryParameter("day", "DATE", day)] if day else []
    job = get_client().query(sql, job_config=bigquery.QueryJobConfig(query_parameters=parameters))
    job.result()
    return job


def run_file(path: Path, day: date | None = None) -> None:
    run_sql(render(path), day)


def scalar(sql: str, day: date | None = None):
    """The single value a query returns."""
    parameters = [bigquery.ScalarQueryParameter("day", "DATE", day)] if day else []
    job = get_client().query(sql, job_config=bigquery.QueryJobConfig(query_parameters=parameters))
    return next(iter(job.result()))[0]


def load_parquet(destination: str, uri: str) -> int:
    """Load one Parquet object into a table or partition, replacing what was there (WRITE_TRUNCATE).

    For a partition decorator (table$YYYYMMDD) only that partition is replaced, atomically. BigQuery
    also refuses rows that don't belong to the partition, which guards against a file in the wrong place.
    Returns the number of rows loaded.
    """
    config = bigquery.LoadJobConfig(source_format=bigquery.SourceFormat.PARQUET,
                                    write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE)
    job = get_client().load_table_from_uri(uri, destination, job_config=config)
    job.result()
    return job.output_rows
