-- BigQuery raw zone. Run by ingestion/load_bigquery.py before every load ("IF NOT EXISTS" makes it safe
-- to repeat). The datasets themselves are created by Terraform; $project, $raw ... are filled in by
-- ingestion/warehouse.py from the settings in .env.
--
-- The tables hold the files of the data lake unchanged (D6, D17), same columns as the PostgreSQL raw
-- tables in sql/schema.sql. There are no primary keys in BigQuery: uniqueness is checked by
-- ingestion/validate_cloud.py instead.
--
-- Partitioned by operating day: a load replaces exactly one partition (WRITE_TRUNCATE on the partition),
-- so a rerun or a backfill never duplicates a day, and the daily transformation reads one partition.
-- Clustered by the column the later joins use.

-- The 51 rail stops and their weather station. Full snapshot, replaced on every load.
CREATE TABLE IF NOT EXISTS `$project.$raw.stops` (
    number                 STRING,      -- service point number = BPUIC in Ist-Daten
    sloid                  STRING,
    name                   STRING,
    canton                 STRING,
    wgs84_lat              FLOAT64,
    wgs84_lon              FLOAT64,
    height_m               FLOAT64,
    weather_station        STRING,      -- SwissMetNet abbreviation, e.g. LUZ
    station_distance_km    FLOAT64,
    station_height_diff_m  FLOAT64,
    ingested_at            TIMESTAMP
)
OPTIONS (description = 'Raw zone. One row = one rail stop in the canton of Lucerne with its assigned weather station. Snapshot of raw/stops/stops.parquet.');

-- Ist-Daten v2. One row = one stop event (one journey at one stop on one operating day).
CREATE TABLE IF NOT EXISTS `$project.$raw.stop_events` (
    operating_day        DATE,
    betriebstag          STRING,
    fahrt_bezeichner     STRING,
    betreiber_id         STRING,
    betreiber_abk        STRING,
    betreiber_name       STRING,
    produkt_id           STRING,
    linien_id            STRING,
    linien_text          STRING,
    umlauf_id            STRING,
    verkehrsmittel_text  STRING,
    zusatzfahrt_tf       STRING,
    faellt_aus_tf        STRING,
    bpuic                STRING,
    haltestellen_name    STRING,
    ankunftszeit         STRING,
    an_prognose          STRING,
    an_prognose_status   STRING,
    abfahrtszeit         STRING,
    ab_prognose          STRING,
    ab_prognose_status   STRING,
    durchfahrt_tf        STRING,
    sloid                STRING,
    source_file          STRING,        -- lineage: which file the row came from
    ingested_at          TIMESTAMP      -- when the lake file was written
)
PARTITION BY operating_day
CLUSTER BY bpuic
OPTIONS (description = 'Raw zone. One row = one stop event (operating day x journey x stop), rail only, at our 51 stops, every source column unchanged as text. One partition per operating day.');

-- SwissMetNet hourly values. One row = one weather station and one hour.
CREATE TABLE IF NOT EXISTS `$project.$raw.weather_hourly` (
    station          STRING,
    observed_at      TIMESTAMP,         -- as in the file: UTC, end of the hour
    operating_day    DATE,              -- Swiss calendar day the hour belongs to
    rre150h0         FLOAT64,           -- precipitation, hourly total (mm)
    tre200h0         FLOAT64,           -- air temperature 2 m, mean (degC)
    tre200hn         FLOAT64,           -- air temperature 2 m, minimum (degC)
    tre200hx         FLOAT64,           -- air temperature 2 m, maximum (degC)
    tre005hn         FLOAT64,           -- temperature 5 cm above grass, minimum (degC), LUZ only
    fu3010h1         FLOAT64,           -- gust peak, hourly maximum (km/h)
    htoauths         FLOAT64,           -- snow depth, automatic (cm), not at EGO and MOA
    source_file      STRING,
    ingested_at      TIMESTAMP
)
PARTITION BY operating_day
CLUSTER BY station
OPTIONS (description = 'Raw zone. One row = one SwissMetNet station and hour (UTC, end of the hour). One partition per Swiss calendar day.');
