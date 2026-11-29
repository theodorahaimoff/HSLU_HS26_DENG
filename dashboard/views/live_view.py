"""Live view: today's weather at your stop, and how often trains were late in such weather before.

1. The stop's weather station (dim_station, the mapping of D4).
2. The latest hourly MeteoSwiss values of that station, classified with the pipeline's rules (classify.py).
3. A lookup in agg_weather_punctuality for those conditions, narrowing down as far as the history allows:
   this stop at this time of day -> this stop -> all stops at this time of day -> all stops.
   The calm baseline is always taken from the same scope, so the two numbers are comparable.
This is a lookup of historical shares, not a prediction (docs/use_case.md).
"""
from datetime import datetime

import pandas as pd
import streamlit as st

import queries as q
import ui
from classify import LEVEL_LABELS, WEATHER_TYPES, active_conditions
from meteo import WeatherNotAvailable
from risk import LOCAL, MIN_EVENTS, classified_hours, lookup, test_time, time_band


def pct(counts: pd.Series, late: str, measured: str) -> float:
    return q.share(counts[late], counts[measured])


def ago(age) -> str:
    hours_ago = age.total_seconds() / 3600
    if hours_ago < 1:
        return "less than an hour ago"
    return f"about {hours_ago:.0f} hour{'s' if round(hours_ago) != 1 else ''} ago"


def series(column: str) -> list[float]:
    """The last 24 hours of one measurement, for the sparkline in a tile (gaps left out)."""
    return hours[column].tail(24).dropna().round(1).tolist()


def value(column: str, unit: str, digits: int = 1) -> str:
    return f"{latest[column]:.{digits}f} {unit}" if pd.notna(latest[column]) else "–"


# Test mode: ?test_hour=2026-11-29T06:00 shows the hour measured by then instead of the latest one,
# and looks the history up for that day and time. For checking the badges and for screenshots.
test_moment, test_problem = test_time(st.query_params.get("test_hour"))
now = test_moment.to_pydatetime() if test_moment is not None else datetime.now(LOCAL)
day_type = "weekend" if now.weekday() >= 5 else "weekday"
band = time_band(now.hour)
ui.header("Live view", "Choose your stop to see today's weather there, and how punctual trains have been "
          "in the same kind of weather so far. It's based on our past data, so it's a guide, not a forecast.",
          pill=f"{'Test' if test_moment is not None else 'Now'}: <b>{day_type}</b> · {q.TIME_BAND_LABELS[band]}")
if test_problem:
    st.warning(f"{test_problem} Showing the latest measurement instead.", icon=":material/error:")
if test_moment is not None:
    st.info(f"**Test mode:** showing the weather measured by {test_moment:%H:%M} on {test_moment:%d.%m.%Y}, "
            "not the latest measurement. Remove `?test_hour=...` from the address to go back.",
            icon=":material/science:")

stations = q.stations()
names = dict(zip(stations["stop_number"], stations["stop_name"]))
default = next((i for i, name in enumerate(stations["stop_name"]) if name == "Luzern"), 0)

with ui.card("stop"):
    stop = st.selectbox("Choose your stop", stations["stop_number"], index=default,
                        format_func=lambda v: names.get(v, v),
                        help="All 51 rail stops in the canton of Lucerne. Type to search.")
    station_row = stations.set_index("stop_number").loc[stop]
    station = station_row["weather_station"]
    try:
        hours = classified_hours(station, test_moment.tz_convert('UTC') if test_moment is not None else None)
    except WeatherNotAvailable as problem:
        st.error(f"The current MeteoSwiss measurement is not available: {problem}")
        st.stop()
    known = hours[hours["is_calm"].notna()]
    latest = (known if not known.empty else hours).iloc[-1]
    end_local = latest["observed_at"].tz_convert(LOCAL)
    start_local = end_local - pd.Timedelta(hours=1)
    age = datetime.now(LOCAL) - end_local.to_pydatetime()
    st.html(f'<p class="rw-card-sub" style="margin-top:0.1rem">Weather station <b>{station}</b>, '
            f'{station_row["station_distance_km"]:.1f} km away, {station_row["station_height_diff_m"]:+.0f} m '
            f'altitude difference. Measured {start_local:%H:%M}–{end_local:%H:%M} on {end_local:%d.%m.%Y} '
            + (f'({ago(age)}).</p>' if test_moment is None else '(test mode).</p>'))
    st.divider()
    ui.card_title("Conditions now" if test_moment is None else "Conditions at the test time",
                  f"The last measured hour at {station}, sorted into our weather levels")
    with st.container(horizontal=True, gap="small"):
        for name in WEATHER_TYPES:
            ui.severity_badge(name, latest[f"{name}_severity"])

m1, m2, m3, m4 = st.columns(4)
m1.metric("Precipitation", value("rre150h0", "mm"), icon=":material/water_drop:", height="stretch",
          chart_data=series("rre150h0"), chart_type="bar", help=f"Last hour. Last 12 hours: "
          f"{latest['rain_12h_mm'] + latest['snow_12h_mm']:.1f} mm. Bars: last 24 hours. "
          + ("Snowing (precipitation at 1 °C or colder)." if latest["is_snowing"] else ""))
