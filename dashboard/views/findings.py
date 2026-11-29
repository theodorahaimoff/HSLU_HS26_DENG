"""Findings: how late and cancelled trains change with the weather, always against calm weather.

Answers the analytical questions of docs/use_case.md:
1. share of late departures / arrivals per weather type and severity, against calm  -> "Late by severity"
2. typical delay (median, 90th percentile) per severity                              -> "Typical delay"
3. from which severity cancellations rise                                             -> "Cancellations"
4. which stops and lines are most weather-sensitive                                   -> the two tables
5. whether the effect differs by time of day                                          -> "Time of day"
"""
import pandas as pd
import streamlit as st

import charts
import queries as q
import ui
from classify import LEVEL_LABELS, WEATHER_TYPES

coverage = q.coverage()
ui.header("Findings", "See how rain, snow, wind and other weather change how often trains run late or are "
          "cancelled, compared with calm days. Use the filters to look at one stop, line or time of day.", pill=ui.data_pill(coverage) if coverage["days"] else None)
if not coverage["days"]:
    st.warning("The curated tables are empty: run the pipeline first (README, section 7).")
    st.stop()

stations = q.stations()
stop_names = dict(zip(stations["stop_number"], stations["stop_name"]))

# --- filters, in one card --------------------------------------------------------------------------------
with ui.card("filters"):
    c1, c2, c3, c4, c5, c6 = st.columns([1.1, 1, 1, 1.2, 1.4, 1])
    weather_type = c1.selectbox(
        "Weather type", WEATHER_TYPES, format_func=str.capitalize,
        help="Measured at the nearest of five MeteoSwiss stations. Snow, thunderstorms and icy conditions aren't "
             "measured directly but estimated from rain, temperature and gusts. More under About the data.")
    direction = c2.selectbox("Measure", list(q.DIRECTIONS), format_func=str.capitalize,
                             help="Departures or arrivals, never mixed: trains starting at a terminus like Luzern "
                                  "usually leave on time, while arrivals carry the delay of the whole route.")
    day_type = c3.selectbox("Days", [None, "weekday", "weekend"],
                            format_func=lambda v: "all days" if v is None else v + "s",
                            help="Weekdays (Monday to Friday) or weekends. Public holidays count as weekdays. "
                                 "Weekends usually have fewer late trains.")
    time_band = c4.selectbox("Time of day", [None, *q.TIME_BANDS],
                             format_func=lambda v: "all day" if v is None else q.TIME_BAND_LABELS[v],
                             help="When the train was scheduled at the stop, grouped into bands such as the "
                                  "morning peak (6 to 9).")
    stop_number = c5.selectbox("Stop", [None, *stations["stop_number"]],
                               format_func=lambda v: "all 51 stops" if v is None else stop_names.get(v, v),
                               help="One of the 51 rail stops in the canton of Lucerne, or all of them.")
    line = c6.selectbox("Line", [None, *q.lines()], format_func=lambda v: "all lines" if v is None else v,
                        help="A train line such as S1 or IR26, or all lines.")
    t1, _ = st.columns([1.6, 5.1])
    min_n = t1.number_input(
        "Minimum trains per result", min_value=10, max_value=2000, value=100, step=10,
        help="How many measured trains a percentage needs to count. With few trains a share is mostly chance "
             "(3 of 10 late = 30 %). Results below are faded and left out of the rankings.")
filters = q.Filters(day_type=day_type, time_band=time_band, stop_number=stop_number, line=line)

with st.sidebar:
    st.caption(f"{int(coverage['stop_events']):,} stop events. Tables built "
               f"{coverage['built_at']:%d.%m.%Y %H:%M} UTC.")

word = "departures" if direction == "departures" else "arrivals"
if weather_type in ("frost", "icy"):
    st.info("Frost and icy conditions use the ground temperature (5 cm above grass) at Luzern (LUZ) and the "
            "air temperature at the other four stations. Stops served by LUZ therefore get frost hours more "
            "often; compare stops with care.", icon=":material/warning:")

# --- data per severity level ------------------------------------------------------------------------------
levels = q.add_rates(q.by_level(weather_type, filters), direction)
calm = levels[levels["weather_type"] == "calm"]
typed = levels[levels["weather_type"] == weather_type].copy()
if typed.empty:
    st.warning("No stop events match this selection. Choose fewer filters.")
    st.stop()
