"""Every query the dashboard sends to BigQuery, and the arithmetic on their results.

Which table answers what (grains in docs/decisions.md, D18):
- rates (late, cancelled) come from agg_weather_punctuality: it stores COUNTS, so they can be added up over
  any selection (all lines of a stop, all time bands ...) and divided afterwards;
- typical delays (median, 90th percentile) come from fact_stop_event: a median of the aggregate's medians
  is not a median, so quantiles over a selection must be computed from the single stop events;
- a stop event appears once per weather type in the aggregate (and once more under 'calm'), so a query
  always selects ONE weather type and never adds up across types.
All values the user chooses are passed as query parameters, never pasted into the SQL.
Results are cached for an hour: the curated tables change once a day.
"""
import math
from dataclasses import astuple, dataclass

import pandas as pd
import streamlit as st
from google.cloud import bigquery

from settings import get_client, get_settings

COUNTS = ["stop_events", "cancelled", "departures_measured", "departures_late", "arrivals_measured", "arrivals_late"]
# Direction -> (measured column, late column, delay column). Fixed names, safe to put into SQL.
DIRECTIONS = {
    "departures": ("departures_measured", "departures_late", "departure_delay_min"),
    "arrivals": ("arrivals_measured", "arrivals_late", "arrival_delay_min"),
}
GROUPS = {"stop": "stop_number", "line": "line", "time_band": "time_band"}
TIME_BANDS = ["early_morning", "morning_peak", "midday", "evening_peak", "evening", "night"]
TIME_BAND_LABELS = {
    "early_morning": "early morning (5-6)", "morning_peak": "morning peak (6-9)", "midday": "midday (9-16)",
    "evening_peak": "evening peak (16-19)", "evening": "evening (19-22)", "night": "night (22-5)",
}
MAX_BYTES_BILLED = 1_000_000_000  # cost guard: a dashboard query that would read more than 1 GB fails


@dataclass(frozen=True)
class Filters:
    """The selection in the sidebar. None = all."""
    day_type: str | None = None
    time_band: str | None = None
    stop_number: str | None = None
    line: str | None = None

    def params(self) -> tuple:
        return tuple(zip(("day_type", "time_band", "stop_number", "line"), astuple(self)))


FILTER_SQL = """(@day_type IS NULL OR day_type = @day_type)
      AND (@time_band IS NULL OR time_band = @time_band)
      AND (@stop_number IS NULL OR stop_number = @stop_number)
      AND (@line IS NULL OR line = @line)"""


# --- running queries -----------------------------------------------------------------------------------

@st.cache_resource(show_spinner=False)
def _connection():
    settings = get_settings()
    return settings, get_client(settings)


def table(name: str) -> str:
    return _connection()[0].table(name)


def _parameter(name: str, value):
    if isinstance(value, (list, tuple)):
        return bigquery.ArrayQueryParameter(name, "STRING", list(value))
    if isinstance(value, bool):
        return bigquery.ScalarQueryParameter(name, "BOOL", value)
    if isinstance(value, int):
        return bigquery.ScalarQueryParameter(name, "INT64", value)
    return bigquery.ScalarQueryParameter(name, "STRING", value)  # None becomes a typed NULL


@st.cache_data(ttl=3600, show_spinner="Reading BigQuery ...")
def run(sql: str, params: tuple = ()) -> pd.DataFrame:
    client = _connection()[1]
    config = bigquery.QueryJobConfig(query_parameters=[_parameter(n, v) for n, v in params],
                                     maximum_bytes_billed=MAX_BYTES_BILLED)
    return client.query(sql, job_config=config).to_dataframe(create_bqstorage_client=False)


# --- reference data --------------------------------------------------------------------------------------

def coverage() -> pd.Series:
    sql = f"""
    SELECT MIN(operating_day) AS first_day, MAX(operating_day) AS last_day,
           COUNT(DISTINCT operating_day) AS days, COUNT(*) AS stop_events, MAX(built_at) AS built_at
    FROM {table('fact_stop_event')}"""
    return run(sql).iloc[0]


def legend() -> pd.DataFrame:
    return run(f"SELECT weather_type, severity_level, severity_label, rule FROM {table('dim_weather_severity')} "
               "ORDER BY weather_type, severity_level")


def stations() -> pd.DataFrame:
    return run(f"""
    SELECT stop_number, stop_name, weather_station, station_distance_km, station_height_diff_m
    FROM {table('dim_station')} ORDER BY stop_name""")


def lines() -> list[str]:
    frame = run(f"SELECT DISTINCT line FROM {table('agg_weather_punctuality')} WHERE line IS NOT NULL ORDER BY line")
    return frame["line"].tolist()


# --- findings --------------------------------------------------------------------------------------------

def by_level(weather_type: str, filters: Filters) -> pd.DataFrame:
    """Counts per severity level of one weather type, plus the calm baseline (level 0 of 'calm')."""
    sums = ",\n           ".join(f"SUM({c}) AS {c}" for c in COUNTS)
    sql = f"""
    SELECT weather_type, severity_level,
           {sums}
    FROM {table('agg_weather_punctuality')}
    WHERE weather_type IN (@weather_type, 'calm')
      AND {FILTER_SQL}
    GROUP BY weather_type, severity_level
    ORDER BY weather_type, severity_level"""
    return run(sql, (("weather_type", weather_type), *filters.params()))