m2.metric("Temperature", value("tre200h0", "°C"), icon=":material/thermostat:", height="stretch",
          chart_data=series("tre200h0"), chart_type="line", help="Air temperature 2 m above ground. Line: last 24 hours.")
m3.metric("Lowest (frost)", value("frost_temperature_c", "°C"), icon=":material/severe_cold:", height="stretch",
          chart_data=series("frost_temperature_c"), chart_type="line",
          help="Ground temperature 5 cm above grass at LUZ, air minimum elsewhere. Line: last 24 hours.")
m4.metric("Gusts", value("fu3010h1", "km/h", 0), icon=":material/air:", height="stretch",
          chart_data=series("fu3010h1"), chart_type="line", help="Strongest gust of the hour. Line: last 24 hours.")

conditions = active_conditions(latest)
if not conditions:
    st.warning("Some measurements are missing in the latest hour, so the conditions can't be classified "
               "(never counted as calm).")
    st.stop()

rows = q.aggregate_rows([t for t, _ in conditions])
results = []
for weather_type, level in conditions:
    found = lookup(rows, weather_type, level, stop, day_type, band, MIN_EVENTS)
    label = "calm" if weather_type == "calm" else f"{weather_type} {level} {LEVEL_LABELS[level]}"
    if found is None:
        results.append({"Condition": label, "Scope": "not enough history yet"})
        continue
    w, c = found["weather"], found["calm"]
    results.append({
        "Condition": label, "Scope": found["scope"], "scope_index": found["scope_index"],
        "weather_type": weather_type, "level": level,
        "Late departures (%)": pct(w, "departures_late", "departures_measured"),
        "Calm: late dep. (%)": pct(c, "departures_late", "departures_measured"),
        "Late arrivals (%)": pct(w, "arrivals_late", "arrivals_measured"),
        "Cancelled (%)": q.share(w["cancelled"], w["stop_events"]),
        "Calm: cancelled (%)": q.share(c["cancelled"], c["stop_events"]),
        "Departures measured": int(w["departures_measured"]),
    })
table = pd.DataFrame(results)
usable = table.dropna(subset=["Late departures (%)"]) if "Late departures (%)" in table else table.iloc[0:0]

PLACE = names.get(stop, stop)
if usable.empty:
    st.info(f"Current conditions: {', '.join(table['Condition'])}. The history doesn't have {MIN_EVENTS} measured "
            "departures in these conditions yet, not even across all stops. Results will appear once more days "
            "are loaded.", icon=":material/hourglass_empty:")
    st.stop()

headline = usable.sort_values("Late departures (%)", ascending=False).iloc[0]
st.subheader(f"In {LEVEL_LABELS[int(headline['level'])]} {headline['weather_type']} at {PLACE}"
             if headline["weather_type"] != "calm" else f"In calm weather at {PLACE}")
icon = ui.TYPE_ICONS.get(headline["weather_type"], ":material/train:")
h1, h2, h3 = st.columns(3)
if headline["weather_type"] == "calm":
    h1.metric("Trains leaving 3+ min late", f"{headline['Late departures (%)']:.0f} %", icon=icon, height="stretch",
              help="Calm weather right now: this is the normal level.")
else:
    h1.metric("Trains leaving 3+ min late", f"{headline['Late departures (%)']:.0f} %", height="stretch",
              delta=f"{headline['Late departures (%)'] - headline['Calm: late dep. (%)']:+.0f} points vs calm",
              delta_color="inverse", icon=icon)
h2.metric("Cancelled", f"{headline['Cancelled (%)']:.1f} %", icon=":material/cancel:", height="stretch",
          help=f"In calm weather: {headline['Calm: cancelled (%)']:.1f} %. Planned closures left out.")

# Typical delay in the same scope, from the single stop events (medians can't be added up).
scope_filters = [
    q.Filters(day_type=day_type, time_band=band, stop_number=stop),
    q.Filters(stop_number=stop),
    q.Filters(day_type=day_type, time_band=band),
    q.Filters(),
][int(headline["scope_index"])]
delay_type = WEATHER_TYPES[0] if headline["weather_type"] == "calm" else headline["weather_type"]
delays = q.delay_by_level(delay_type, scope_filters)
match = delays[(delays["weather_type"] == headline["weather_type"]) & (delays["severity_level"] == headline["level"])]
if not match.empty and pd.notna(match["departure_p90_min"].iloc[0]):
    h3.metric("1 train in 10 leaves at least", f"{match['departure_p90_min'].iloc[0]:.0f} min late",
              icon=":material/schedule:", height="stretch",
              help=f"90th percentile of the departure delay; median {match['departure_median_min'].iloc[0]:.1f} min.")

with ui.card("lookup"):
    ui.card_title("All current conditions" if len(table) > 1 else "Lookup",
                  f"Based on: {headline['Scope']}, {int(headline['Departures measured']):,} measured departures.")
    show = table.drop(columns=[c for c in ("scope_index", "weather_type", "level") if c in table])
    st.dataframe(show, hide_index=True, column_config={c: st.column_config.NumberColumn(format="%.1f") for c in show
                                                       if c.endswith("(%)")})

st.info("**What this is.** The share of trains that were late or cancelled in the same weather in our history, "
        "measured at the nearest weather station. It can't know about today's disruptions, construction or "
        "accidents, and weather thresholds are our own working values (D18).", icon=":material/lightbulb:")
