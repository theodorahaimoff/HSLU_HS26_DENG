"""Load one operating day of Ist-Daten, either into raw.stop_events (PostgreSQL) or into the GCS lake.

    python -m ingestion.transport --date 2026-10-08                  # local PostgreSQL (development)
    python -m ingestion.transport --date 2026-10-08 --target gcs     # cloud path (production, D17)

1. Test the connection and read our 51 stop numbers (raw.stops, or the stop list in the lake).
2. Find and download the day's file into a temporary folder (deleted afterwards).
3. Keep the rail rows at our stops, every column unchanged (D6), and check they belong to that day.
4. PostgreSQL: replace that day in one transaction (D10): lock the table, delete the day, insert,
   compare the committed count with the filtered count. Any error rolls back and the previous
   version stays, so a rerun never creates duplicates.
   GCS: upload the day as one Parquet object. A rerun overwrites exactly that object and checks the
   row count of what arrived.
"""
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from sqlalchemy import text

from ingestion import lake
from ingestion.cli import day_and_target_arguments
from ingestion.db import check_connection, ensure_schema, get_engine
from ingestion.sources import SourceNotAvailable, download, find_daily_link, read_rail_rows


def our_stop_numbers(engine) -> set[str]:
    with engine.begin() as connection:
        ensure_schema(connection)
        numbers = set(connection.scalars(text("SELECT number FROM raw.stops")))
    if not numbers:
        raise SystemExit("raw.stops is empty: load the stop list first (python -m ingestion.stops).")
    return numbers


def lake_stop_numbers() -> set[str]:
    numbers = set(lake.read_table(lake.STOPS_PATH)["number"])
    if not numbers:
        raise SystemExit("The stop list in the lake is empty: load it first (python -m ingestion.stops --target gcs).")
    return numbers


def prepare_rows(rows: pd.DataFrame, day: date, source_file: str) -> pd.DataFrame:
    """Check the rows belong to the requested day, remove exact duplicates, then add the load columns."""
    if rows.empty:
        raise ValueError(f"The file has no rail rows at our stops for {day}: wrong file or changed filter values.")
    days_in_file = set(rows["BETRIEBSTAG"].unique())
    if days_in_file != {day.strftime("%d.%m.%Y")}:
        raise ValueError(f"Expected operating day {day:%d.%m.%Y} only, the file contains {sorted(days_in_file)}.")
    # Exact copies of a row carry no information, so one copy is kept (D16; 32 pairs on 9 Oct 2026).
    exact = int(rows.duplicated().sum())
    if exact:
        print(f"{day}: removed {exact} exact duplicate rows from the source file")
        rows = rows.drop_duplicates()
    # Same journey and stop with different values: we can't tell which is right, so stop.
    conflicts = int(rows.duplicated(["FAHRT_BEZEICHNER", "BPUIC"]).sum())
    if conflicts:
        raise ValueError(f"{conflicts} rows share a journey and stop but differ: the table key (D10) "
                         "would be violated and the right row can't be chosen.")

    prepared = rows.rename(columns=str.lower)
    prepared.insert(0, "operating_day", day)
    prepared["source_file"] = source_file
    return prepared


def load_day(engine, day: date, rows: pd.DataFrame) -> int:
    """Replace one operating day in raw.stop_events inside one transaction."""
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL lock_timeout = '10s'"))
        ensure_schema(connection)
        # Two runs for the same day can't replace it at the same time
        connection.execute(text("LOCK TABLE raw.stop_events IN SHARE ROW EXCLUSIVE MODE"))
        deleted = connection.execute(
            text("DELETE FROM raw.stop_events WHERE operating_day = :day"), {"day": day}
        ).rowcount
        rows.to_sql("stop_events", connection, schema="raw", if_exists="append",
                    index=False, chunksize=1_000, method="multi")
        committed = connection.scalar(
            text("SELECT COUNT(*) FROM raw.stop_events WHERE operating_day = :day"), {"day": day}
        )
        if committed != len(rows):
            raise ValueError(f"{committed} rows in the table but {len(rows)} filtered; rolling back {day}.")
    return deleted


def download_day(day: date, stop_numbers: set[str]) -> tuple[pd.DataFrame, int, str]:
    """Download one day's file, keep the rail rows at our stops. Returns rows, rows in file, file name."""
    url = find_daily_link(day.isoformat())
    with TemporaryDirectory() as folder:
        path = download(url, Path(folder) / f"{day.isoformat()}_istdaten.csv")
        rows, total = read_rail_rows(path, stop_numbers)
    return rows, total, url.rsplit("/", 1)[-1]


def main() -> None:
    day, target = day_and_target_arguments(__doc__)
    engine = get_engine() if target == "postgres" else None
    try:
        if engine is not None:
            check_connection(engine)
            stop_numbers = our_stop_numbers(engine)
        else:
            lake.check_access()
            stop_numbers = lake_stop_numbers()

        rows, total, source_file = download_day(day, stop_numbers)
        prepared = prepare_rows(rows, day, source_file=source_file)
        print(f"{day}: {total:,} rows in file, {len(prepared):,} rail rows at our stops "
              f"({prepared['bpuic'].nunique()} of {len(stop_numbers)} stops)")

        if engine is not None:
            replaced = load_day(engine, day, prepared)
            print(f"{day}: committed {len(prepared):,} rows to raw.stop_events "
                  f"(replaced {replaced:,} rows of an earlier load)")
        else:
            path = lake.day_path("stop_events", day)
            stored = lake.write_table(prepared, path)
            print(f"{day}: wrote {stored:,} rows to {lake.uri(path)}")
    except SourceNotAvailable as problem:
        print(f"{day}: {problem}", file=sys.stderr)
        sys.exit(1)
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
