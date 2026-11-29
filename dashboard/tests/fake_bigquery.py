"""A stand-in for BigQuery in the app tests: synthetic curated tables, and answers to the dashboard's queries.

Not a SQL engine: it recognises each query of queries.py by its text and computes the same result with
pandas. The numbers are random; the tests only check that every view runs and shows its parts.
"""
import itertools

import numpy as np
import pandas as pd

STOPS = pd.DataFrame({
    "stop_number": ["8505000", "8502204", "8505004", "8502006", "8502271"],
    "stop_name": ["Luzern", "Emmenbrücke", "Rotkreuz", "Sursee", "Escholzmatt"],
    "weather_station": ["LUZ", "LUZ", "CHZ", "EGO", "SPF"],
    "station_distance_km": [1.2, 3.4, 5.0, 2.2, 6.1],
    "station_height_diff_m": [15.0, -20.0, 40.0, 30.0, -110.0],
})
TYPES = ["rain", "snow", "wind", "heat", "frost", "thunderstorm", "icy"]
LINES = ["S1", "S9", "RE7", "IR26"]
DAY_TYPES = ["weekday", "weekend"]
BANDS = ["early_morning", "morning_peak", "midday", "evening_peak", "evening", "night"]
COUNTS = ["stop_events", "cancelled", "departures_measured", "departures_late", "arrivals_measured", "arrivals_late"]


def _aggregate(seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for t, stop, line, day, band in itertools.product(TYPES + ["calm"], STOPS["stop_number"], LINES, DAY_TYPES, BANDS):
        for level in ([0] if t == "calm" else [0, 1, 2, 3]):
            base = {0: 120, 1: 30, 2: 8, 3: 2}[level] if t != "calm" else 80
            events = int(rng.poisson(base))
            if events == 0:
                continue
            measured = int(events * 0.9)
            late_rate = 0.08 + 0.04 * level + (0.03 if day == "weekday" else 0)
            rows.append({
                "weather_type": t, "severity_level": level, "stop_number": stop,
                "stop_name": STOPS.set_index("stop_number").loc[stop, "stop_name"], "line": line,
                "day_type": day, "time_band": band, "stop_events": events,
                "cancelled": int(rng.binomial(events, 0.01 + 0.005 * level)),
                "departures_measured": measured, "departures_late": int(rng.binomial(measured, late_rate)),
                "arrivals_measured": measured, "arrivals_late": int(rng.binomial(measured, late_rate * 0.7)),
            })
    return pd.DataFrame(rows)


AGG = _aggregate()


def _filtered(params: dict) -> pd.DataFrame:
    frame = AGG
    for name in ("day_type", "time_band", "stop_number", "line"):
        if params.get(name) is not None:
            frame = frame[frame[name] == params[name]]
    return frame


def run(sql: str, params: tuple = ()) -> pd.DataFrame:
    p = dict(params)
    if "MIN(operating_day)" in sql:
        return pd.DataFrame({"first_day": [pd.Timestamp("2026-10-10")], "last_day": [pd.Timestamp("2026-11-28")],
                             "days": [50], "stop_events": [275_000],
                             "built_at": [pd.Timestamp("2026-11-29 08:30", tz="UTC")]})
    if "dim_weather_severity" in sql:
        rows = [(t, lvl, ["none", "light", "moderate", "severe"][lvl], f"rule for {t} {lvl}")
                for t in TYPES for lvl in range(4)] + [("calm", 0, "calm", "all seven at 0")]
        return pd.DataFrame(rows, columns=["weather_type", "severity_level", "severity_label", "rule"])
    if "dim_station" in sql:
        return STOPS.copy()
    if "DISTINCT line" in sql:
        return pd.DataFrame({"line": LINES})
    if "COUNTIF(is_late_departure)" in sql:
        days = pd.date_range("2026-10-10", "2026-11-28", freq="D")
        rng = np.random.default_rng(3)
        measured = rng.integers(4500, 5200, len(days))
        return pd.DataFrame({"operating_day": days, "departures_measured": measured,
                             "departures_late": (measured * rng.uniform(0.07, 0.16, len(days))).astype(int),
                             "arrivals_measured": measured,
                             "arrivals_late": (measured * rng.uniform(0.05, 0.12, len(days))).astype(int)})
    if "UNNEST(@weather_types)" in sql:
        return AGG[AGG["weather_type"].isin(p["weather_types"])].drop(columns=["stop_name", "line"]).copy()
    if "APPROX_QUANTILES" in sql:
        frame = _filtered(p)
        frame = frame[frame["weather_type"].isin([p["weather_type"], "calm"])]
        out = frame.groupby(["weather_type", "severity_level"], as_index=False)[
            ["departures_measured", "arrivals_measured"]].sum()
        out["departure_median_min"] = 0.5 + 0.3 * out["severity_level"]
        out["departure_p90_min"] = 3.0 + 1.5 * out["severity_level"]
        out["arrival_median_min"] = 0.8 + 0.3 * out["severity_level"]
        out["arrival_p90_min"] = 3.5 + 1.5 * out["severity_level"]
        return out
    if "AS grp" in sql:
        column = next(c for c in ("stop_number", "line", "time_band") if f"SELECT {c} AS grp" in sql)
        frame = _filtered(p)
        weather = frame[(frame["weather_type"] == p["weather_type"]) & (frame["severity_level"] >= p["min_level"])]
        calm = frame[frame["weather_type"] == "calm"]
        w = weather.groupby(column)[COUNTS].sum().add_prefix("weather_")
        c = calm.groupby(column)[COUNTS].sum().add_prefix("calm_")
        out = w.join(c, how="outer").fillna(0).reset_index().rename(columns={column: "grp"})
        out["stop_name"] = out["grp"].map(dict(zip(STOPS["stop_number"], STOPS["stop_name"])))
        return out
    if "SUM(stop_events)" in sql:
        frame = _filtered(p)
        frame = frame[frame["weather_type"].isin([p["weather_type"], "calm"])]
        return frame.groupby(["weather_type", "severity_level"], as_index=False)[COUNTS].sum()
    raise AssertionError(f"query not known to the fake: {sql[:200]}")


def weather_hours(station: str, rain_mm: float = 5.0, gust: float = 45.0, until=None) -> pd.DataFrame:
    """36 hourly rows ending now (or at `until`); the last hour has rain and wind."""
    end = (until if until is not None else pd.Timestamp.now(tz="UTC")).floor("h")
    times = pd.date_range(end=end, periods=36, freq="h")
    frame = pd.DataFrame({"station": station, "observed_at": times, "rre150h0": 0.0, "tre200h0": 6.0,
                          "tre200hn": 5.0, "tre200hx": 7.0, "tre005hn": np.nan, "fu3010h1": 15.0})
    frame.loc[frame.index[-1], ["rre150h0", "fu3010h1"]] = [rain_mm, gust]
    return frame
