"""Check that the dashboard classifies weather exactly like the pipeline.

    python dashboard/check_classification.py --date 2026-11-25

Reads the raw hourly weather of the day and the day before (rail_weather_raw.weather_hourly), classifies it
with dashboard/classify.py, and compares every severity level and the rolling totals with the curated
table dim_weather_hour of that day. Exits with an error on any difference, so a threshold changed in
11_dim_weather_hour.sql but not in classify.py (or the other way round) is caught.

Runs with the PIPELINE settings and key (.env, GOOGLE_APPLICATION_CREDENTIALS): the dashboard's own
account can't read the raw zone, on purpose. Needs the pipeline's requirements (repository venv).
"""
import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from classify import PARAMETERS, SEVERITY_COLUMNS, classify  # noqa: E402
from ingestion import warehouse  # noqa: E402

COMPARED = SEVERITY_COLUMNS + ["is_calm", "is_snowing", "rain_12h_mm", "snow_12h_mm", "precipitation_3h_mm",
                               "window_hours_12h"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", required=True, type=date.fromisoformat, help="a day loaded in dim_weather_hour")
    day = parser.parse_args().date

    client = warehouse.get_client()
    raw = client.query(
        f"SELECT station, observed_at, operating_day, {', '.join(PARAMETERS)} "
        f"FROM `{warehouse.table_id('raw', 'weather_hourly')}` WHERE operating_day BETWEEN '{day - timedelta(days=1)}' "
        f"AND '{day}'").to_dataframe(create_bqstorage_client=False)
    curated = client.query(
        f"SELECT station, observed_at, {', '.join(COMPARED)} FROM `{warehouse.table_id('curated', 'dim_weather_hour')}` "
        f"WHERE operating_day = '{day}'").to_dataframe(create_bqstorage_client=False)
    if curated.empty:
        sys.exit(f"dim_weather_hour has no rows for {day}: choose a loaded day.")

    ours = classify(raw)
    ours = ours[ours["operating_day"] == day]
    both = curated.merge(ours[["station", "observed_at", *COMPARED]], on=["station", "observed_at"],
                         how="outer", suffixes=("_sql", "_py"), indicator=True)
    problems = []
    unmatched = both[both["_merge"] != "both"]
    if not unmatched.empty:
        problems.append(f"{len(unmatched)} hours only on one side")
    for column in COMPARED:
        # As numbers (true = 1), missing as -999: missing must match missing, never 0 or false.
        sql = pd.to_numeric(both[f"{column}_sql"].astype("Float64"), errors="coerce").fillna(-999.0)
        py = pd.to_numeric(both[f"{column}_py"].astype("Float64"), errors="coerce").fillna(-999.0)
        differs = (sql - py).abs() > 1e-9
        if differs.any():
            first = both.loc[differs, ["station", "observed_at", f"{column}_sql", f"{column}_py"]].head(5)
            problems.append(f"{column}: {int(differs.sum())} hours differ, e.g.\n{first.to_string(index=False)}")

    print(f"{day}: compared {len(both)} station hours, {len(COMPARED)} columns each")
    if problems:
        print("FAIL  dashboard/classify.py differs from 11_dim_weather_hour.sql:\n" + "\n".join(problems), file=sys.stderr)
        sys.exit(1)
    print("PASS  the dashboard classifies exactly like the pipeline")


if __name__ == "__main__":
    main()
