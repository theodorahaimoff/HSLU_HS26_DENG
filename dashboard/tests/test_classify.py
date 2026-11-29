"""Tests of dashboard/classify.py (run from the repository folder: pytest dashboard/tests).

1. Hand-made hours at the thresholds of 11_dim_weather_hour.sql.
2. Random hours with gaps and missing values, compared with a row-by-row reference written like the SQL
   (one CASE after the other), so a mistake in the vectorised version shows up.
The comparison with the real pipeline output is dashboard/check_classification.py (needs BigQuery).
"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from classify import PARAMETERS, SEVERITY_COLUMNS, active_conditions, classify  # noqa: E402


def hours(values: list[dict], station: str = "LUZ", start: str = "2026-11-25 00:00") -> pd.DataFrame:
    """One row per hour; missing parameters are NaN."""
    rows = []
    for i, v in enumerate(values):
        row = {"station": station, "observed_at": pd.Timestamp(start, tz="UTC") + pd.Timedelta(hours=i)}
        row.update({name: v.get(name, np.nan) for name in PARAMETERS})
        rows.append(row)
    return pd.DataFrame(rows)


DRY = {"rre150h0": 0.0, "tre200h0": 8.0, "tre200hn": 7.0, "tre200hx": 9.0, "fu3010h1": 10.0}


def last(frame: pd.DataFrame) -> pd.Series:
    return classify(frame).iloc[-1]


def test_dry_mild_hour_is_calm():
    row = last(hours([DRY]))
    assert all(row[c] == 0 for c in SEVERITY_COLUMNS)
    assert bool(row["is_calm"])
    assert active_conditions(row) == [("calm", 0)]


@pytest.mark.parametrize("mm, level", [(0.0, 0), (0.1, 1), (3.9, 1), (4.0, 2), (9.9, 2), (10.0, 3)])
def test_rain_levels_per_hour(mm, level):
    assert last(hours([{**DRY, "rre150h0": mm}]))["rain_severity"] == level


def test_rain_12h_total_counts_the_hour_and_eleven_before():
    # 12 hours of 1.7 mm = 20.4 mm in 12 h -> level 3; the 13th hour back is outside the window.
    frame = hours([{**DRY, "rre150h0": 50.0}] + [{**DRY, "rre150h0": 1.7}] * 12)
    row = last(frame)
    assert row["window_hours_12h"] == 12
    assert row["rain_12h_mm"] == pytest.approx(20.4)
    assert row["rain_severity"] == 3


def test_missing_hour_does_not_stretch_the_window():
    frame = hours([{**DRY, "rre150h0": 30.0}] + [DRY] * 12)
    frame = frame.drop(index=5)  # a gap: still only the last 12 clock hours count
    row = last(frame)
    assert row["window_hours_12h"] == 11
    assert row["rain_12h_mm"] == 0


def test_snow_at_one_degree_or_colder_is_not_rain():
    row = last(hours([{**DRY, "rre150h0": 2.0, "tre200h0": 1.0, "tre200hn": 0.5}]))
    assert bool(row["is_snowing"])
    assert row["rain_severity"] == 0 and row["snow_severity"] == 3
    assert row["icy_severity"] == 0  # snowing now: not icy rain


def test_wind_heat_frost_thresholds():
    row = last(hours([{**DRY, "fu3010h1": 60.0, "tre200hx": 30.0, "tre200hn": -5.0}]))
    assert (row["wind_severity"], row["heat_severity"], row["frost_severity"]) == (2, 2, 2)


def test_frost_prefers_grass_temperature():
    row = last(hours([{**DRY, "tre200hn": 2.0, "tre005hn": -1.0}]))
    assert row["frost_temperature_c"] == -1.0 and row["frost_severity"] == 1


def test_icy_needs_rain_in_three_hours_and_frost():
    frame = hours([{**DRY, "rre150h0": 1.0, "tre200h0": 2.0, "tre200hn": -0.5}, {**DRY, "tre200hn": -0.5},
                   {**DRY, "tre200hn": -0.5}])
    assert last(frame)["icy_severity"] == 2  # 1 mm within [t-2h, t]
    frame = pd.concat([frame, hours([{**DRY, "tre200hn": -0.5}], start="2026-11-25 03:00")])
    assert last(frame)["icy_severity"] == 0  # the rain is now 3 hours back: outside


def test_missing_measurement_is_unknown_never_calm():
    row = last(hours([{**DRY, "fu3010h1": np.nan}]))
    assert pd.isna(row["wind_severity"]) and pd.isna(row["thunderstorm_severity"])
    assert pd.isna(row["is_calm"])
    assert row["rain_severity"] == 0  # the other types are still classified
    assert active_conditions(row) == []


def test_active_conditions_lists_every_type_above_zero():
    row = last(hours([{**DRY, "rre150h0": 5.0, "fu3010h1": 45.0}]))
    assert active_conditions(row) == [("rain", 2), ("wind", 1), ("thunderstorm", 1)]


# --- reference implementation, written like the SQL, row by row -------------------------------------------

def _n(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x


def _ge(x, v):
    return x is not None and x >= v


def reference(frame: pd.DataFrame) -> pd.DataFrame:
    out = []
    for station, g in frame.sort_values(["station", "observed_at"]).groupby("station"):
        g = g.to_dict("records")
        for i, r in enumerate(g):
            p, t, gust, tmax = _n(r["rre150h0"]), _n(r["tre200h0"]), _n(r["fu3010h1"]), _n(r["tre200hx"])
            ft = _n(r["tre005hn"]) if _n(r["tre005hn"]) is not None else _n(r["tre200hn"])
            snowing = lambda row: (_n(row["rre150h0"]) is not None and _n(row["tre200h0"]) is not None
                                   and row["rre150h0"] > 0 and row["tre200h0"] <= 1.0)
            window = [w for w in g[:i + 1] if w["observed_at"] >= r["observed_at"] - pd.Timedelta(hours=11)]
            window3 = [w for w in g[:i + 1] if w["observed_at"] >= r["observed_at"] - pd.Timedelta(hours=2)]

            def total(rows, kind):
                vals = []
                for w in rows:
                    wp = _n(w["rre150h0"])
                    if kind == "rain":
                        vals.append(0.0 if snowing(w) else wp)
                    elif kind == "snow":
                        vals.append(wp if snowing(w) else 0.0)
                    else:
                        vals.append(wp)
                vals = [v for v in vals if v is not None]
                return sum(vals) if vals else None

            s = snowing(r)
            rain = None if p is None else (0.0 if s else p)
            snow = p if s else 0.0
            r12, s12, p3 = total(window, "rain"), total(window, "snow"), total(window3, "all")
            res = {"station": station, "observed_at": r["observed_at"]}
            res["rain_severity"] = None if p is None else (
                3 if _ge(rain, 10) or _ge(r12, 20) else 2 if _ge(rain, 4) or _ge(r12, 10)
                else 1 if _ge(rain, 0.1) or _ge(r12, 1) else 0)
            res["snow_severity"] = None if p is None or t is None else (
                3 if _ge(snow, 2) or _ge(s12, 10) else 2 if _ge(snow, 0.5) or _ge(s12, 3) else 1 if _ge(snow, 0.1) else 0)
            res["wind_severity"] = None if gust is None else (3 if gust >= 80 else 2 if gust >= 60 else 1 if gust >= 40 else 0)
            res["heat_severity"] = None if tmax is None else (3 if tmax >= 33 else 2 if tmax >= 30 else 1 if tmax >= 25 else 0)
            res["frost_severity"] = None if ft is None else (3 if ft <= -10 else 2 if ft <= -5 else 1 if ft < 0 else 0)
            res["thunderstorm_severity"] = None if p is None or gust is None else (
                3 if rain >= 30 or (rain >= 10 and gust >= 80) else 2 if rain >= 10 and gust >= 50
                else 1 if rain >= 5 and gust >= 40 else 0)
            res["icy_severity"] = None if p is None or ft is None else (
                0 if s or ft > 0 else 3 if _ge(p3, 3) else 2 if _ge(p3, 1) else 1 if _ge(p3, 0.1) else 0)
            levels = [res[c] for c in SEVERITY_COLUMNS]
            res["is_calm"] = None if any(v is None for v in levels) else sum(levels) == 0
            out.append(res)
    return pd.DataFrame(out)


def test_matches_row_by_row_reference_on_random_hours():
    rng = np.random.default_rng(7)
    frames = []
    for station in ("LUZ", "EGO"):
        n = 200
        data = {
            "rre150h0": rng.choice([0, 0, 0, 0.1, 0.5, 1, 2, 4, 6, 10, 12, 31], n).astype(float),
            "tre200h0": rng.uniform(-12, 34, n), "tre200hn": rng.uniform(-14, 32, n),
            "tre200hx": rng.uniform(-10, 36, n), "tre005hn": rng.uniform(-16, 30, n),
            "fu3010h1": rng.choice([5, 39.9, 40, 50, 60, 80, 95], n).astype(float),
        }
        frame = pd.DataFrame(data)
        frame = frame.mask(rng.random(frame.shape) < 0.05)  # 5 % missing values
        if station == "EGO":
            frame["tre005hn"] = np.nan  # measured at LUZ only
        frame.insert(0, "station", station)
        frame.insert(1, "observed_at", pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC"))
        frames.append(frame.drop(index=rng.choice(n, 10, replace=False)))  # missing hours
    raw = pd.concat(frames, ignore_index=True)

    ours = classify(raw).set_index(["station", "observed_at"])
    ref = reference(raw).set_index(["station", "observed_at"]).loc[ours.index]
    for column in SEVERITY_COLUMNS + ["is_calm"]:
        a = ours[column].astype("Float64").fillna(-1).to_numpy(dtype=float)
        b = pd.to_numeric(ref[column].astype("object").where(ref[column].notna(), -1)).astype(float).to_numpy()
        assert (a == b).all(), f"{column} differs in {int((a != b).sum())} hours"
