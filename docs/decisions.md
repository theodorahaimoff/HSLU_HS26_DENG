# Decision log

Design decisions for the pipeline, with the reason and where the idea comes from.
Newest first within each section. Status is **Decided** unless marked otherwise.

## Dashboard (29 Nov 2026)

### D19 · Dashboard: read-only account, rates from the aggregate, delays from the fact, lookup with fallback
**Access.** The Streamlit dashboard runs as its own service account (`rail-weather-dashboard`, Terraform) with
BigQuery Data Viewer on the curated dataset and Job User on the project: no bucket, no raw or staging zone, no
write right. It never uses the pipeline key, so a leaked dashboard key can't change or delete data (least
privilege, Week 4). Every query passes the user's choices as query parameters and has a cost guard
(`maximum_bytes_billed`, 1 GB). It runs in its own image, behind a Compose profile, so the local pipeline still
starts without a cloud project. It can also run on Streamlit Community Cloud (added 8 Dec 2026): the same
read-only key is then stored in the app's secrets at Streamlit. The price: a third party holds the key and anyone
with the link can run the (cached, cost-guarded) queries; the app stops working after `terraform destroy`.

**Which table answers what.** Shares (late, cancelled) come from `agg_weather_punctuality`, which stores counts,
so they can be added up over any selection and divided afterwards. Typical delays (median, 90th percentile) come
from `fact_stop_event`: a median of the aggregate's medians is not a median. A query always selects one weather
type, because a stop event appears once per type in the aggregate. Departures and arrivals are never mixed (D2).
Every comparison is against calm weather in the same selection, and every result below a minimum number of events
(100 by default) is faded, with a 95 % interval on each share. Analysts can change that threshold
in the Findings filters; the live view keeps it fixed, because travellers shouldn't have to tune a
statistics setting. The page was first called "current risk" (architecture v0.1) and renamed to "live
view" because it shows the latest measurement, not a risk estimate. A test mode (`?test_hour=` in the address)
shows a past hour of this year instead, to check the classification on real weather and for screenshots; the page
marks it clearly, and it reads the same MeteoSwiss files.

**Live view = lookup, not prediction.** The dashboard reads the latest hourly values of the stop's weather
station from the MeteoSwiss `_h_now` file (found through the STAC API like D14; the `_h_recent` file is added when
the 12-hour window needs yesterday), classifies them and looks the conditions up in the aggregate. It narrows down
as far as the history allows: this stop at this day type and time band, then this stop, then all stops at this
time, then all stops; the calm baseline comes from the same scope, and the view shows which scope it used and on
how many events it rests. Trade-off: the classification rules now exist twice, in SQL (`11_dim_weather_hour.sql`)
and in Python (`dashboard/classify.py`). Two checks keep them equal: unit tests compare the Python rules with a
row-by-row version written like the SQL, and `dashboard/check_classification.py` compares them with
`dim_weather_hour` on a loaded day. The alternative, loading the current hour through the pipeline, would make the
dashboard depend on a run more often than daily, which the batch design (D5) does not have.

## Cloud path (27 Nov 2026, final)

### D18 · Curated model: grain per table, partitioning, working values
**Tables** (dataset `rail_weather`, SQL in `transformations/bigquery/`):

| Table | One row = | Built | Partition / cluster |
|---|---|---|---|
| `fact_stop_event` | one journey at one stop on one operating day, with delays, late flags, stop role, day type, time band and the weather of its hour | per day, replaces the day | operating day / stop, line |
| `dim_weather_hour` | one weather station in one hour, with measurements and a severity level 0 to 3 per weather type | per day, replaces the day | Swiss calendar day / station |
| `dim_weather_severity` | one weather type at one severity level, with the rule in words | whole table, every run | none (29 rows) |
| `dim_station` | one of the 51 rail stops with its weather station, distance and altitude difference | whole table, every run | cluster by stop (51 rows) |
| `agg_weather_punctuality` | one weather type x severity x stop x line x day type x time band, with counts | whole table, every run | cluster by weather type, stop |

The staging views `stop_events` and `stop_events_weather` are the BigQuery versions of the midterm
views (D7, D15) and keep every row. The fact table has exactly the rows of `raw.stop_events`;
`transform_cloud.py` fails the run if the counts differ.

