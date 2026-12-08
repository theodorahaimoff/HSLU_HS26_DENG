# Findings (8 December 2026)

First results of the aggregate `agg_weather_punctuality` on **61 operating days, 8 October to 7 December 2026**
(329,647 stop events at 51 stops in canton Lucerne). The numbers come from the queries 11 to 17 of
[sql/verification_bigquery.sql](../sql/verification_bigquery.sql); the output is in
[evidence/2026-12-08_bigquery_verification_output.txt](evidence/2026-12-08_bigquery_verification_output.txt).
A stop event counts as **late** with a delay of 3 minutes or more (D18). Planned line closures and hours with
an unknown weather type are left out. The answers belong to the questions of [use_case.md](use_case.md).

**Read this first.** The data covers nine weeks of autumn and early December. The results show how delays and weather go together
in this period. They do not show that the weather causes the delays (Ist-Daten has no cause of delay), and they
do not say anything about winter or summer.

## What the data shows

| Question | Result | How sure we are |
|---|---|---|
| Are late departures more likely in rain? | 8.5 % in calm weather, 9.0 % without rain, **13.8 %** at level 1 (67,644 departures), 16.2 % at level 2 (9,930), 15.7 % at level 3 (3,439) | Large samples. But see the comparison within the same day below |
| Is wind similar? | 10.1 % at level 0, **15.2 %** at level 1 (14,004), 17.5 % at level 2 (2,714), 16.0 % at level 3 (420) | Level 1 and 2 solid, level 3 is small |
| Do cancellations rise with the weather? | **Not with rain or wind** (calm 1.7 %, rain level 1 1.1 %, rain level 3 1.8 %, wind 0 to 1.7 %). With light frost they are higher: 3.0 % against 1.5 % without frost | Solid for rain and wind. The frost difference is not checked within the same day |
| Does the effect depend on the time of day? | Early morning: no clear difference (6.7 % calm, 7.4 % rain level 1). Evening peak: 9.9 % calm, **17.7 %** rain level 1, 27.7 % at level 3 (1,082 departures) | The weather also changes during the day, so this partly shows when it rained |
| Which stops are worst in rain? | Hüswil (31.5 %), Brittnau-Wikon (29.8 %), Ballwil (28.5 %), Ermensee (28.0 %), Wolhusen Weid (27.5 %). Most are served by the stations EGO and MOA | Stops differ in line and traffic too, so this is a first look, not a ranking of stops |
| Snow, frost, icy conditions, heat, thunderstorms | **Too little data** for snow (level 1 or more on one day only), icy conditions (120 departures), heat and thunderstorms (never). Light frost occurs on 16 days (22,397 departures): 11.6 % late against 10.3 % without frost | The frost difference is small and not checked within the same day; nothing can be said about winter yet |

## The difference in rain is smaller than it looks

The 5 percentage points between rain (13.8 %) and no rain (9.0 %) mix two effects: rainy days differ from dry days
in many ways (the share of late departures of a whole day varies between 3.4 % and 21.4 %), and rain is not spread
evenly over the hours of the day. Query 17 compares rain and no rain **on the same day and in the same time band**:

| | Value |
|---|---|
| Comparable day and time band cells (at least 100 departures on both sides) | 61 on 29 days |
| Cells in which rain is worse than no rain | 38 of 61 |
| Average difference, weighted by the rain departures | **+1.2 percentage points** (query 17) |

So rain goes with somewhat more late departures even on the same day and in the same hour of the day, but the
effect is about one quarter of the first impression. We report the 1 percentage point as the more careful number
and the 5 points as the upper bound. The same check for wind is not done yet.

## What we know about the data quality

- **Rain gap in Lucerne:** the station LUZ has no rain value for 8 to 10 November 2026 (7, 0 and 17 of 24 hours).
  The run of 9 November fails validation by design; the run of 10 November rebuilds that day with the missing
  hours classified as unknown (NULL). About 6,000 stop events at the stops served by LUZ have no complete weather classification and
  are not in the aggregate (query 7).
- **Rolling weather windows:** rain and snow use the last 12 hours, so a day needs the day before it. A day built
  before its predecessor was loaded keeps short windows. This happened to 24 November (built on 27 November, before
  23 November was loaded): found by query 16, fixed by rebuilding the day (`python -m ingestion.transform_cloud
  --date 2026-11-24`); query 16 now returns no rows. The backfill from 9 October on ran in date order and is not
  affected. Rebuilding changed the first decimal of some figures, so the numbers above are the rebuilt ones.
- **Frost definition:** since 30 November 2026 frost and icy conditions use the air temperature at every station (D18);
  all days were rebuilt with it.
- **Closures:** the rule (30 percent and at least 20 cancelled stop events per line and day, D18) flags nine
  line days: S9 on 8 and 9 October, IRVAE on 24 and 25 October, IR70 and IR75 on 7 and 8 November, S41 on 17 November.
  They look like planned construction (weekends, repeated days), but we did not compare them with the SBB
  construction information.
- **Time of the data:** the first weeks of October are loaded from daily files, which the source offers for the
  last 50 days only. Earlier days would need the monthly archive (not built).

## What would make the findings stronger

1. The rest of the winter months, for snow, frost and icy conditions (a run over the year, with the archive and the yearly
   MeteoSwiss files, D13).
2. The same within-day check for wind and for every weather type.
3. The severity thresholds checked against the MeteoSwiss tables (D18): they are our own working values.
