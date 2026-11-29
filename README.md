# Weather Impact on Rail Punctuality in the Canton of Lucerne

**DENG HS26 – Data Engineering Project, Hochschule Luzern** \
Emre Sen · Theodora Haimoff


**In short:** a batch pipeline that joins actual train operations data with official
MeteoSwiss weather measurements for the canton of Lucerne, and a **Streamlit dashboard**
where commuters can explore our findings and check the **current delay and cancellation
risk** for their station based on today's weather.

---

## 1. Problem and use case

Train delays and cancellations are more frequent in bad weather, but commuters have no
concrete answer to questions like:

- *"What is the chance my train in the canton of Lucerne is late when it rains or snows, and by how much?"*
- *"How severe does the weather have to be before trains get cancelled?"*

This project builds an end-to-end batch data pipeline that combines **actual train
operations data** with **official MeteoSwiss weather measurements**, classifies the weather
by type and severity, and produces curated tables that answer these questions. The results
are made available to users through a **Streamlit dashboard** with two views:

- **Findings:** how delays and cancellations change with weather type and severity, compared with calm/dry weather, and which stations and lines are most affected.
- **Current risk:** the user selects their station, the dashboard fetches the latest MeteoSwiss measurement, classifies it, and shows the historical probability and typical size of a delay or cancellation under these conditions.

**Intended users**

| User | Need |
|---|---|
| Commuters in the canton of Lucerne (primary) | Check in the dashboard how likely their train is to be delayed or cancelled given the current weather |
| Analysts / regional transport planners (secondary) | Explore in the dashboard (or query directly) which lines and stations are most weather-sensitive |

**Data product:**

1. **Streamlit dashboard** (user-facing) with the findings and current-risk views described above.
2. **Curated analytical tables** in BigQuery (final solution) that feed the dashboard: delay
   distributions and cancellation rates per weather type, severity level, station, line and
   time of day, compared against a calm/dry-weather baseline.

**Important caveat:** delays and cancellations have many causes (technical faults, staff
issues, accidents, personal injuries). The data contains no cause information, so results
are **correlations and conditional probabilities, not causal effects**. See
[docs/use_case.md](docs/use_case.md).

## 2. Scope

| Dimension | Scope |
|---|---|
| Transport mode | Rail only (`PRODUKT_ID = Zug`, compared case-insensitively) |
| Region | The 51 rail stops in the canton of Lucerne, mapped to 5 MeteoSwiss stations |
| Period | Ist-Daten v2, available from 13 July 2025; planned history: one year (October 2025 to September 2026) plus daily updates |
| Weather granularity | Hourly |
| Weather types | Rain, wind, heat, frost (measured); snow, thunderstorms, icy conditions (derived) |

Buses, trams and boats are excluded to keep the project focused and to avoid operators
with incomplete real-time data. The scope and every data decision are checked against the
real data in [notebooks/01_explore_sources.ipynb](notebooks/01_explore_sources.ipynb).

## 3. Data sources