**Partitioning and clustering, and why.** The daily run touches one operating day, so the fact table
and the weather dimension are partitioned by day: replacing a day deletes and inserts one partition,
and the dashboard can filter by period. The dashboard filters by stop and line, so the fact is
clustered by stop, then line; the aggregate is clustered by weather type and stop, the two filters of
the findings view. Honest limit: one day is about 5,500 rows, well under a megabyte, so at this size
neither partitioning nor clustering saves money, and the whole fact table for a year (about 2 million
rows) is well under a gigabyte. We chose them because the replace-the-day logic needs partitions
anyway, and because they are what a table 100 times larger would need. With the first four days a
filtered query on the fact table reads about 0.1 MB (`sql/verification_bigquery.sql`, query 15); with 61 days
the table has 329,647 rows and a query for one day still reads that day only.

**Replace-the-day for derived tables.** `fact_stop_event` and `dim_weather_hour` are rebuilt by a
script: a temporary table with the new rows, then `DELETE` and `INSERT` for the day in one transaction.
A failure leaves the previous version, and a rerun never duplicates. The columns are defined once, by
the query (`CREATE TABLE IF NOT EXISTS ... AS SELECT ... WHERE FALSE`); after a column change the
table is dropped and rebuilt from the lake. The run for day D also rebuilds day D-1, because the
trains of D-1 after midnight get the weather of calendar day D (D15): that is why the validation query
for stop events without weather shows only the last loaded day. The aggregate is small and fully
derived, so it is rebuilt completely on every run; that is simpler and always consistent.

**Weather classification (working values).** Seven types, four levels (0 none, 1 light, 2 moderate,
3 severe), NULL when a measurement is missing, so an unknown hour is never counted as calm. Rain and
snow are separated by temperature (precipitation at 1 degC or colder is snow) and look at the hour
and at the 12-hour total, because the official rain levels are 12 and 24 hour totals
(`docs/use_case.md`). Thunderstorm and icy conditions are proxies; the stations measure no lightning,
hail or road state. Frost uses the hourly minimum air temperature at every station (changed on 30 Nov 2026: the grass
temperature exists at LUZ only and is colder at night, so it gave the stops of LUZ more frost hours than the others;
it stays in the table as `grass_temperature_min_c`). **Only the rain level 3 of 20 mm in 12 hours comes from a MeteoSwiss
source (level 2 north of the Alps); all other thresholds are our own and still have to be checked
against the MeteoSwiss threshold tables.** They live in one file (`11_dim_weather_hour.sql`) with
their wording in `10_dim_weather_severity.sql`. Findings that depend on a threshold must say so.
`calm` is the baseline: all seven types at level 0.

**Delay threshold: 3 minutes.** A departure or arrival is late from 3 minutes, the Swiss punctuality
definition (the proposal from the earlier open question). It is one variable at the top of
`20_fact_stop_event.sql`; counts, not rates, are stored in the aggregate, so a rate can be computed
for any selection. Late flags are NULL when no delay was measured, never false.

**Planned closures: at least 20 cancelled stop events and at least 30 percent of the line's stop
events on that day.** The earlier proposal was "nearly all trips cancelled". The real example
contradicts it: on 8 October the S9 had 496 of 1,084 stop events cancelled (46 percent), because a
closure covers part of a line's day. The busiest normal line that day had 7 percent (RE7, 21 of 288).
A 90 percent rule found nothing; the 30 percent rule flags S9 on 8 October and nothing on 24 to
26 November. On the 61 loaded days the rule flags nine line days: S9 (8, 9 October), IRVAE (24, 25 October),
IR70 and IR75 (7, 8 November) and S41 (17 November). They look like planned construction (weekends, repeated
consecutive days) but are not checked against the SBB construction information: a working value. Flagged rows stay in the fact
table and are left out of the aggregate.

**Known simplifications:** day type is weekday or weekend by calendar (public holidays count as
weekdays); the quantiles in the aggregate are `APPROX_QUANTILES`; an hour that occurs twice when the
clocks go back is matched once.

### D17 · Cloud path: data lake in GCS, warehouse in BigQuery, two paths
The production path runs entirely in the cloud and never needs the local PostgreSQL:
`sources -> Python -> GCS (Parquet) -> BigQuery raw -> staging views -> curated tables`
(Kestra flows `rail_weather_cloud_stops` and `rail_weather_cloud_daily`). The midterm path into
PostgreSQL stays as the development path and for reviewers without a Google Cloud project. The
scripts are the same; `--target gcs` switches the destination. Cost of two paths: two flows to keep
and explain. The local schedule is switched off so the 660 MB file is not downloaded twice every morning.

