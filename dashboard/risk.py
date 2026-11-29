"""Logic of the live view, kept out of the page script so it can be tested.

- classified_hours: latest MeteoSwiss hours of a station, classified like the pipeline (cached 10 min);
- time_band: the time bands of 20_fact_stop_event.sql;
- lookup: the narrowest scope with enough history for one condition and for calm weather.

MIN_EVENTS is fixed here: the live view is for travellers, who shouldn't have to tune a statistics setting.
Analysts change the threshold on the Findings page.
"""
import pandas as pd
import streamlit as st
from zoneinfo import ZoneInfo

import meteo
import queries as q
from classify import classify

MIN_EVENTS = 100  # measured departures a result needs, for the condition and for calm weather
LOCAL = ZoneInfo("Europe/Zurich")


@st.cache_data(ttl=600, show_spinner="Reading the latest MeteoSwiss measurement ...")
def classified_hours(station: str, until: pd.Timestamp | None = None) -> pd.DataFrame:
    """Latest hours of a station, classified; with `until`, the hours measured by then (test mode)."""
    return classify(meteo.latest_hours(station, until=until))


def test_time(value: str | None) -> tuple[pd.Timestamp | None, str | None]:
    """The time of ?test_hour=2026-11-29T06:00 (Swiss time) and an error message if it can't be used."""
    if not value:
        return None, None
    try:
        moment = pd.Timestamp(value)
    except ValueError:
        return None, f"test_hour '{value}' isn't a time. Use the form 2026-11-29T06:00."
    moment = moment.tz_localize(LOCAL) if moment.tzinfo is None else moment.tz_convert(LOCAL)
    now = pd.Timestamp.now(tz=LOCAL)
    if moment > now:
        return None, "test_hour is in the future: it shows past hours only."
    if moment.year != now.year:
        return None, f"test_hour must be in {now.year}: MeteoSwiss's recent files start on 1 January."
    return moment, None


def time_band(hour: int) -> str:
    """Same bands as 20_fact_stop_event.sql."""
    if hour < 5 or hour >= 22:
        return "night"
    if hour < 6:
        return "early_morning"
    if hour < 9:
        return "morning_peak"
    if hour < 16:
        return "midday"
    if hour < 19:
        return "evening_peak"
    return "evening"


def lookup(rows: pd.DataFrame, weather_type: str, level: int, stop: str, day_type: str, band: str,
           min_n: int) -> dict | None:
    """Counts for the condition and for calm in the narrowest scope with enough events in both."""
    scopes = [
        ("this stop, " + ("weekdays" if day_type == "weekday" else "weekends") + ", " + q.TIME_BAND_LABELS[band],
         (rows["stop_number"] == stop) & (rows["day_type"] == day_type) & (rows["time_band"] == band)),
        ("this stop, all days and times", rows["stop_number"] == stop),
        ("all stops, " + ("weekdays" if day_type == "weekday" else "weekends") + ", " + q.TIME_BAND_LABELS[band],
         (rows["day_type"] == day_type) & (rows["time_band"] == band)),
        ("all 51 stops, all days and times", pd.Series(True, index=rows.index)),
    ]
    condition = (rows["weather_type"] == weather_type) & (rows["severity_level"] == level)
    calm = rows["weather_type"] == "calm"
    for index, (name, scope) in enumerate(scopes):
        weather_counts = rows.loc[condition & scope, q.COUNTS].sum()
        calm_counts = rows.loc[calm & scope, q.COUNTS].sum()
        if weather_counts["departures_measured"] >= min_n and calm_counts["departures_measured"] >= min_n:
            return {"scope": name, "scope_index": index, "weather": weather_counts, "calm": calm_counts}
    return None
