"""Check one operating day in the BigQuery raw zone. A green load only proves BigQuery accepted the rows (D8).

    python -m ingestion.validate_cloud --date 2026-10-08

The same checks as ingestion/validate.py, written in BigQuery SQL, plus checks that only make sense in
the cloud: BigQuery has no primary keys, so duplicates are counted; the time texts must parse; and the
rows in BigQuery must equal the rows in the data lake. Runs every check, prints each result, and exits
with an error if any fails, so the Kestra execution fails instead of only printing a warning.
"""
import sys
from datetime import date

from ingestion import lake, warehouse
from ingestion.cli import operating_day_argument
from ingestion.stops import EXPECTED_STOPS
from ingestion.validate import CORE_WEATHER, FLAGS, KNOWN_STATUS


def _t(zone: str, table: str) -> str:
    return f"`{warehouse.table_id(zone, table)}`"


STOPS, EVENTS, WEATHER = _t("raw", "stops"), _t("raw", "stop_events"), _t("raw", "weather_hourly")
STATUS_LIST = ", ".join(f"'{status}'" for status in KNOWN_STATUS)
# Hours of the Swiss calendar day: 24, or 23 / 25 when the clocks change
HOURS_IN_DAY = ("TIMESTAMP_DIFF(TIMESTAMP(DATE_ADD(@day, INTERVAL 1 DAY), 'Europe/Zurich'), "
                "TIMESTAMP(@day, 'Europe/Zurich'), HOUR)")
TIME_FORMATS = [("ankunftszeit", "%d.%m.%Y %H:%M"), ("an_prognose", "%d.%m.%Y %H:%M:%S"),
                ("abfahrtszeit", "%d.%m.%Y %H:%M"), ("ab_prognose", "%d.%m.%Y %H:%M:%S")]