def delay_by_level(weather_type: str, filters: Filters) -> pd.DataFrame:
    """Median and 90th percentile of the delay per severity level, from the single stop events.

    Same rows as the aggregate: closures and events without a weather classification are left out.
    """
    severity = "CASE @weather_type " + " ".join(
        f"WHEN '{name}' THEN f.{name}_severity" for name in
        ("rain", "snow", "wind", "heat", "frost", "thunderstorm", "icy")) + " END"
    sql = f"""
    WITH conditions AS (
        SELECT f.departure_delay_min, f.arrival_delay_min, f.day_type, f.time_band, f.stop_number, f.line,
               c.weather_type, c.severity_level
        FROM {table('fact_stop_event')} AS f
        CROSS JOIN UNNEST([
            STRUCT(@weather_type AS weather_type, {severity} AS severity_level),
            STRUCT('calm', IF(f.is_calm, 0, NULL))
        ]) AS c
        WHERE NOT f.is_line_closure AND c.severity_level IS NOT NULL
    )
    SELECT weather_type, severity_level,
           COUNT(departure_delay_min) AS departures_measured,
           APPROX_QUANTILES(departure_delay_min, 100)[SAFE_OFFSET(50)] AS departure_median_min,
           APPROX_QUANTILES(departure_delay_min, 100)[SAFE_OFFSET(90)] AS departure_p90_min,
           COUNT(arrival_delay_min) AS arrivals_measured,
           APPROX_QUANTILES(arrival_delay_min, 100)[SAFE_OFFSET(50)] AS arrival_median_min,
           APPROX_QUANTILES(arrival_delay_min, 100)[SAFE_OFFSET(90)] AS arrival_p90_min
    FROM conditions
    WHERE {FILTER_SQL}
    GROUP BY weather_type, severity_level
    ORDER BY weather_type, severity_level"""
    return run(sql, (("weather_type", weather_type), *filters.params()))


def weather_vs_calm(weather_type: str, min_level: int, group: str, filters: Filters) -> pd.DataFrame:
    """Per stop, line or time band: counts at level >= min_level of one type, and counts in calm weather.

    Both sides use the same filters, so a stop is compared with itself (same lines, same times).
    """
    column = GROUPS[group]
    sums = ",\n           ".join(
        [f"SUM(IF(weather_type = @weather_type AND severity_level >= @min_level, {c}, 0)) AS weather_{c}" for c in COUNTS]
        + [f"SUM(IF(weather_type = 'calm', {c}, 0)) AS calm_{c}" for c in COUNTS])
    sql = f"""
    SELECT {column} AS grp, ANY_VALUE(stop_name) AS stop_name,
           {sums}
    FROM {table('agg_weather_punctuality')}
    WHERE weather_type IN (@weather_type, 'calm')
      AND {FILTER_SQL}
    GROUP BY grp"""
    return run(sql, (("weather_type", weather_type), ("min_level", min_level), *filters.params()))


def daily(filters: Filters) -> pd.DataFrame:
    """Late and measured departures/arrivals per operating day, for the trend in the KPI tiles.

    All weather together (no weather type), closures left out like in the aggregate.
    """
    sql = f"""
    SELECT operating_day,
           COUNTIF(departure_delay_min IS NOT NULL) AS departures_measured,
           COUNTIF(is_late_departure) AS departures_late,
           COUNTIF(arrival_delay_min IS NOT NULL) AS arrivals_measured,
           COUNTIF(is_late_arrival) AS arrivals_late
    FROM {table('fact_stop_event')}
    WHERE NOT is_line_closure
      AND {FILTER_SQL}
    GROUP BY operating_day
    ORDER BY operating_day"""
    return run(sql, filters.params())


# --- live view -------------------------------------------------------------------------------------------

def aggregate_rows(weather_types: list[str]) -> pd.DataFrame:
    """The aggregate rows of some weather types (and calm), for the lookup with fallbacks in pandas."""
    sql = f"""
    SELECT weather_type, severity_level, stop_number, day_type, time_band, {", ".join(COUNTS)}
    FROM {table('agg_weather_punctuality')}
    WHERE weather_type IN UNNEST(@weather_types)"""
    return run(sql, (("weather_types", tuple(sorted(set(weather_types) | {"calm"}))),))


# --- arithmetic ------------------------------------------------------------------------------------------

def share(part: float, whole: float) -> float:
    return float("nan") if not whole else 100.0 * part / whole


def wilson(part: float, whole: float, z: float = 1.96) -> tuple[float, float]:
    """95 % interval of a share in percent (Wilson score). Wide when the number of events is small."""
    if not whole:
        return float("nan"), float("nan")
    p = part / whole
    centre = (p + z * z / (2 * whole)) / (1 + z * z / whole)
    margin = z * math.sqrt(p * (1 - p) / whole + z * z / (4 * whole * whole)) / (1 + z * z / whole)
    return 100.0 * max(0.0, centre - margin), 100.0 * min(1.0, centre + margin)


def add_rates(frame: pd.DataFrame, direction: str, prefix: str = "") -> pd.DataFrame:
    """Late share, its interval and the cancelled share for the chosen direction (columns with a prefix)."""
    measured, late, _ = DIRECTIONS[direction]
    m, l = frame[prefix + measured].astype(float), frame[prefix + late].astype(float)
    frame[prefix + "n"] = m
    frame[prefix + "late_pct"] = [share(a, b) for a, b in zip(l, m)]
    bounds = [wilson(a, b) for a, b in zip(l, m)]
    frame[prefix + "late_low"] = [b[0] for b in bounds]
    frame[prefix + "late_high"] = [b[1] for b in bounds]
    frame[prefix + "cancelled_pct"] = [share(a, b) for a, b in
                                       zip(frame[prefix + "cancelled"].astype(float),
                                           frame[prefix + "stop_events"].astype(float))]
    return frame
