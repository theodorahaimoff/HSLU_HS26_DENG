"""About the data: what the dashboard is built on, and its limits."""
import streamlit as st

import queries as q
import ui

coverage = q.coverage()
ui.header("About the data", "Where the numbers come from, what exactly they measure, and what they can't tell you.",
          pill=ui.data_pill(coverage) if coverage["days"] else None)
with ui.card("about"):
    st.markdown(f"""
    The dashboard reads the curated tables of our batch pipeline in BigQuery (dataset `rail_weather`), built once a
    day by Kestra: **{int(coverage['days'])} operating days** from {coverage['first_day']:%d.%m.%Y} to
    {coverage['last_day']:%d.%m.%Y}, **{int(coverage['stop_events']):,} train stop events** at the 51 rail stops of
    the canton of Lucerne.
    
    | Table | One row = | Used for |
    |---|---|---|
    | `agg_weather_punctuality` | weather type × severity × stop × line × day type × time band, as counts | all shares (late, cancelled) |
    | `fact_stop_event` | one train at one stop on one day, with its delays and the weather of its hour | typical delays (median, 90th percentile) |
    | `dim_station` | one stop with its weather station | stop list, station mapping |
    | `dim_weather_severity` | one weather type × level, with the rule in words | legends |
    
    **Definitions.** Late = 3 minutes or more (Swiss punctuality definition). Departures and arrivals are counted
    separately: trains starting at a terminal station such as Luzern are usually punctual, arrivals carry the delay
    built up on the way. *Calm* = all seven weather types at level 0. Planned line closures (at least 30 % of a line's
    stop events cancelled on a day) are left out of all comparisons.
    
    **Limits.** Correlation, not causation: the data has no cause of delay. Five weather stations stand for the whole
    canton; snow, thunderstorms and icy conditions are derived, not measured. The severity thresholds are our own
    working values except rain level 3 (20 mm in 12 h, MeteoSwiss level 2); see `docs/decisions.md` (D18) and
    `docs/use_case.md`. Severe weather is rare, so results at level 3 rest on few events: the charts fade every result
    below the minimum number of events.
    
    **Sources.** Train data: [opentransportdata.swiss](https://opentransportdata.swiss) (Ist-Daten v2, Service
    Points v2). Weather: [MeteoSwiss](https://www.meteoswiss.admin.ch) Open Data, SwissMetNet hourly values.
    """)
with ui.card("classification"):
    ui.card_title("Weather classification", "Every weather type and level with its rule (D18)")
    st.dataframe(q.legend(), hide_index=True, width="stretch")