CHECKS = [
    ("the stop list has the expected number of stops, each with a weather station",
     f"SELECT COUNT(*) FROM {STOPS} WHERE weather_station IS NOT NULL",
     lambda n: n == EXPECTED_STOPS),
    ("the day has rows",
     f"SELECT COUNT(*) FROM {EVENTS} WHERE operating_day = @day",
     lambda n: n > 0),
    ("one row per journey and stop (BigQuery has no primary key)",
     f"SELECT COUNT(*) FROM (SELECT 1 FROM {EVENTS} WHERE operating_day = @day "
     "GROUP BY fahrt_bezeichner, bpuic HAVING COUNT(*) > 1)",
     lambda n: n == 0),
    ("every row belongs to one of our stops",
     f"SELECT COUNT(*) FROM {EVENTS} AS e LEFT JOIN {STOPS} AS s ON s.number = e.bpuic "
     "WHERE e.operating_day = @day AND s.number IS NULL",
     lambda n: n == 0),
    ("every row is rail",
     f"SELECT COUNT(*) FROM {EVENTS} WHERE operating_day = @day AND LOWER(produkt_id) <> 'zug'",
     lambda n: n == 0),
    ("arrival and departure status only hold known values",
     f"SELECT COUNT(*) FROM {EVENTS} WHERE operating_day = @day AND ("
     f"an_prognose_status NOT IN ({STATUS_LIST}) OR ab_prognose_status NOT IN ({STATUS_LIST}))",
     lambda n: n == 0),
    ("flags only hold true or false",
     f"SELECT COUNT(*) FROM {EVENTS} WHERE operating_day = @day AND ("
     + " OR ".join(f"{flag} NOT IN ('true', 'false')" for flag in FLAGS) + ")",
     lambda n: n == 0),
    ("every row has a scheduled arrival or departure",
     f"SELECT COUNT(*) FROM {EVENTS} WHERE operating_day = @day AND ankunftszeit IS NULL AND abfahrtszeit IS NULL",
     lambda n: n == 0),
    ("every time text matches its format (otherwise the staging view would silently give NULL)",
     f"SELECT COUNT(*) FROM {EVENTS} WHERE operating_day = @day AND ("
     + " OR ".join(f"({c} IS NOT NULL AND SAFE.PARSE_DATETIME('{f}', {c}) IS NULL)" for c, f in TIME_FORMATS) + ")",
     lambda n: n == 0),

    # --- weather ---
    ("every weather station of our stops has all hours of the day",
     f"SELECT COUNT(*) FROM (SELECT DISTINCT weather_station FROM {STOPS}) AS s "
     f"LEFT JOIN (SELECT station, COUNT(*) AS hours FROM {WEATHER} WHERE operating_day = @day GROUP BY station) AS w "
     f"ON w.station = s.weather_station WHERE COALESCE(w.hours, 0) <> {HOURS_IN_DAY}",
     lambda n: n == 0),
    ("one row per station and hour (BigQuery has no primary key)",
     f"SELECT COUNT(*) FROM (SELECT 1 FROM {WEATHER} WHERE operating_day = @day "
     "GROUP BY station, observed_at HAVING COUNT(*) > 1)",
     lambda n: n == 0),
    ("every weather row belongs to a station of our stops",
     f"SELECT COUNT(*) FROM {WEATHER} AS w WHERE w.operating_day = @day "
     f"AND NOT EXISTS (SELECT 1 FROM {STOPS} AS s WHERE s.weather_station = w.station)",
     lambda n: n == 0),
    ("every station has a value for each core parameter on the day",
     f"SELECT COUNT(*) FROM (SELECT station FROM {WEATHER} WHERE operating_day = @day "
     "GROUP BY station HAVING " + " OR ".join(f"COUNT({name}) = 0" for name in CORE_WEATHER) + ")",
     lambda n: n == 0),
    ("weather values are in a plausible range",
     f"SELECT COUNT(*) FROM {WEATHER} WHERE operating_day = @day AND ("
     "rre150h0 NOT BETWEEN 0 AND 200 OR fu3010h1 NOT BETWEEN 0 AND 300 "
     "OR tre200h0 NOT BETWEEN -45 AND 45 OR tre200hn NOT BETWEEN -45 AND 45 "
     "OR tre200hx NOT BETWEEN -45 AND 45 OR tre005hn NOT BETWEEN -50 AND 50)",
     lambda n: n == 0),
    ("hourly minimum temperature is not above the maximum",
     f"SELECT COUNT(*) FROM {WEATHER} WHERE operating_day = @day AND tre200hn > tre200hx",
     lambda n: n == 0),
]


def lake_checks(day: date) -> list[tuple[str, int, int | None]]:
    """BigQuery must hold exactly the rows of the lake files (description, rows in BigQuery, rows in the lake).
    A missing lake file is reported as None, which fails the check."""
    results = []
    for table, name in (("stop_events", EVENTS), ("weather_hourly", WEATHER)):
        path = lake.day_path(table, day)
        in_lake = lake.row_count(path) if lake.exists(path) else None
        in_bigquery = warehouse.scalar(f"SELECT COUNT(*) FROM {name} WHERE operating_day = @day", day)
        results.append((f"raw.{table} has the rows of the lake file", in_bigquery, in_lake))
    return results


def main() -> None:
    day = operating_day_argument(__doc__)
    total, failed = len(CHECKS), 0
    for description, query, passes in CHECKS:
        value = warehouse.scalar(query, day)
        ok = passes(value)
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {description}  (value: {value})")
    for description, in_bigquery, in_lake in lake_checks(day):
        total += 1
        ok = in_bigquery == in_lake
        failed += not ok
        lake_rows = "file missing" if in_lake is None else f"{in_lake:,}"
        print(f"{'PASS' if ok else 'FAIL'}  {description}  (BigQuery {in_bigquery:,}, lake {lake_rows})")

    if failed:
        print(f"{day}: {failed} of {total} checks failed", file=sys.stderr)
        sys.exit(1)
    print(f"{day}: all {total} checks passed")


if __name__ == "__main__":
    main()