**Lake.** One Parquet object per table and operating day, named `raw/<table>/operating_day=YYYY-MM-DD/`
(`raw/stops/stops.parquet` for the stop list). The rows are those of the PostgreSQL raw tables, every
source column unchanged as text (D6), plus the load time. They are uploaded from memory, no local file.
A rerun overwrites exactly that object; an object becomes visible when its upload is complete, so a reader
never sees half a file. After the upload the script reads the row count from the file footer and fails if it
differs. **This settles the open point of D6:** the lake holds the filtered rows (about 5,500 per day,
140 KB), not the full 660 MB daily file. The full file would be about 240 GB of CSV for a year for rows we
never use. The price is that a new filter (another region or transport mode) needs a new download from the
source or the monthly archive.

**Load into BigQuery.** One load job per table and day writes into the partition (`table$YYYYMMDD`) with
`WRITE_TRUNCATE`: the day is replaced atomically, and BigQuery refuses rows that do not belong to the
partition. The stop list is a snapshot and replaces its table. `load_bigquery.py` reads the row counts of
the lake files first, so a missing file stops the run before anything changes, and compares the counts
afterwards. `validate_cloud.py` runs 17 checks (the midterm checks in BigQuery SQL, plus: no duplicate keys,
because BigQuery has no primary keys; every time text parses, because `SAFE.PARSE_DATETIME` would otherwise
give NULL silently; BigQuery rows equal lake rows) and fails the Kestra execution if one fails.

**Why not dbt.** The backlog planned dbt. We kept plain SQL files in `transformations/bigquery/` run by a
small Python script, as in the midterm. Reasons: one tool fewer in the Docker setup, the SQL is the same
kind we already explain, and the files are short. What we give up: dbt's dependency graph, generated
documentation and built-in tests; ours are `validate_cloud.py` and the row-count checks, and the run order
is a list in `transform_cloud.py`.

**Credentials.** The pipeline runs as a service account with the least rights it needs: objects in the
bucket, edit in the three datasets, create jobs in the project. A consequence we met: the role
`storage.objectAdmin` cannot read bucket settings (`storage.buckets.get` denied), so the access check lists
one object instead of reading the bucket. The key is created by hand (so it never enters the Terraform state)
and lives in `secrets/` (ignored). Scripts on a developer machine read the file; Kestra gets the key as a
secret (`SECRET_GCP_SERVICE_ACCOUNT`, base64, from `.env`) and passes it to the task container as an
environment variable, so no file is mounted and nothing is in the image or a flow. There is no fallback to
the developer's personal login: a missing permission must fail locally, not first in the cloud run.
Kestra itself stays on the laptop (D12): a VM would cost 13 to 27 USD a month of the 50 USD credit.

**One run at a time.** The cloud daily flow has `concurrency: limit: 1` (others queue). A backfill, and the
catch-up Kestra starts after the laptop was off, create several executions at once; each also rebuilds the day
before (D15), so two runs for neighbouring days would replace the same curated partitions at the same time, and
BigQuery aborts one of two transactions that change the same table. Order still matters for the 12-hour weather
windows; `sql/verification_bigquery.sql` query 16 checks them after a backfill. Added after review on 29 Nov 2026.

**Cloud ingestion requirement, confirmed by the lecturer (30 Nov 2026).** The pipeline may download the
intermediate file inside a Docker container before uploading it to Cloud Storage, as Kestra does in class;
Kestra does not have to run in the cloud, and the source need not stream directly into the bucket. What counts
is that the pipeline fetches the data from its source by itself, with nobody downloading files into a local
folder first. Our path does exactly this: the Kestra task container downloads the source file, keeps it in
memory, and uploads the filtered rows to the lake (D17, "Lake").

**Tested on 27 Nov 2026** (`docs/evidence/`): the cloud daily flow in Kestra for 25 November, a backfill of
two days (26 and 27 November as scheduled dates, so 25 and 26 November), a rerun of a loaded day with
identical counts before and after, a day that was never loaded (validation fails, exit code 1), and
8 October for the closure rule (D18).

