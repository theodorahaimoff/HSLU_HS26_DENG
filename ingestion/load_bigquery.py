"""Load one operating day from the GCS data lake into the BigQuery raw zone.

    python -m ingestion.load_bigquery --date 2026-10-08

1. Create the raw tables if they don't exist (sql/bigquery/schema.sql).
2. Load the stop list snapshot, replacing the table.
3. Load the day's stop events and weather, each replacing exactly that day's partition.
4. Compare the rows in BigQuery with the rows in the Parquet files (read from the file footer).
   A difference fails the run: the lake is the source of truth, BigQuery must match it.

Safe to repeat: every load replaces what it loads, so a rerun or a backfill never duplicates a day (D17).
"""
import sys

from ingestion import lake, warehouse
from ingestion.cli import operating_day_argument


def main() -> None:
    day = operating_day_argument(__doc__)
    lake.check_access()
    # Read what the lake holds first: a missing file stops the run before anything in BigQuery changes.
    expected = {table: lake.row_count(lake.day_path(table, day)) for table in ("stop_events", "weather_hourly")}
    warehouse.run_file(warehouse.BQ_SCHEMA_SQL)

    stops_rows = warehouse.load_parquet(warehouse.table_id("raw", "stops"), lake.uri(lake.STOPS_PATH))
    print(f"raw.stops: {stops_rows} rows from {lake.uri(lake.STOPS_PATH)}")

    failed = 0
    for table in ("stop_events", "weather_hourly"):
        path = lake.day_path(table, day)
        warehouse.load_parquet(warehouse.table_id("raw", table, day), lake.uri(path))
        stored = warehouse.scalar(
            f"SELECT COUNT(*) FROM `{warehouse.table_id('raw', table)}` WHERE operating_day = @day", day)
        ok = stored == expected[table]
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  raw.{table} {day}: {stored:,} rows in BigQuery, "
              f"{expected[table]:,} in {lake.uri(path)}")
    if failed:
        print(f"{day}: BigQuery does not match the data lake", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
