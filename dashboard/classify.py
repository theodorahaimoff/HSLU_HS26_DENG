"""The weather classification of the pipeline, in Python, for the live view.

The pipeline classifies every station hour in SQL (transformations/bigquery/11_dim_weather_hour.sql).
The dashboard has to classify the LATEST measurement the same way before it can look up the historical
rates for those conditions, so the rules exist twice. KEEP IN SYNC with 11_dim_weather_hour.sql
(and the wording in 10_dim_weather_severity.sql). dashboard/check_classification.py compares this file
with the curated table dim_weather_hour for a loaded day and fails on any difference.

Same semantics as the SQL:
- 0 none, 1 light, 2 moderate, 3 severe; missing (<NA>) when a measurement is missing, never calm.
- A comparison with a missing value is "not true" (like a NULL condition in a SQL CASE).
- Rolling totals: the hour itself plus the 11 (or 2) hours before it, by time, not by row count, so a
  missing hour does not stretch the window. A window of only missing values is missing.
"""
import numpy as np
import pandas as pd

WEATHER_TYPES = ["rain", "snow", "wind", "heat", "frost", "thunderstorm", "icy"]
SEVERITY_COLUMNS = [f"{name}_severity" for name in WEATHER_TYPES]
LEVEL_LABELS = {0: "none", 1: "light", 2: "moderate", 3: "severe"}

# The MeteoSwiss parameter names, as in the source files and raw.weather_hourly.
PARAMETERS = ["rre150h0", "tre200h0", "tre200hn", "tre200hx", "tre005hn", "fu3010h1"]


def _levels(missing: pd.Series, rules: list[tuple[pd.Series, int]]) -> pd.Series:
    """First rule that is true gives the level, else 0; missing where `missing` is true."""
    conditions = [missing.to_numpy()] + [condition.fillna(False).to_numpy(dtype=bool) for condition, _ in rules]
    choices = [-1] + [level for _, level in rules]
    values = np.select(conditions, choices, default=0)
    return pd.Series(values, index=missing.index).replace(-1, pd.NA).astype("Int64")


def _rolling_sum(frame: pd.DataFrame, column: str, hours_before: int) -> pd.Series:
    """Sum over [t - hours_before, t] per station, like RANGE BETWEEN n PRECEDING AND CURRENT ROW."""
    parts = [group.rolling(f"{hours_before}h", on="observed_at", closed="both", min_periods=1)[column].sum()
             for _, group in frame.groupby("station", sort=False)]
    return pd.concat(parts).reindex(frame.index)


def classify(hours: pd.DataFrame) -> pd.DataFrame:
    """Add the derived values and a severity level per weather type to hourly station rows.

    Needs the columns station, observed_at (UTC, end of the hour) and the PARAMETERS. For correct rolling
    totals the 11 hours before the first hour you care about must be included.
    """
    h = hours.sort_values(["station", "observed_at"]).reset_index(drop=True).copy()
    for name in PARAMETERS:
        h[name] = pd.to_numeric(h[name], errors="coerce").astype("float64")

    precipitation, temperature = h["rre150h0"], h["tre200h0"]
    gust, temperature_max = h["fu3010h1"], h["tre200hx"]
    # Ground temperature 5 cm above grass where measured (LUZ only), else the air minimum.
    h["frost_temperature_c"] = h["tre005hn"].fillna(h["tre200hn"])
    frost = h["frost_temperature_c"]
    # COALESCE(precipitation > 0 AND temperature <= 1, FALSE): a comparison with NaN is False here too.
    h["is_snowing"] = (precipitation > 0) & (temperature <= 1.0)
    h["rain_mm"] = precipitation.where(~h["is_snowing"], 0.0)
    h["snow_mm"] = precipitation.where(h["is_snowing"], 0.0)

    h["rain_12h_mm"] = _rolling_sum(h, "rain_mm", 11).to_numpy()
    h["snow_12h_mm"] = _rolling_sum(h, "snow_mm", 11).to_numpy()
    h["precipitation_3h_mm"] = _rolling_sum(h, "rre150h0", 2).to_numpy()
    h["_one"] = 1
    h["window_hours_12h"] = _rolling_sum(h, "_one", 11).to_numpy().astype(int)
    h = h.drop(columns="_one")

    rain, snow = h["rain_mm"], h["snow_mm"]
    rain_12h, snow_12h, precipitation_3h = h["rain_12h_mm"], h["snow_12h_mm"], h["precipitation_3h_mm"]

    h["rain_severity"] = _levels(precipitation.isna(), [
        ((rain >= 10) | (rain_12h >= 20), 3),
        ((rain >= 4) | (rain_12h >= 10), 2),
        ((rain >= 0.1) | (rain_12h >= 1), 1),
    ])
    h["snow_severity"] = _levels(precipitation.isna() | temperature.isna(), [
        ((snow >= 2) | (snow_12h >= 10), 3),
        ((snow >= 0.5) | (snow_12h >= 3), 2),
        (snow >= 0.1, 1),
    ])
    h["wind_severity"] = _levels(gust.isna(), [(gust >= 80, 3), (gust >= 60, 2), (gust >= 40, 1)])
    h["heat_severity"] = _levels(temperature_max.isna(), [
        (temperature_max >= 33, 3), (temperature_max >= 30, 2), (temperature_max >= 25, 1)])
    h["frost_severity"] = _levels(frost.isna(), [(frost <= -10, 3), (frost <= -5, 2), (frost < 0, 1)])
    h["thunderstorm_severity"] = _levels(precipitation.isna() | gust.isna(), [
        ((rain >= 30) | ((rain >= 10) & (gust >= 80)), 3),
        ((rain >= 10) & (gust >= 50), 2),
        ((rain >= 5) & (gust >= 40), 1),
    ])
    h["icy_severity"] = _levels(precipitation.isna() | frost.isna(), [
        (h["is_snowing"] | (frost > 0), 0),
        (precipitation_3h >= 3, 3),
        (precipitation_3h >= 1, 2),
        (precipitation_3h >= 0.1, 1),
    ])

    # calm = all seven at level 0; missing if any type is missing (the SQL sum is NULL then).
    severities = h[SEVERITY_COLUMNS]
    h["is_calm"] = (severities.sum(axis=1, skipna=False) == 0).astype("boolean")
    h.loc[severities.isna().any(axis=1), "is_calm"] = pd.NA
    return h


def active_conditions(row: pd.Series) -> list[tuple[str, int]]:
    """(weather type, level) for every type above level 0 in one classified hour; [('calm', 0)] if calm."""
    if not pd.isna(row["is_calm"]) and bool(row["is_calm"]):
        return [("calm", 0)]
    return [(name, int(row[f"{name}_severity"])) for name in WEATHER_TYPES
            if not pd.isna(row[f"{name}_severity"]) and int(row[f"{name}_severity"]) > 0]
