# Architecture v1.0 (final)

**Status:** the pipeline as built for the final submission (December 2026): orchestrated ingestion into a
cloud data lake, loading into BigQuery, curated tables for the dashboard. The pitch version
([v0.1](architecture_v0.1.md)) and the midterm version ([v0.2](architecture_v0.2.md)) stay in the
repository to show how the design evolved. Reasons for every change are in
[../decisions.md](../decisions.md), mainly D17 and D18. Evidence of tested runs is in
[../evidence/](../evidence/).

## Overview

```mermaid
%%{init: {"block": {"padding": 30}}}%%
block-beta
  columns 5
  block:EXT:1
    columns 1
    T1["External sources"]
    S1["<b>Ist-Daten v2</b><br/>daily files + monthly archive"]
    space
    S2["<b>Service Points v2</b><br/>current stop list"]
    space
    S3["<b>MeteoSwiss</b><br/>SwissMetNet, hourly"]
  end
  block:DC:1
    columns 1
    T2["Local · Docker Compose"]
    K["<b>Kestra</b><br/>schedule, retries, backfills"]
    space
    I["<b>Task containers</b><br/>Python scripts, service account key as secret"]
    space
    PG[("<b>PostgreSQL</b><br/>development path only")]
  end
  block:GCP:2
    columns 2
    T3["Google Cloud · europe-west6"]:2
    space
    G[("<b>GCS data lake</b><br/>Parquet, one object per table and day")]
    space
    space
    TF["<b>Terraform</b><br/>bucket, datasets, service account, roles"]
    B[("<b>BigQuery</b><br/>raw → staging views → curated")]
  end
  block:USE:1
    columns 1
    T4["Users"]
    D["<b>Streamlit dashboard</b><br/>live view, findings"]
    space
    V["<b>Verification queries</b><br/>sql/verification_bigquery.sql"]
  end

  S1 --> I
  S2 --> I
  S3 --> I
  K -- "⚙ starts" --> I
  I -- "upload" --> G
  G -- "load job" --> B
  I -. "dev only" .-> PG
  B --> D
  B --> V
  TF -- "⚙ provisions" --> G
  TF -- "⚙ provisions" --> B

  classDef title fill:none,stroke:none,font-weight:bold
  classDef box fill:#ffffff,stroke:#444,color:#111
  classDef later fill:#ffffff,stroke:#999,color:#666,stroke-dasharray:4 3
  class T1,T2,T3,T4 title
  class S1,S2,S3,K,I,TF,G,B,V,D box
  class PG later
  style EXT fill:#f4f4f4,stroke:#8a8a8a
  style DC fill:#eaf2fb,stroke:#2f6db3
  style GCP fill:#eaf6ee,stroke:#2e8b57
  style USE fill:#fdf4e6,stroke:#b37a2f
```

**Legend:** unmarked arrows = data flow (batch) · ⚙ = control (Kestra starts tasks, Terraform provisions
resources) · dotted arrow and dashed box = not part of the production path: PostgreSQL is the
development path from the midterm. The dashboard reads the curated tables with a read-only service account,
plus the latest MeteoSwiss hour for its live view (D19).
Kestra keeps its own execution history in a separate database (`kestra-db`, not drawn).

The production path never touches the local PostgreSQL: the sources are read by a Python task, written to
the bucket, loaded into BigQuery and transformed there. Only the orchestrator runs on the laptop.

## The daily flow

