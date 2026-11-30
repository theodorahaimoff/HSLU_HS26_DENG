# Use Case Description

## Problem

Weather is widely assumed to affect train punctuality, but there is no easily accessible,
quantified answer for a specific region. This project quantifies how different weather
types and severities relate to train delays and cancellations in the canton of Lucerne.

## Users

**Primary: commuters in the canton of Lucerne.** They want to know how likely their train
is to be late or cancelled under given weather conditions, so they can plan buffer time.

**Secondary: analysts / regional transport planners.** They want to know which lines,
stations and times of day are most sensitive to weather.

## Analytical questions

1. What is the probability of a train being late (e.g. 3 min or more) at departure and at arrival, for each weather type and severity level, compared with calm/dry conditions?
2. What is the typical delay (median, 90th percentile) under each weather type and severity?
3. At which severity level do cancellation rates increase noticeably?
4. Which stations and lines in the canton are most weather-sensitive?
5. Does the weather effect differ by time of day (e.g. rush hour)?

The delay threshold is 3 minutes, the common Swiss punctuality definition (a working value, D18).

## Weather types and severity

All weather types are derived from the hourly SwissMetNet values we download. MeteoSwiss's
official warning criteria also use hail size and lightning for thunderstorms; these are
**not** part of the station data, so our thunderstorm type is a proxy based on rain
intensity and gusts only.

| Weather type | Parameters (hourly) | Derivation |
|---|---|---|
| Rain | `rre150h0` precipitation | Direct; rolling 12 h / 24 h totals for the official levels |
| Wind | `fu3010h1` gust peak (km/h) | Direct |
| Heat | `tre200hx` hourly maximum air temperature | Direct, per hour (MeteoSwiss warns on the daily mean, see below) |
| Frost | `tre200hn` air temperature minimum (`tre005hn`, 5 cm above grass, only at LUZ, is kept as an extra column) | Direct |
| Snow | `rre150h0` + `tre200h0` (precipitation at around/below 0 °C); `htoauths` snow depth only as a supporting check | Derived (approximation) |
| Thunderstorm | `rre150h0` rain intensity (mm/h) + `fu3010h1` gusts; no hail or lightning data | Derived (proxy) |
| Icy conditions | `rre150h0` + `tre200hn` below 0 °C | Derived (proxy) |

Each type is classified into a small number of severity levels (e.g. none / light /
moderate / severe).