**Loaded on 28 Nov 2026:** a backfill of the trigger dates 10 October to 24 November (operating days 9 October to
23 November, 46 days, 1.5 minutes each) on top of the days already there; the schedule added 28 November the next morning: 52 days in total, 8 October to
28 November. 24 November had been built before 23 November was loaded and had short rolling windows (found by
query 16); rebuilding it fixed that. 9 November failed `validate_day` as designed (LUZ rain); the run of 10 November rebuilt it with
the missing hours as unknown. The first attempt began at 7 October and failed in `check_transport_source`: the
dataset page lists daily files for the last 50 days only (here 9 October to 27 November), older days are in the
monthly archive that we do not read. First results and caveats: [findings.md](findings.md); evidence:
`2026-11-28_cloud_history_backfill.txt`.

**Caught up on 8 Dec 2026:** after a week with the laptop off, the schedule replayed the missed days one after the
other (operating days 30 November to 7 December, all successful): 61 days in total. Three manual reruns of loaded
days started meanwhile waited as QUEUED (`2026-12-08_kestra_executions_queued.png`).

## Source data (19 Oct 2026, after loading 9 October)

### D16 · Keep one copy of exact duplicate rows, stop on conflicting ones
The Ist-Daten file for 9 October contains 32 rows twice, identical in every column (8 journeys of
the S4 at Luzern, Horw, Luzern Allmend/Messe and Kriens Mattenhof). The check for one row per journey
and stop (D10) correctly stopped the load, but it would have failed the same way on every retry and in
every backfill over that day. An exact copy carries no information, so `transport.py` now keeps one
copy and logs how many it removed (`removed 32 exact duplicate rows`, 5,477 rows loaded). Rows with
the same journey and stop but different values still stop the load, because there is no way to tell
which one is right. 10 October had no duplicates. Found by Emre while testing.

## Weather (19 Oct 2026, after the first full runs)

### D15 · Join weather by the scheduled time of the stop event
`staging.stop_events_weather` gives every stop event the weather of its station
(`raw.stops.weather_station`, D4) in the hour of its **scheduled** time: the departure, or the
arrival at the terminus. Every row has a scheduled time, including cancelled trains, which have no
actual time; and the weather in the hour the train should have been there is the weather that could
have delayed or cancelled it.

MeteoSwiss labels each hour by its **end**, in UTC. A train at 07:40 Swiss time falls in the hour
07:00–08:00, labelled 06:00 UTC in summer and 07:00 UTC in winter. The view takes the start of the
local hour, adds one hour and converts it to UTC; tested with summer time, winter time, a cancelled
train, an hour boundary and a train after midnight.

It is a `LEFT JOIN` on station and hour, the key of `raw.weather_hourly`, so a stop event matches at
most one weather row: no row is lost or duplicated, and `transform.py` fails the run if the counts
differ (D7). A train after midnight gets the next calendar day's weather and stays without weather
until that day is loaded.

### D14 · Weather from the "recent" file, the day replaced like transport
For each of the 5 stations, `weather.py` finds the hourly "recent" file (1 January to yesterday,
updated daily, at about 04:40 Swiss time on 19 October) through the STAC API instead of a stored URL
(D8), keeps the hours that belong to the Swiss calendar day and the 7 parameters we need, with the
values unchanged, and replaces the day in one transaction (D10). Reloading picks up MeteoSwiss
corrections. A parameter a station doesn't measure stays NULL (`tre005hn` only at LUZ, snow depth
not at EGO and MOA); validation requires only the five parameters every station measures.
The "historical" files for earlier years are not read yet, so a backfill only works within the
current year.

The timestamps are UTC and mark the end of the hour. Evidence from the files: global radiation peaks
at the 12:00 stamp, and 29 March 2026, the day the clocks changed, still has 24 rows, which a file in
Swiss local time couldn't have. A Swiss calendar day therefore has 24 hours, or 23 and 25 when the
clocks change. Emre tested the script on 16 days, including the 23-hour day, and with deliberately
broken data to confirm that the checks fail.

## History (15 Oct 2026, after checking the archive)

