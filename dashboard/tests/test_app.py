"""Every view of the dashboard runs without errors and shows its main parts (BigQuery and MeteoSwiss faked).

    pytest dashboard/tests
"""
import sys
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
DASHBOARD = HERE.parent
sys.path[:0] = [str(DASHBOARD), str(HERE)]

import fake_bigquery  # noqa: E402
import meteo  # noqa: E402
import queries  # noqa: E402
import settings  # noqa: E402
import risk  # noqa: E402


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    risk.classified_hours.clear()
    queries.run.clear() if hasattr(queries.run, "clear") else None
    monkeypatch.setattr(settings, "get_settings", lambda: settings.Settings("p", "europe-west6", "rail_weather",
                                                                            Path("/dev/null")))
    monkeypatch.setattr(queries, "run", fake_bigquery.run)
    monkeypatch.setattr(queries, "table", lambda name: f"`p.rail_weather.{name}`")
    monkeypatch.setattr(meteo, "latest_hours",
                        lambda station, hours=36, until=None: fake_bigquery.weather_hours(station, until=until))


def page(path: str) -> AppTest:
    at = AppTest.from_file(str(DASHBOARD / "app.py"), default_timeout=30)
    at.run()
    if path != "views/live_view.py":
        at.switch_page(path)
        at.run()
    assert not at.exception, at.exception
    return at


def test_live_view_shows_conditions_and_lookup():
    at = page("views/live_view.py")
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    # conditions as status badges: colour + icon + level name
    assert ":orange-badge[:material/warning: rain: moderate]" in text
    assert ":yellow-badge[:material/info: wind: light]" in text
    assert ":green-badge[:material/check_circle: snow: none]" in text
    labels = [m.label for m in at.metric]
    assert any(label.startswith("Trains leaving 3+ min late") for label in labels)
    assert "Cancelled" in labels and "1 train in 10 leaves at least" in labels
    assert {"Precipitation", "Temperature", "Lowest (frost)", "Gusts"} <= set(labels)
    assert not at.error


def test_live_view_without_enough_history(monkeypatch):
    monkeypatch.setattr(risk, "MIN_EVENTS", 10**7)
    at = page("views/live_view.py")
    assert not at.exception
    assert not at.sidebar.number_input  # no statistics setting for travellers
    assert any("doesn't have" in i.value for i in at.info) or at.dataframe


def test_live_view_when_meteoswiss_is_down(monkeypatch):
    def down(station, hours=36, until=None):
        raise meteo.WeatherNotAvailable("network")
    monkeypatch.setattr(meteo, "latest_hours", down)
    risk.classified_hours.clear()
    at = page("views/live_view.py")
    assert any("not available" in e.value for e in at.error)


def test_findings_runs_for_every_weather_type_and_direction():
    at = page("views/findings.py")
    assert at.number_input[0].label == "Minimum trains per result"  # in the filters, not the sidebar
    for weather_type in fake_bigquery.TYPES:
        at.selectbox[0].set_value(weather_type).run()
        assert not at.exception, (weather_type, at.exception)
    labels = [m.label for m in at.metric]
    assert labels[0] == "Late departures, calm"
    assert len(at.dataframe) >= 2  # stops and lines tables


def test_findings_with_filters_and_arrivals():
    at = page("views/findings.py")
    at.selectbox[1].set_value("arrivals")
    at.selectbox[2].set_value("weekend")
    at.selectbox[4].set_value("8505000")
    at.run()
    assert not at.exception
    assert at.metric[0].label == "Late arrivals, calm"


def test_about_page():
    at = page("views/about.py")
    assert "50 operating days" in at.markdown[0].value


def test_lookup_widens_the_scope_until_there_are_enough_events():
    agg = fake_bigquery.AGG.drop(columns=["stop_name", "line"])
    narrow = risk.lookup(agg, "rain", 3, "8505000", "weekday", "midday", 10)
    wide = risk.lookup(agg, "rain", 3, "8505000", "weekday", "midday", 200)
    assert narrow is not None and wide is not None
    assert narrow["scope_index"] < wide["scope_index"]
    assert risk.lookup(agg, "rain", 3, "8505000", "weekday", "midday", 10**7) is None


def test_live_view_test_mode_shows_a_past_hour():
    at = AppTest.from_file(str(DASHBOARD / "app.py"), default_timeout=30)
    at.query_params["test_hour"] = f"{pd.Timestamp.now().year}-01-02T06:00"
    at.run()
    assert not at.exception, at.exception
    assert any("Test mode" in i.value for i in at.info)
    text = " ".join(m.value for m in at.markdown)
    assert "rain: moderate" in text  # the fake's last hour, ending at the test time


def test_live_view_rejects_a_future_test_hour():
    at = AppTest.from_file(str(DASHBOARD / "app.py"), default_timeout=30)
    at.query_params["test_hour"] = "2999-01-01T06:00"
    at.run()
    assert not at.exception, at.exception
    assert any("future" in w.value for w in at.warning)