**Why our own classification:** MeteoSwiss's historical weather warnings (danger levels
1–5) are not published as open data; the
[MeteoSwiss open data catalogue](https://opendatadocs.meteoswiss.ch/) covers ground-based
measurements, atmosphere measurements, climate data, radar data and forecast data, but no
warnings (checked September 2026). Severity is therefore derived from the measured hourly values.

**How the scale is anchored:** the thresholds follow the warning criteria MeteoSwiss
publishes for its danger levels. Important for the implementation:

- The official rain and snow thresholds are **totals over 12 to 72 hours** and differ by region
  (e.g. level 2 continuous rain north of the Alps, which includes Lucerne: 20 mm in 12 h or
  30 mm in 24 h), so the pipeline computes rolling totals from the hourly values before classifying.
- Snow thresholds also depend on altitude (below or above 800 m). Escholzmatt (853 m) is the only
  stop above 800 m. Our classification is per weather station and uses the lowland values for every stop;
  Escholzmatt is classified with its station (see `dim_station`), which is a simplification.
- Heat warnings use the **daily mean temperature** (level 2 from 25 °C for one or two days, level 3 from 25 °C
  for at least three days). Our heat type is per hour (hourly maximum of 25 / 30 / 33 °C), because a train
  meets the weather of its hour; it is our own scale and does not correspond to the warning levels.
- Wind warnings start at level 2 with gusts of 90 to 110 km/h in the lowlands. Our wind levels (40 / 60 /
  80 km/h) are all below that: they describe everyday wind, not warning-level storms.
- Short intense rain in thunderstorms is defined **per hour** (30–50 mm/h and > 50 mm/h),
  which can be applied to the hourly values directly.
- MeteoSwiss only warns from **level 2** upwards. Everyday conditions below that (e.g. light
  rain) get our own lower categories, documented as such.

The thresholds are documented in the repository (`transformations/bigquery/11_dim_weather_hour.sql`,
legend in the table `dim_weather_severity`). **Status:** only the rain level 3 follows a MeteoSwiss
threshold; the other values are our own working values and still have to be checked against the
MeteoSwiss threshold tables (D18).

Sources:
- [Beschreibung zu den Gefahrenstufen](https://www.meteoswiss.admin.ch/dam/jcr:a5aa1c52-b634-45dd-9757-12004070c8af/beschreibungenzudengefahrenstufen.pdf)
  (MeteoSwiss, May 2021, German): chapter 4 contains the threshold tables for wind, rain
  and snow per danger level
- MeteoSwiss explanation of the danger levels, one page per hazard, with the values in the
  expandable "Additional information" section of each level, e.g.
  [snow](https://www.meteoswiss.admin.ch/weather/hazards/explanation-of-the-danger-levels/snow.html)
  and [thunderstorms](https://www.meteoswiss.admin.ch/weather/hazards/explanation-of-the-danger-levels/thunderstorms.html)
- [How MeteoSwiss prepares severe-weather warnings](https://www.meteoswiss.admin.ch/weather/hazards/how-severe-weather-warnings-are-prepared.html)
  (warning types and warning regions)

## Data product

The curated tables in the BigQuery dataset `rail_weather` (built, see
[architecture v1.0](architecture/architecture_v1.0.md) and decision D18):

| Table | Grain (one row = …) | Purpose |
|---|---|---|
| `fact_stop_event` | one train stop event (operating day × journey × stop), with stop role (origin / terminus / intermediate), arrival delay and departure delay (each only from `REAL` actual times), late flags (3 minutes or more), cancellation flag, line-closure flag, day type, time band and the weather classification of its hour | Detailed analysis |
| `dim_station` | one of the 51 rail stops in the canton of Lucerne, with coordinates, its assigned weather station, distance and altitude difference | Filtering / mapping |
| `dim_weather_hour` | one weather station × hour, with measurements and a severity level (0 to 3) per weather type | Weather context |
| `dim_weather_severity` | one weather type × severity level, with the rule in words | Legends, documentation of the scale |
| `agg_weather_punctuality` | one weather type × severity level × stop × line × day type × time band, as counts (stop events, cancelled, measured and late departures and arrivals) and medians / 90th percentiles | Answering the user questions directly |

The baseline of the comparison is the weather type `calm` (all seven types at level 0). Rates are computed from
the counts, so they can be added up over any selection (for example all lines of one stop).

## Dashboard (Streamlit)

The curated tables are presented in a Streamlit dashboard with two views:

- **Findings:** delay and cancellation rates by weather type and severity, compared with the calm/dry baseline; most weather-sensitive stations and lines; number of observations per result.
- **Live view:** the user selects a station; the dashboard fetches the latest available MeteoSwiss measurement for the assigned weather station, applies the same severity classification as the pipeline, and looks up the historical delay/cancellation probability for those conditions.

The live view is a lookup, not a prediction model: the pipeline itself stays a
batch pipeline, and the dashboard only reads its results plus one current weather value.

## Limitations of the interpretation

- **Correlation, not causation.** Delays have many causes (technical faults, staff shortages, accidents, personal injuries); the data does not contain causes.
- **Baseline comparison.** Results are always reported relative to calm/dry weather to separate weather-related effects from the general delay level.
- **Rare events.** Severe weather occurs rarely; results for high severity levels may be based on few observations and will be reported with counts.
- **Day and time of day.** Rainy days differ from dry days in other ways, and rain is not spread evenly over the hours. The comparison on the same day and in the same time band (query 17) shows a smaller effect than the plain comparison; first results: [findings.md](findings.md).
- **Departures vs. arrivals.** Trains starting at their origin (e.g. Luzern, a terminal station) are usually punctual, while arrivals carry the delay built up along the route. Departure and arrival delays are therefore analysed separately and not mixed into one number.