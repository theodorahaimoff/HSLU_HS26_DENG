# Project Plan and Backlog

## Milestones

| Week | Milestone | Deliverable / deadline |
|---|---|---|
| 3 | Initial pitch | README, data sources, use case, Architecture v0.1, this plan; 5-min pitch |
| 6 | Midterm submission | Repository link + commit hash/tag via ILIAS, **Thu 22 Oct 2026, 15:30** |
| 7 | Midterm defence | 10-min question-only oral defence |
| 9 | Midterm peer reviews | Two review documents via ILIAS, **12 Nov 2026** |
| 13 | Final submission | Repository link + commit hash/tag via ILIAS, **Thu 10 Dec 2026, 20:00** |
| 14 | Final defence | 10-min question-only oral defence |
| – | Final peer reviews | Two review documents via ILIAS, **31 Dec 2026** |

## Backlog

A = Emre Sen, B = Theodora Haimoff. Completed items are checked off in this file.

### Milestone 1 – Initial pitch (Week 3)

- [x] Create repository, grant access to instructors (B)
- [x] README, use case and data source documentation (A + B)
- [x] Architecture v0.1 and division of responsibilities (A + B)
- [x] Download sample Ist-Daten day and MeteoSwiss station file; confirm access works (A + B)
- [x] Prepare 5-minute pitch, both members presenting (A + B)

### Midterm – Local pipeline (Weeks 4–6)

- [x] Data exploration notebook linking every data decision to evidence (B)
- [x] Stop list in code: download service points, apply the documented filters, check 51 stops (B)
- [x] Stop-to-weather-station mapping in code (nearest station, max. 300 m altitude difference) (B)
- [x] Confirm the 5 stations measure all needed parameters (checked in the loaded hourly files) (A)
- [x] Source check and transport ingestion: one day, filtered, loaded into PostgreSQL (B)
- [x] Weather ingestion script: recent hourly files into PostgreSQL, one day per run (A)
- [x] Docker Compose: PostgreSQL, pgAdmin, Kestra and its database on a shared network; pipeline image (B)
- [x] Kestra flows: stop list and daily transport run tested (B); full run with weather, rerun and backfill (A + B)
- [x] Idempotent reruns for transport: the day is replaced in one transaction (B); weather the same way (A)
- [x] Validation after each load and verification queries for reviewers (B)
- [x] First justified transformation: staging view with stop role, time basis and arrival/departure delay from `REAL` times, every row kept (B). Weather join by scheduled hour in a second staging view (A + B)
- [x] `.env.example`, `.gitignore`, setup/run/verify instructions in README (A + B)
- [x] Architecture v0.2 with changed decisions (B; weather details by A)
- [x] Test reproducibility from a fresh clone before submission (A)

### Final – Cloud pipeline (Weeks 8–13)

- [x] Terraform: GCS bucket, three BigQuery datasets (raw, staging, curated), service account and roles (A)
- [ ] Profiling script: completeness of Lucerne rail data per operator, arrivals and departures separately (B)
- [ ] Transport backfill from monthly archive (B): not done, the final reports the last 50 days (D13)
- [ ] Weather: yearly "historical" files, so backfills reach before 1 January: not done, same reason
- [x] Load the available history: 52 days, 8 October to 28 November 2026 (46 by a Kestra backfill on 28 November, the last by the schedule; `docs/evidence/2026-11-28_cloud_history_backfill.txt`) (A)
- [x] Evaluate the aggregate on the loaded days and write the findings with their limits (`docs/findings.md`) (A)
- [x] Staging views and curated tables as SQL files run by a script; dbt is not used (D17) (A + B)
- [x] Ingestion writes directly to GCS as Parquet, no local dependency; Kestra flows `rail_weather_cloud_*` (A)
- [x] Load raw data from GCS into BigQuery (partition replaced per day), validation of 17 checks (B)
- [x] Weather type and severity classification, working thresholds still to be checked against MeteoSwiss (D18) (B)
- [x] Curated tables with documented grain (fact / dimensions / aggregate) (A + B)
- [x] Partitioning and clustering based on query patterns (A)
- [x] Data-quality checks (duplicates, missing hours, parsable times, lake equals BigQuery); share of forecast-only times is flagged, not checked (B)
- [x] Verification queries answering the analytical questions (`sql/verification_bigquery.sql`); first results on 51 days, see `docs/findings.md` (A + B)
- [x] Final architecture incl. evolution from v0.1 (`docs/architecture/architecture_v1.0.md`) (A + B)
- [x] Streamlit dashboard: findings view on the aggregate table (B)
- [x] Streamlit dashboard: current-risk view with latest MeteoSwiss measurement (B)
- [x] Dashboard container in Docker Compose (profile `dashboard`), read-only service account, documented setup (B; review A)
- [ ] Dashboard run against the loaded history: screenshots in `docs/evidence/`, `check_classification.py` output (A + B)
- [x] Known limitations documented (README section 9) (A + B)
- [ ] Reproducibility test from a fresh clone (A + B)

### Optional (only if time allows)

- [ ] Extend to additional regions or transport modes