"""Tests of meteo.latest_hours: which file is read and which hours come back (downloads faked)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import meteo  # noqa: E402

TODAY = pd.Timestamp("2026-11-29 00:00", tz="UTC")


def rows(start, periods, source):
    frame = pd.DataFrame({"station": "SPF", "observed_at": pd.date_range(start, periods=periods, freq="h", tz="UTC")})
    for name in meteo.PARAMETERS:
        frame[name] = 0.0
    frame["source_file"] = source
    return frame


@pytest.fixture
def files(monkeypatch):
    read = []
    now_file = rows(TODAY + pd.Timedelta(hours=1), 17, "now")       # today 01:00-17:00 UTC
    recent_file = rows("2026-01-01 01:00", 333 * 24, "recent")       # 1 January to the end of yesterday

    def fake(station, marker):
        read.append(marker)
        return now_file.copy() if marker == "_h_now" else recent_file.copy()
    monkeypatch.setattr(meteo, "_read_file", fake)
    return read


def test_latest_hours_uses_the_now_file_when_it_has_12_hours(files):
    hours = meteo.latest_hours("SPF")
    assert files == ["_h_now"]
    assert hours["observed_at"].max() == TODAY + pd.Timedelta(hours=17)


def test_test_hour_today_ends_at_that_hour(files):
    until = TODAY + pd.Timedelta(hours=5)
    hours = meteo.latest_hours("SPF", until=until)
    assert hours["observed_at"].max() == until
    assert len(hours) == 36  # the 11 hours before are there for the rolling 12 h totals, from yesterday
    assert "_h_recent" in files


def test_test_hour_in_the_past_reads_the_recent_file(files):
    until = pd.Timestamp("2026-03-15 06:00", tz="UTC")
    hours = meteo.latest_hours("SPF", until=until)
    assert hours["observed_at"].max() == until
    assert set(hours["source_file"]) == {"recent"}


def test_test_hour_before_the_data_fails_clearly(files):
    with pytest.raises(meteo.WeatherNotAvailable, match="up to"):
        meteo.latest_hours("SPF", until=pd.Timestamp("2025-12-31 06:00", tz="UTC"))
