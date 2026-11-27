"""Build the staging views and the curated tables in BigQuery for one operating day.

    python -m ingestion.transform_cloud --date 2026-10-08

Runs the files in transformations/bigquery/ in this order:
  views (staging), dimensions, then the day-scoped tables for day-1 and day, then the aggregate.
Day-scoped tables replace exactly one day inside a transaction, so a rerun never duplicates. Day-1 is
rebuilt as well because its trains after midnight get the weather of the day that was loaded now (D15).
Afterwards the script checks that the fact table has exactly the rows of the raw table (D7).
"""
import sys
from datetime import timedelta

from ingestion import warehouse
from ingestion.cli import operating_day_argument

T = warehouse.BQ_TRANSFORMATIONS


def main() -> None:
    day = operating_day_argument(__doc__)
    previous = day - timedelta(days=1)

    # (file, days to run it for). None = no day parameter, the file covers everything.
    steps = [
        ("01_staging_stop_events.sql", None),
        ("02_staging_stop_events_weather.sql", None),
        ("10_dim_weather_severity.sql", None),
        ("30_dim_station.sql", None),
        # Both days, in this order: the fact of day-1 needs the weather classification of day (D15).
        ("11_dim_weather_hour.sql", [previous, day]),
        ("20_fact_stop_event.sql", [previous, day]),
        ("40_agg_weather_punctuality.sql", None),
    ]
    for name, days in steps:
        for run_day in (days or [None]):
            warehouse.run_file(T / name, run_day)
            print(f"ran {name}" + (f" for {run_day}" if run_day else ""))

    raw = warehouse.scalar(
        f"SELECT COUNT(*) FROM `{warehouse.table_id('raw', 'stop_events')}` WHERE operating_day = @day", day)
    fact = warehouse.scalar(
        f"SELECT COUNT(*) FROM `{warehouse.table_id('curated', 'fact_stop_event')}` WHERE operating_day = @day", day)
    no_weather = warehouse.scalar(
        f"SELECT COUNT(*) FROM `{warehouse.table_id('curated', 'fact_stop_event')}` "
        "WHERE operating_day = @day AND is_calm IS NULL", day)
    if fact != raw:
        print(f"{day}: fact_stop_event has {fact:,} rows but raw.stop_events has {raw:,}", file=sys.stderr)
        sys.exit(1)
    print(f"{day}: fact_stop_event has {fact:,} rows, the same as raw.stop_events; "
          f"{no_weather:,} without a complete weather classification "
          "(hour not loaded yet, e.g. trains after midnight)")


if __name__ == "__main__":
    main()