### D13 · History from the monthly v2 archive, recent days from the daily files
The dataset page only keeps a rolling window of 50 daily files. Older days come from
[archive.opentransportdata.swiss](https://archive.opentransportdata.swiss/): one ZIP per month with all
daily files of that month, from 2016 to the last complete month. We use the **v2** ZIPs
(`ist-daten-v2-YYYY-MM.zip`), which have the same format as our daily files. v2 starts on
13 July 2025, so one year of history is October 2025 to September 2026.

Checked on September 2026 (`notebooks/01_explore_sources.ipynb`):
- 30 daily files, no missing days, one operating day per file, the same columns as the daily file;
- the archive file for 2026-09-29 is **identical** to the daily file for that day
  (2,614,536 rows, 5,419 stop events for our stops, 0 differing values);
- the BPUIC filter misses no rows at our stops (SLOID check: 0).

One loader, two download paths: the backfill reads each daily CSV straight from the ZIP
(nothing is unpacked; about 12 s per day), applies the same filter and the same replace-the-day load
(D10), and deletes the ZIP before the next month. About 16 GB of downloads and about 1.2 h of
reading for a year. File names differ in case (`IstDaten` in the archive, `istdaten` daily),
so the loader matches them case-insensitively.

**Download:** the backfill script downloads the ZIPs itself from
[archive.opentransportdata.swiss/actual_data_archive.htm](https://archive.opentransportdata.swiss/actual_data_archive.htm).
The platform's [terms of use](https://opentransportdata.swiss/en/terms-of-use/) describe the data as
freely available in machine-readable format; request limits and registration only apply to the API
services, not to file downloads. Obligation: cite opentransportdata.swiss as the source. The script is
a considerate client: one ZIP at a time, retries with a pause, each month downloaded once.

**Scope:** the full year is a one-off load for the final. The midterm backfill uses daily files
(the last 50 days), and the README asks peer reviewers to backfill two or three days, not the archive.

## Orchestration and reliability (15 Oct 2026, after the Week 5 lab)

### D12 · Kestra as the orchestrator
Kestra runs, schedules and records every pipeline run. It is the tool taught in Week 5, so our setup
follows the course lab: Kestra plus its own metadata database (`kestra-db`) next to our data database,
and each task runs our Python code in a temporary container built from our own image.
Kestra coordinates; our scripts do the work. Every script also runs without Kestra.

### D11 · One operating day per run, chosen by the scheduled date
Each script takes `--date YYYY-MM-DD`. A scheduled run processes the day before `trigger.date`,
because Ist-Daten publishes yesterday's file. A manual run uses the `operating_day` input, a text
field checked against `YYYY-MM-DD`. It was a `DATE` input first, but Kestra's backfill form sent it
as a UTC timestamp (`2026-10-07T22:00:00.000Z`) and then rejected it, so no backfill execution was
created (found on 19 October).
The scripts never use the machine's current date, so a backfill over past dates processes exactly
those days. Backfill and retry are different things: a backfill processes a missed historical day,
a retry repeats a failed attempt at the same day.

### D10 · Replace the day inside one transaction
Loading a day deletes that day's rows and inserts the new ones inside one database transaction
(`with engine.begin()`), following the course loader `ingest_months.py`:
the connection is tested before downloading, the table is locked with a short `lock_timeout` so two
runs can't replace the same day at once, and the committed row count is compared with the filtered
source count. Any mismatch or error rolls back, and the previous version of the day stays.
A rerun therefore never creates duplicates, and corrected source data replaces the old values.

### D9 · Retry temporary failures only
| Failure | Retry? |
|---|---|
| Yesterday's file not published yet | Yes, `check_transport_source`: every 30 min, 4 attempts |
| Network or database connection error | Yes, ingestion tasks: every 2 min, 3 attempts |
| Missing or renamed column, wrong credentials, a bug | Not on purpose. The script fails with a clear message, but see below |
| Validation failure | No. `validate_day` has no retry: checking the same data again gives the same answer |

The retry is set on the Kestra task, and Kestra can't tell a temporary failure from a permanent one.
So a permanent error in an ingestion task also runs all three attempts, fails the same way each time
(on 9 October: three downloads of 681 MB), and then fails the run. No data changes, because every
attempt rolls back (D10). The scripts themselves never retry.

### D8 · Check the source first, validate after loading
The daily flow is `check_transport_source → ingest_transport → ingest_weather → validate_day → transform`.
The check finds the day's file link on the dataset page before anything is downloaded. The server
refuses `HEAD` requests (403), so unlike the course's `check_source.py` the check uses a streamed
`GET` that reads only the headers. The service points file is found the same way: its download URL
changes when the file is republished (the URL from 11 October returned 404 on 15 October), so no
script stores a fixed download URL.
Validation fails the execution, it never only warns: the day has rows, every stop has a weather
station, and every flag and status column only holds expected values.

## Data quality and transformation (15 Oct 2026, from Week 4)

### D7 · Flag rows instead of dropping them
No row is silently removed. Rows without a measured time and cancelled trains stay in the data with
a status column. Exploration showed that `UNBEKANNT` (undocumented, about 11 %) is exactly the
status of cancelled trains, and `PROGNOSE` (under 1 %) is an unconfirmed forecast for a train that ran. Delay values are only computed from `REAL` times and
are NULL otherwise. The reviewed table has the same row count as the loaded table, and every
exclusion can be counted. This follows the Week 4 `report_status` pattern.

### D6 · Filter to our stops at ingestion, keep everything else unchanged
A daily Ist-Daten file is about 2.6 M rows and 658 MB, too much to keep a year of it in local
PostgreSQL. Ingestion keeps only rows for our 51 stops and trains (product compared
case-insensitively), with every column unchanged. All cleaning and flagging happens afterwards.
**Final version (decided in D17):** the lake holds the same filtered rows as Parquet, one object per day,
so the curated tables can be rebuilt from the lake after a rule changes (Week 6). The full daily file is
not kept.

## Ingestion design (Week 4 terms)

### D5 · Batch, pull, full load per period. Not CDC
| Source | Timing | Control | Scope |
|---|---|---|---|
| Ist-Daten v2 | Batch, daily | Pull | Full load of each day's file, replacing that day |
| Service Points v2 | Batch, rarely | Pull | Full snapshot of the stop list |
| SwissMetNet | Batch, daily | Pull | Reload the day, so MeteoSwiss corrections are picked up |

Daily freshness is enough: the users look at historical patterns, and no action becomes impossible
if data is a day old. Streaming would add cost and complexity without benefit.

## Earlier decisions (pitch and exploration)

- **D4** Stops mapped to the nearest SwissMetNet station, skipping stations with more than 300 m
  altitude difference. Result: LUZ, EGO, MOA, SPF, CHZ.
- **D3** Service points filtered in code (canton LU, stop point, geolocation, TRAIN), never from a
  GUI export. Ist-Daten `BPUIC` joins to the service point `number`.
- **D2** Separate `arrival_delay` and `departure_delay`, plus a stop role (origin, terminus,
  intermediate). Luzern is mostly a terminus or origin, but some trains reverse there and have both.
- **D1** Canton Lucerne, rail only, hourly weather. Analytical use case, no machine learning.

## Still to agree

- ~~Delay threshold~~ Working value 3 minutes, both measures kept (D18). To be confirmed by the team.
- ~~Planned closures~~ Rule changed after checking 8 October: 30 percent and 20 cancelled events (D18).
  Nine line days are flagged on the 61 days (see D18); not yet compared with the SBB construction information.
- Thresholds of the weather classification: own working values except rain level 3 (D18). Check them
  against the MeteoSwiss threshold tables before results are reported.
- History to load: one year (October 2025 to September 2026) is possible from the v2 archive (D13), but
  not loaded. The cloud path holds the 61 days 8 October to 7 December 2026: the daily files of the source
  cover the last 50 days only. Going further back needs the monthly archive (the transport loader would have to
  read the ZIPs, not written) and, for October to December 2025, the yearly "historical" weather files (D14).
  Decision for the final: we report the 61 days and say that most of the winter is missing (findings.md).
- Republished files: the Ist-Daten file for 13 October changed again on 15 October. Reloading the
  day before yesterday as well would pick up such corrections. (The 09:00 schedule itself is safe:
  transport is there by about 05:15, weather by about 04:40.)
- Comparing like with like: in the first eight days, weekends had far fewer late departures than
  weekdays, a bigger difference than between wet and dry days. The aggregate now carries day type and
  time band (D18) so conditions can be compared within them; the dashboard has to use that.
- ~~Frost and ice without ground temperature~~ Done as proposed by Emre: ground temperature where it
  exists (LUZ), else the air temperature (`tre200hn`); frost is less precise at the other four stations (D18).