typed["level"] = typed["severity_level"].map(lambda v: f"{v} {LEVEL_LABELS[v]}")
baseline_late = calm["late_pct"].iloc[0] if not calm.empty else None
baseline_cancelled = calm["cancelled_pct"].iloc[0] if not calm.empty else None
calm_n = int(calm["n"].iloc[0]) if not calm.empty else 0
reliable = typed[(typed["severity_level"] > 0) & (typed["n"] >= min_n)]

days = q.daily(filters)
measured, late, _ = q.DIRECTIONS[direction]
days["late_pct"] = [q.share(a, b) for a, b in zip(days[late], days[measured])]

# --- KPI tiles -----------------------------------------------------------------------------------------------
t1, t2, t3, t4 = st.columns(4)
t1.metric(f"Late {word}, calm", "–" if baseline_late is None else f"{baseline_late:.1f} %",
          icon=ui.TYPE_ICONS["calm"], height="stretch", help=f"Late = 3 minutes or more. Based on {calm_n:,} measured {word}.")
if reliable.empty:
    t2.metric(f"Late, {weather_type}", "too few events", icon=ui.TYPE_ICONS[weather_type], height="stretch",
              help=f"No severity level above 0 has {min_n} measured {word} in this selection.")
else:
    top = reliable.iloc[-1]
    delta = None if baseline_late is None else f"{top['late_pct'] - baseline_late:+.1f} points vs calm"
    t2.metric(f"Late, {weather_type} {top['level']}", f"{top['late_pct']:.1f} %", delta=delta,
              delta_color="inverse", icon=ui.TYPE_ICONS[weather_type], height="stretch",
              help=f"Highest level with at least {min_n} events: {int(top['n']):,} measured {word}.")
t3.metric("Cancelled, calm", "–" if baseline_cancelled is None else f"{baseline_cancelled:.2f} %",
          icon=":material/cancel:", height="stretch",
          help="Share of stop events that were cancelled. Planned closures are left out.")
if days.empty:
    t4.metric(f"Late {word} per day", "–", icon=":material/calendar_month:", height="stretch")
else:
    t4.metric(f"Late {word} per day", f"{days['late_pct'].iloc[-1]:.1f} %", icon=":material/calendar_month:",
              height="stretch",
              chart_data=days["late_pct"].round(1).tolist(), chart_type="bar",
              help=f"All weather. Value: the last loaded day ({days['operating_day'].iloc[-1]:%d.%m.}); "
                   "bars: one per loaded day.")

# --- severity: late share and how rare each level is -------------------------------------------------------
left, right = st.columns([2, 1])
with left, ui.card("levels"):
    ui.card_title(f"Late {word} by {weather_type} severity",
                  "Whiskers: 95 % interval. Faded bars: fewer trains than the minimum in the filters.")
    st.altair_chart(charts.level_chart(typed, "late_pct", "late_low", "late_high", "n", baseline_late, min_n,
                                       f"Late {word} (%)"), width="stretch")
    ui.level_legend()
with right, ui.card("share"):
    ui.card_title("How often each level occurs", f"Stop events by {weather_type} severity")
    st.altair_chart(charts.share_donut(typed, "stop events"), width="stretch")
    ui.level_legend(include_calm=False)

# --- cancellations and typical delays -------------------------------------------------------------------
left, right = st.columns(2)
with left, ui.card("cancellations"):
    ui.card_title("Cancellations by severity", "Share of stop events cancelled. Planned line closures are left out.")
    st.altair_chart(charts.level_chart(typed, "cancelled_pct", None, None, "stop_events", baseline_cancelled,
                                       min_n, "Cancelled (%)"), width="stretch")
with right, ui.card("delays"):
    delays = q.delay_by_level(weather_type, filters)
    prefix = "departure" if direction == "departures" else "arrival"
    ui.card_title(f"Typical delay of {word}",
                  "Median: half of the trains are later. 90th percentile: one train in ten is later.")
    if delays.empty:
        st.caption("No measured delays in this selection.")
    else:
        delays["order"] = [-1 if t == "calm" else lvl for t, lvl in zip(delays["weather_type"], delays["severity_level"])]
        delays = delays.sort_values("order")
        delays["level"] = [("calm" if t == "calm" else f"{lvl} {LEVEL_LABELS[lvl]}")
                           for t, lvl in zip(delays["weather_type"], delays["severity_level"])]
        st.altair_chart(charts.delay_chart(delays, f"{prefix}_median_min", f"{prefix}_p90_min", f"{word}_measured",
                                           min_n), width="stretch")