Kestra runs `rail_weather_cloud_daily` every day at 09:00 Swiss time for the **previous operating day**
(the scheduled date minus one day, never the machine's clock; D11). A backfill over past dates processes
exactly those days, and a manual run takes the day from the execution form.

| Task | Script | What it does | On failure |
|---|---|---|---|
| `check_transport_source` | `ingestion/check_source.py` | Finds the day's file on the dataset page | Retries every 30 min, 4 attempts |
| `ingest_transport` | `ingestion/transport.py --target gcs` | Downloads the day (about 660 MB) to a temporary folder, keeps the rail rows at our 51 stops, writes them as one Parquet object (about 140 KB), checks the row count of what arrived | Retries every 2 min, 3 attempts; an interrupted upload leaves the previous object |
| `ingest_weather` | `ingestion/weather.py --target gcs` | The 7 parameters for the 5 stations and the hours of that Swiss calendar day (120 rows), one Parquet object | Same as transport |
| `load_bigquery` | `ingestion/load_bigquery.py` | Loads the stop list and the day into the raw tables, replacing the day's partition, and compares BigQuery with the lake | Retries every 2 min, 3 attempts; a missing lake file stops the run before anything changes |
| `validate_day` | `ingestion/validate_cloud.py` | 17 checks on the raw day: rows, keys, known values, parsable times, all weather hours, plausible values, BigQuery equals lake | No retry: the execution fails |
| `transform` | `ingestion/transform_cloud.py` | Builds the staging views, the dimensions, the fact for day and day-1, the weather classification and the aggregate; checks the fact keeps every row | No retry |

The setup flow `rail_weather_cloud_stops` writes the stop list (51 stops, each with its weather station)
to the lake once, and again when the service points change. The local flows `rail_weather_stops` and
`rail_weather_daily` still exist for development; the schedule of the latter is switched off.

Every script also runs without Kestra (`python -m ingestion.<script> --date YYYY-MM-DD`).

## Storage zones

**Data lake** (bucket `<project>-datalake`, Parquet, values unchanged as in the source; D6, D17)

| Object | One object = | Replaced by |
|---|---|---|
| `raw/stops/stops.parquet` | the stop list with weather station mapping | every run of `rail_weather_cloud_stops` |
| `raw/stop_events/operating_day=YYYY-MM-DD/stop_events.parquet` | one operating day of rail stop events at our stops | a rerun of that day |
| `raw/weather_hourly/operating_day=YYYY-MM-DD/weather_hourly.parquet` | one Swiss calendar day of hourly weather, 5 stations | a rerun of that day |

**BigQuery** (three datasets, one per zone, created by Terraform)

| Dataset | Table / view | One row = | Partition / cluster |
|---|---|---|---|
| `rail_weather_raw` | `stops` | one stop | – |
| | `stop_events` | one journey at one stop on one operating day, source columns as text | operating day / stop |
| | `weather_hourly` | one weather station in one hour | Swiss calendar day / station |
| `rail_weather_staging` | `stop_events` (view) | same as raw: typed times, stop role, basis of each time, delays in minutes | – |
| | `stop_events_weather` (view) | same, plus the weather of the hour of the scheduled time (D15) | – |
| `rail_weather` | `fact_stop_event` | one journey at one stop on one operating day, with late flags, day type, time band, closure flag and the weather classification | operating day / stop, line |
| | `dim_weather_hour` | one weather station in one hour, with a severity level per weather type | Swiss calendar day / station |
| | `dim_weather_severity` | one weather type at one severity level, with its rule | – |
| | `dim_station` | one rail stop with its weather station | stop |
| | `agg_weather_punctuality` | one weather type x severity x stop x line x day type x time band, as counts | weather type, stop |

Grains, partitioning and the working values of the classification are explained in D18. The model has one
fact table with the dimensions `dim_station` and `dim_weather_hour` (joined by stop number and by weather
station and hour) and one aggregate that answers the questions of [../use_case.md](../use_case.md).

## Re-runs, backfills and failures

| Situation | What happens |
|---|---|
| The same day runs twice | The lake object is overwritten, the raw partition is replaced by a load job, the fact and weather partitions are deleted and inserted in one transaction. Counts stay the same ([evidence](../evidence/2026-11-27_cloud_rerun_and_failure_cases.txt)) |
| Backfill over several days | Kestra creates one execution per scheduled date, each for its own day, one after the other; tested with two days and with 46 days (1.5 minutes each, [evidence](../evidence/2026-11-28_cloud_history_backfill.txt)). The source offers daily files for the last 50 days only |
| The source file is late | `check_transport_source` retries for up to 90 minutes, then fails |
| The source changes its columns | The ingestion script fails with the column names; the retries fail the same way, nothing is loaded |
| A load is interrupted | A GCS object and a BigQuery partition are replaced completely or not at all; a transformation is one transaction |
| A day is missing in the lake | `load_bigquery` stops before it changes anything; `validate_cloud` fails |
| A rule or threshold changes | Drop the derived tables and rebuild them from the lake, day by day (the aggregate in one step) |

## What changed since v0.1

The changes of the midterm (v0.2: Kestra, replace-the-day, flagging instead of dropping, the weather join,
source links read from the dataset pages) are in [v0.2](architecture_v0.2.md#what-changed-since-v01). Since then:

| Area | v0.1 (pitch) | v0.2 (midterm) | v1.0 (final) | Why | Decision |
|---|---|---|---|---|---|
| Storage | GCS and BigQuery planned | PostgreSQL only | GCS lake and BigQuery in production, PostgreSQL for development | The task demands a cloud pipeline that does not depend on local storage | D17 |
| Raw files | Raw files in GCS | Rows in PostgreSQL | Parquet per table and day, filtered rows | Cheap, typed, one object per rerun; the full daily file would be 240 GB a year | D6, D17 |
| Loading | – | One transaction per day | Object overwrite, partition `WRITE_TRUNCATE`, transaction for derived tables | The same replace-the-day guarantee in the cloud | D10, D17 |
| Infrastructure | Terraform planned | – | Terraform: bucket, three datasets, service account, roles | Reproducible, destroyable, reviewable | D17 |
| Transformation | Open (dbt planned in the backlog) | SQL views run by a script | SQL files run by a script, in BigQuery | One tool fewer; dbt's graph and tests replaced by our own checks | D17 |
| Data model | Fact, dimensions, aggregate (planned) | Staging only | `fact_stop_event`, two dimensions plus a severity legend, one aggregate | Grain per table, partitioned and clustered for the dashboard's filters | D18 |
| Weather | Type and severity (planned) | Raw hourly values | Seven types, four levels, NULL when unknown; own working thresholds | The official warnings are not open data | D18 |
| Closures | – | Proposal: nearly all trips cancelled | 30 percent and 20 cancelled stop events per line and day | 8 October: the S9 closure was 46 percent | D18 |
| Secrets | – | Passwords in `.env` | Service account key in `secrets/`, a Kestra secret in the task | No key in the repo, the image or a flow | D17 |
| Orchestrator | Open | Kestra, local | Kestra, local (unchanged) | A VM would use a quarter to half of the credit | D12 |

## Costs

The Google Cloud credit is about 50 USD. The pipeline has no running service: storage for a year is
about 50 MB of Parquet in the lake and well under 1 GB in BigQuery (free tier: 10 GB of storage and
1 TB of queries per month), and Kestra runs on the laptop. A query on the fact table with a filter on the
operating day reads about 0.1 MB. At the end `terraform destroy` removes everything, including the data
(`allow_destroy_with_data`).

## Responsibilities

| Area | Lead |
|---|---|
| Transport ingestion, stop list and station mapping, source check, validation | Theodora Haimoff |
| Weather ingestion, Docker and PostgreSQL, Kestra flows and testing | Emre Sen |
| Staging transformation, verification queries | both |
| Severity classification, BigQuery loading and data quality (final) | Theodora Haimoff |
| Terraform and GCS, curated data model, dashboard container and docs (final) | Emre Sen |