| Source | Content | Access | Update |
|---|---|---|---|
| [opentransportdata.swiss – Ist-Daten v2](https://data.opentransportdata.swiss/dataset/ist-daten-v2) | Scheduled vs. actual arrival/departure times, cancellations, per stop event | Daily CSV, link read from the dataset page (rolling window of the last 50 days); monthly v2 ZIPs in the [archive](https://archive.opentransportdata.swiss/actual_data_archive.htm) for older days | Daily: the previous operating day is available by about 05:15 Swiss time |
| [opentransportdata.swiss – Service Points v2](https://data.opentransportdata.swiss/dataset/service-point-v2) | Stop master data incl. canton and WGS84 coordinates, used for the stop list and weather-station mapping ([cookbook](https://opentransportdata.swiss/en/cookbook/masterdata-cookbook/servicepoints/)) | CSV (current-state file), link read from the dataset page on every run, full snapshot | Daily |
| [MeteoSwiss Open Data – SwissMetNet](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations) | Hourly precipitation, temperature, wind gusts per station (5 stations), plus station metadata | STAC API (`data.geo.admin.ch`), CSV per station | Historical (yearly), recent (1 January to yesterday, updated daily), now |

Details (schema, volume, quality risks): [docs/data_sources.md](docs/data_sources.md)

## 4. Architecture (v1.0, final)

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
    D["<b>Streamlit dashboard</b><br/>findings, current risk"]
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

**Legend:** unmarked arrows = data flow (batch) · ⚙ = control (Kestra starts tasks, Terraform provisions resources) · dotted arrow and dashed box = not part of the production path (PostgreSQL is the development path from the midterm). The dashboard reads the curated tables with a read-only account, plus the latest MeteoSwiss hour for its current-risk view (D19). Kestra keeps its execution history in its own database (kestra-db), separate from the pipeline data.

Kestra runs the daily flow `check_transport_source → ingest_transport → ingest_weather → load_bigquery →
validate_day → transform` for the previous operating day. The ingestion tasks write one Parquet object per
table and day to the GCS data lake; BigQuery loads the day into the raw zone, a view layer types and flags
it, and curated tables (fact, dimensions, one aggregate) answer the analytical questions. Every step
replaces exactly its day, so reruns and backfills never duplicate. The production path does not use the local
PostgreSQL; only the orchestrator runs on the laptop (cost, see D12 and D17). Full description, storage
zones, grains and what changed since the pitch: [docs/architecture/architecture_v1.0.md](docs/architecture/architecture_v1.0.md).
The earlier versions stay in [v0.1](docs/architecture/architecture_v0.1.md) (pitch) and
[v0.2](docs/architecture/architecture_v0.2.md) (midterm, local pipeline) to show how the design evolved.

## 5. Design decisions

Every design choice, its reason and its source (course material or our data exploration) is
recorded in [docs/decisions.md](docs/decisions.md). The evidence for the data decisions is in
[notebooks/01_explore_sources.ipynb](notebooks/01_explore_sources.ipynb), where each section ends
with the decision it supports.

## 6. Repository structure

```
.
├── README.md
├── CONTRIBUTING.md                 # workflow and commit message convention
├── LICENSE                         # Apache 2.0 (code; data keeps its source licences)
├── .gitignore                      # secrets, data files, Terraform state, IDE files
├── .env.example                    # example configuration; copy to .env (never committed)
├── requirements.txt                # Python dependencies, pinned (pipeline image and notebooks)
├── compose.yaml                    # PostgreSQL, pgAdmin, Kestra and Kestra's database; dashboard (profile)
├── Dockerfile                      # image that Kestra uses to run the ingestion scripts
├── .dockerignore
├── secrets/                        # service account key, created by you (ignored by Git)
├── docs/
│   ├── use_case.md                 # problem, users, questions, data product
│   ├── data_sources.md             # provenance, schema, volume, quality risks
│   ├── decisions.md                # design decisions with reasons and sources
│   ├── project_plan.md             # milestones and backlog
│   ├── evidence/                   # screenshots and logs of tested runs
│   └── architecture/
│       ├── architecture_v0.1.md    # pitch architecture (kept to show the evolution)
│       ├── architecture_v0.2.md    # midterm architecture (local pipeline)
│       └── architecture_v1.0.md    # final architecture: cloud flow, zones, grains, changes since v0.1
├── notebooks/
│   └── 01_explore_sources.ipynb    # data exploration: evidence for the decisions
├── orchestration/
│   ├── application.yaml            # Kestra configuration
│   └── flows/                      # Kestra flows: rail_weather_cloud_stops/_daily (production), rail_weather_stops/_daily (local development)
├── ingestion/                      # pipeline steps: stops, check_source, transport, weather (--target postgres|gcs), load_bigquery, validate_cloud, transform_cloud, validate, transform (local)
├── sql/                            # schema.sql, verification.sql (PostgreSQL); bigquery/schema.sql, verification_bigquery.sql (BigQuery)
├── transformations/                # PostgreSQL staging views; bigquery/: staging views, dimensions, fact, aggregate
├── terraform/                      # GCP infrastructure: bucket, three datasets, service account, roles
├── dashboard/                      # Streamlit dashboard: app, views, classification, own Dockerfile and requirements, tests
└── data/                           # downloaded source files, one folder per source, not committed
```

## 7. Setup and execution

> **Status (final):** the local pipeline (steps 1 to 6) was tested in the midterm on eleven consecutive
> operating days, including a rerun, a backfill and a source file with duplicate rows. The cloud pipeline
> (section "Cloud pipeline" below) was tested on 27 November 2026: stop list, daily flow in Kestra, a two-day
> backfill, a rerun with identical counts and two failure cases; see [docs/evidence/](docs/evidence/). The history
> of one year is not loaded yet (see section 9). The dashboard (section "Dashboard" below) is tested against fake
> data; its results are only meaningful once the history is loaded.
>
> Two paths use the same scripts: **local** (steps 1 to 6, PostgreSQL, no cloud account needed, for development
> and for reviewers without a Google Cloud project) and **cloud** (production: GCS and BigQuery).

**Requirements:** Docker with Docker Compose v2 (Docker Desktop includes both). For the
notebooks and for running scripts without Kestra only: Python 3.13. For the cloud path also: a Google Cloud
project with billing, [`gcloud`](https://cloud.google.com/sdk/docs/install) and [Terraform](https://developer.hashicorp.com/terraform/install) 1.5 or newer.

**1. Configure**

```sh
git clone https://github.com/theodorahaimoff/HSLU_HS26_DENG.git
cd HSLU_HS26_DENG
cp .env.example .env
```

Replace every example password in `.env` **before** the first start: database passwords are set
when a database is created, and editing `.env` later does not change them.

**2. Build the pipeline image**

```sh
docker build -t deng-rail-weather:local .
```

Rebuild after every change to `ingestion/` or `sql/`; otherwise Kestra runs the old code.

**3. Start the services**

```sh
docker compose config --quiet    # no output means the configuration is valid
docker compose up -d
docker compose ps                # wait until postgres and kestra-db are healthy
```

| Service | Address | Login |
|---|---|---|
| Kestra | [localhost:8080](http://localhost:8080) | `KESTRA_USER` / `KESTRA_PASSWORD` from `.env` |
| pgAdmin | [localhost:8086](http://localhost:8086) | `PGADMIN_DEFAULT_EMAIL` / `PGADMIN_DEFAULT_PASSWORD` |

pgAdmin starts without a server. Choose **Add New Server**, give it any name, and on the
**Connection** tab enter host `postgres` (the service name inside the Docker network, not
`localhost`), port `5432`, and `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` from `.env`.

**4. Add the flows to Kestra**

In Kestra, open **Flows → Create**, paste the content of
`orchestration/flows/rail_weather_stops.yaml` and save. Repeat for
`orchestration/flows/rail_weather_daily.yaml`.

**5. Run the pipeline**

1. Execute `rail_weather_stops` once. It loads the 51 stops and their weather stations.
2. Execute `rail_weather_daily` and type an `operating_day` from the last few days as
   `YYYY-MM-DD`, e.g. `2026-10-16`. The input is a text field and rejects any other format.
3. Execute the same day again: the logs say how many rows of the earlier load were replaced, and
   the row counts stay the same, because each run replaces that day.
4. Backfill: in `rail_weather_daily`, open **Triggers** and choose **Backfill executions** on
   `daily_schedule`, e.g. start `2026-10-12 00:00`, end `2026-10-13 23:59`, then
   **Execute backfill**. Each scheduled date (09:00) loads the day before it, so this loads 11 and
   12 October. Leave `operating_day` as it is: backfills ignore it.

Each daily file is about 660 MB to download, so keep test runs to a few days.

**6. Verify**

Run the queries in `sql/verification.sql` in pgAdmin: rows per operating day, the 51 stops, the
hourly weather (120 rows per day: 5 stations × 24 hours), the weather join and the quality checks. The `validate_day` task runs the same checks after every load and fails the
execution if one doesn't pass. Screenshots of tested runs are in [docs/evidence/](docs/evidence/).

**Cloud pipeline (production path)**

The cloud path needs your own Google Cloud project (the one of the team is not shared). Cost: the pipeline has no
running service; a day of data is about 140 KB in the lake, and the free tier of BigQuery covers the queries.
Set a budget alert first (Billing → Budgets, e.g. 10 USD) so nothing can surprise you.

1. **Log in and select the project.** The Terraform provider uses your login, no key is written anywhere.

   ```sh
   gcloud auth login
   gcloud auth application-default login
   gcloud config set project <your-project-id>
   ```

2. **Create the infrastructure.** Terraform creates the bucket, the three BigQuery datasets (raw, staging, curated),
   the pipeline service account and its roles (object admin on the bucket, data editor on the datasets, job user on the project),
   and the read-only dashboard service account (data viewer on the curated dataset, job user on the project).

   ```sh
   cd terraform
   cp terraform.tfvars.example terraform.tfvars   # set project_id; ignored by Git
   terraform init
   terraform plan                                  # read what will be created
   terraform apply
   terraform output                                # the values for .env
   cd ..
   ```

3. **Create the service account key** (by hand, so it never enters the Terraform state; `secrets/` is ignored by Git).

   ```sh
   mkdir -p secrets
   gcloud iam service-accounts keys create secrets/pipeline-key.json \
       --iam-account=rail-weather-pipeline@<your-project-id>.iam.gserviceaccount.com
   ```

4. **Fill in `.env`** (see the cloud section of `.env.example`): `GCP_PROJECT_ID`, `GCS_BUCKET`, the dataset names from
   `terraform output`, `GOOGLE_APPLICATION_CREDENTIALS=secrets/pipeline-key.json` for scripts on your machine, and
   for Kestra the same key as one line:

   ```sh
   base64 < secrets/pipeline-key.json | tr -d '\n'    # paste the output as GCP_KEY_BASE64 in .env
   ```

5. **Rebuild the image and restart the services** so Kestra reads the new settings.

   ```sh
   docker build -t deng-rail-weather:local .
   docker compose up -d
   ```

6. **Add the cloud flows to Kestra** (Flows → Create, paste, save): `orchestration/flows/rail_weather_cloud_stops.yaml` and
   `orchestration/flows/rail_weather_cloud_daily.yaml`. The schedule of the local `rail_weather_daily` is switched off
   (`disabled: true`) so both flows do not download the 660 MB file every morning. Paste the current version of that
   flow as well, otherwise Kestra keeps running the old one.

7. **Run it.**
   1. Execute `rail_weather_cloud_stops` once: the stop list goes to the data lake.
   2. Execute `rail_weather_cloud_daily` with an `operating_day` from the last 50 days, e.g. `2026-11-25`. The six
      tasks end in the curated tables. Execute the same day again: the counts do not change.
   3. Backfill like in step 5 of the local path, on the trigger of `rail_weather_cloud_daily`.
   4. If `validate_day` fails, the day does not reach the curated tables. Read the log: it names the check. A real
      example is a weather station without a measurement for a whole day (LUZ rain on 9 November 2026, see section 9).

8. **Verify.** Run the queries of `sql/verification_bigquery.sql` in the BigQuery console after replacing
   `your-gcp-project-id` (rows per day, duplicates, partitioning and clustering, delays, the weather classification, and the
   answers to the analytical questions of [docs/use_case.md](docs/use_case.md)). After a backfill, query 16 must return no rows
   (the rolling weather windows are complete). The `validate_day` task runs 17 checks on every day.
   Output of a tested run: [docs/evidence/2026-11-27_bigquery_verification_output.txt](docs/evidence/2026-11-27_bigquery_verification_output.txt).

9. **Without Kestra** (optional): install `requirements.txt` into a Python 3.13 environment and run the steps by hand.
   The scripts read `.env` and need no flags besides the day.

   ```sh
   python -m ingestion.stops --target gcs
   python -m ingestion.transport --date 2026-11-25 --target gcs
   python -m ingestion.weather   --date 2026-11-25 --target gcs
   python -m ingestion.load_bigquery   --date 2026-11-25
   python -m ingestion.validate_cloud  --date 2026-11-25
   python -m ingestion.transform_cloud --date 2026-11-25
   ```

10. **Clean up** when the project is over. This deletes the bucket, the datasets and all data (`allow_destroy_with_data` in
    `terraform/variables.tf`; set it to `false` before the first `apply` if you want to be protected from this).

    ```sh
    cd terraform && terraform destroy
    ```

### Dashboard (Streamlit)

The dashboard reads the curated tables in BigQuery, so the cloud pipeline must have loaded at least a few days
first. It runs as its own read-only service account and never uses the pipeline key.

1. **Create the dashboard key** (the account was created by `terraform apply`; the key by hand, never committed):

   ```sh
   gcloud iam service-accounts keys create secrets/dashboard-key.json \
       --iam-account=rail-weather-dashboard@<your-project-id>.iam.gserviceaccount.com
   ```

   In `.env`: `GCP_PROJECT_ID`, `BQ_DATASET` (as for the pipeline) and `DASHBOARD_CREDENTIALS=secrets/dashboard-key.json`.

2. **Start it in Docker** (it has its own image and only starts with its profile, so `docker compose up` for the local
   pipeline still works without a cloud project):

   ```sh
   docker compose --profile dashboard up -d --build dashboard
   ```

   Open http://localhost:8501. Without Docker: `pip install -r dashboard/requirements.txt`, then
   `streamlit run dashboard/app.py`.

3. **What you see.** *Current risk*: choose a stop; the dashboard reads the latest hourly MeteoSwiss values of its
   weather station (`_h_now` file, STAC API), classifies them with the same rules as the pipeline and looks up how
   often trains were late or cancelled in those conditions, at this stop and time of day if there is enough
   history, otherwise more widely (the scope is shown). *Findings*: shares of late departures or arrivals and
   cancellations per weather type and severity against calm weather, typical delays, time of day, and the most
   weather-sensitive stops and lines. Results below a minimum number of events are faded. Decisions: D19.

4. **Check it.** `pytest dashboard/tests` runs the classification tests and every view against fake data (no cloud
   needed). `python dashboard/check_classification.py --date 2026-11-25` (pipeline key, repository venv) compares the
   dashboard's classification with `dim_weather_hour` for a loaded day and fails on any difference.

**Stop and reset**

```sh
docker compose stop        # stop, keep all data
docker compose down        # remove containers, keep data volumes
docker compose down -v     # also delete all loaded data and Kestra history
```

**Exploration notebooks (optional):** create a virtual environment, install
`requirements.txt`, start only the database with `docker compose up -d postgres`, and keep
`POSTGRES_HOST=localhost` in `.env`. Downloaded files go to `data/<source>/`.

## 8. Project plan and collaboration

See [docs/project_plan.md](docs/project_plan.md). Our workflow and commit message
convention ([Conventional Commits](https://www.conventionalcommits.org/)) are described in
[CONTRIBUTING.md](CONTRIBUTING.md).

## 9. Known limitations

Most limitations come from the sources themselves. The right column shows how the pipeline deals
with each one.

| Limitation | How we handle it |
|---|---|
| Ist-Daten has no cause of delay | Results are reported as correlations and conditional probabilities, not causal effects |
| Planned closures look like disruptions (8 Oct 2026: 496 of the 558 cancelled stop events were on the S9, 46 percent of its stop events) | Flagged by a rule (30 percent and 20 cancelled stop events of a line per day); those rows are kept but left out of the weather comparison (D18). The rule rests on one known closure, so it is a working value |
| Journeys without real-time data are missing from Ist-Daten entirely | Can't be detected in the data; documented |
| About 1 % of times are only forecasts (`PROGNOSE`) | Flagged and kept, without a delay value, so they stay countable (D7) |
| Weather is measured at five stations, up to 14 km from a stop | Distance and altitude difference are stored per stop, so weak matches can be identified (D4) |
| Snow, thunderstorms and icy conditions aren't measured directly; automatic snow depth isn't quality-checked | Derived from precipitation, temperature and gusts; snow is treated as the least reliable weather type |
| MeteoSwiss warning levels are defined for regional forecasts | Applied to measured station values; documented with the severity levels |
| Weather (UTC, hour labelled by its end) and trains (Swiss local time) use different times | Converted in the staging join (D15); a train after midnight gets its weather once the next day is loaded |
| Weather ingestion reads the "recent" files, so backfills work within the current year | The yearly "historical" files and the monthly Ist-Daten archive are **not added yet**: the cloud tables hold only a few days (8 October, 24 to 26 November 2026), so the findings of the aggregate prove nothing yet |
| Download links are read from the dataset pages | The source check fails with a clear message if a page changes (D8) |
| The dashboard's "current risk" is not a live prediction | It combines the latest weather measurement with historical probabilities from the batch pipeline, and shows the scope and number of events it rests on (D19) |
| The weather rules exist twice: in SQL for the pipeline and in Python for the dashboard's current measurement | `dashboard/check_classification.py` compares both on a loaded day; tests compare the Python rules with a row-by-row version of the SQL (D19) |
| Frost and icy conditions use the ground temperature at LUZ but the air temperature at the other four stations | Stops served by LUZ get frost hours more often, so station comparisons for frost and icy are biased; the dashboard says so next to them. To be decided by the team (D18) |
| The severity thresholds of the weather types are our own working values, except rain level 3 (20 mm in 12 h) | Kept in one file and described in `dim_weather_severity`; to be checked against the MeteoSwiss threshold tables before results are reported (D18) |
| A weather station can miss a measurement for hours or days (LUZ rain on 8 to 10 November 2026: 7, 0 and 17 of 24 hours) | A day where a station has no value at all for a core parameter fails validation and does not reach the curated tables; hours with a gap are classified unknown (NULL), never calm. MeteoSwiss may correct the file later, and a rerun of the day picks it up |
| Delay threshold (3 minutes) and the weekday/weekend split are simple choices | One variable in the SQL; public holidays count as weekdays (D18) |
| The schedule only fires while the laptop and Docker run | After a longer stop Kestra replays the missed days when it starts (observed on 27 November 2026 for the local flow, which had not run since 19 October). A VM would remove the dependency but costs 13 to 27 USD a month of the 50 USD credit (D17) |
| Terraform state is a local file; one person at a time can run `apply`, and losing the file means importing the resources again | Acceptable for two people; a GCS backend would be the fix |
| `allow_destroy_with_data = true` lets `terraform destroy` delete data; the service account key is a long-lived file | Chosen for a student project that is destroyed at the end; production would set it to `false` and use keyless authentication |
| Two paths (PostgreSQL and cloud) must both be kept working | The scripts are shared (`--target`); the local path is the development path and is not scheduled (D17) |

## 10. Data attribution

- Transport data: Open Data Platform Mobility Switzerland (opentransportdata.swiss).
- Weather data: Source: MeteoSwiss.