with st.expander("Table view of the severity levels and what they mean"):
    table = typed[["level", "stop_events", "n", "late_pct", "late_low", "late_high", "cancelled", "cancelled_pct"]]
    st.dataframe(table.rename(columns={"level": "Severity", "stop_events": "Stop events", "n": f"Measured {word}",
                                       "late_pct": "Late (%)", "late_low": "Interval from (%)",
                                       "late_high": "Interval to (%)", "cancelled": "Cancelled",
                                       "cancelled_pct": "Cancelled (%)"}),
                 hide_index=True, column_config={c: st.column_config.NumberColumn(format="%.1f") for c in
                                                 ("Late (%)", "Interval from (%)", "Interval to (%)")})
    legend = q.legend()
    st.markdown("**What the levels mean** (working values, D18)")
    st.dataframe(legend[legend["weather_type"].isin([weather_type, "calm"])][["weather_type", "severity_level",
                 "severity_label", "rule"]], hide_index=True)

# --- where and when --------------------------------------------------------------------------------------
st.subheader("Where and when the weather matters most")
min_level = st.segmented_control("Weather counted from level", [1, 2, 3], default=1,
                                 format_func=lambda v: f"{v} {LEVEL_LABELS[v]}") or 1
label = f"{weather_type} ≥ {min_level}"

with ui.card("time_of_day"):
    ui.card_title(f"Late {word} by time of day", f"{label} against calm weather, same days, stops and lines")
    bands = q.weather_vs_calm(weather_type, min_level, "time_band",
                              q.Filters(day_type=day_type, stop_number=stop_number, line=line))
    bands = q.add_rates(q.add_rates(bands, direction, "weather_"), direction, "calm_")
    bands["time_band"] = bands["grp"].map(q.TIME_BAND_LABELS)
    bands = bands.dropna(subset=["time_band"])
    st.altair_chart(charts.compare_chart(bands, "time_band", [q.TIME_BAND_LABELS[b] for b in q.TIME_BANDS],
                                         label, min_n), width="stretch")


def sensitivity(group: str, extra: q.Filters) -> pd.DataFrame:
    frame = q.weather_vs_calm(weather_type, min_level, group, extra)
    frame = q.add_rates(q.add_rates(frame, direction, "weather_"), direction, "calm_")
    frame = frame[(frame["weather_n"] >= min_n) & (frame["calm_n"] >= min_n)].copy()
    frame["difference"] = frame["weather_late_pct"] - frame["calm_late_pct"]
    return frame.sort_values("difference", ascending=False)


columns = {"difference": "Difference (points)", "weather_late_pct": f"Late in {label} (%)",
           "calm_late_pct": "Late in calm (%)", "weather_n": f"Events in {label}", "calm_n": "Events in calm"}
number_format = {name: st.column_config.NumberColumn(format="%.1f") for name in
                 (columns["weather_late_pct"], columns["calm_late_pct"])}
number_format[columns["difference"]] = st.column_config.ProgressColumn(
    format="%+.1f", min_value=-20, max_value=20, help="Late share in this weather minus late share in calm weather")

left, right = st.columns(2)
with left, ui.card("stops"):
    ui.card_title("Most weather-sensitive stops", "Each stop compared with itself in calm weather")
    stops = sensitivity("stop", q.Filters(day_type=day_type, time_band=time_band, line=line))
    stops = stops.merge(stations[["stop_number", "weather_station"]], left_on="grp", right_on="stop_number", how="left")
    st.dataframe(stops[["stop_name", "weather_station", *columns]].rename(
        columns={"stop_name": "Stop", "weather_station": "Station", **columns}),
        hide_index=True, column_config=number_format)
with right, ui.card("lines"):
    ui.card_title("Most weather-sensitive lines", "Each line compared with itself in calm weather")
    by_line = sensitivity("line", q.Filters(day_type=day_type, time_band=time_band, stop_number=stop_number))
    st.dataframe(by_line[["grp", *columns]].rename(columns={"grp": "Line", **columns}),
                 hide_index=True, column_config=number_format)
st.caption(f"Only stops and lines with at least {min_n} measured {word} in both conditions, so a line that is "
           "always late doesn't top the list for that reason alone.")

st.info("**How to read this.** These are correlations: the data has no cause of delay, and many delays have "
        "nothing to do with the weather. Thresholds are our own working values (except rain level 3), "
        "and weekends and night hours have fewer late trains anyway, so compare within the same days and "
        "time of day using the filters above.", icon=":material/lightbulb:")
