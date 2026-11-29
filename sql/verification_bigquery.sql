-- Verification queries for the cloud pipeline (BigQuery). Run them one by one in the BigQuery console
-- (SQL workspace, location europe-west6) after the pipeline has loaded at least two days.
-- Replace "your-gcp-project-id" with your project ID first (Find and replace). Each query says what to
-- expect. The datasets are rail_weather_raw (raw), rail_weather_staging (views) and rail_weather (curated).
-- The local PostgreSQL equivalents are in sql/verification.sql.

-- 1. Rows per operating day, raw against curated. Expect equal numbers on every row of one day,
--    about 5,000-5,500 stop events and 120 weather rows (5 stations x 24 hours; 115 or 125 when the clocks change).
SELECT r.operating_day,
       r.raw_stop_events,
       f.fact_stop_events,
       r.raw_stop_events = f.fact_stop_events AS equal,
       w.weather_rows
FROM (SELECT operating_day, COUNT(*) AS raw_stop_events
      FROM `your-gcp-project-id.rail_weather_raw.stop_events` GROUP BY operating_day) AS r
JOIN (SELECT operating_day, COUNT(*) AS fact_stop_events
      FROM `your-gcp-project-id.rail_weather.fact_stop_event` GROUP BY operating_day) AS f USING (operating_day)
LEFT JOIN (SELECT operating_day, COUNT(*) AS weather_rows
           FROM `your-gcp-project-id.rail_weather_raw.weather_hourly` GROUP BY operating_day) AS w USING (operating_day)
ORDER BY r.operating_day;

-- 2. No duplicate stop events. Expect no rows. BigQuery has no primary keys, so this is the key check:
--    (operating day, journey, stop) must be unique.
SELECT operating_day, fahrt_bezeichner, bpuic, COUNT(*) AS copies
FROM `your-gcp-project-id.rail_weather_raw.stop_events`
GROUP BY operating_day, fahrt_bezeichner, bpuic
HAVING COUNT(*) > 1;

-- 3. No duplicate weather hours. Expect no rows: (station, hour) must be unique.
SELECT station, observed_at, COUNT(*) AS copies
FROM `your-gcp-project-id.rail_weather_raw.weather_hourly`
GROUP BY station, observed_at
HAVING COUNT(*) > 1;

-- 4. Partitioning and clustering as designed. Expect: fact_stop_event, dim_weather_hour, raw.stop_events and
--    raw.weather_hourly partitioned by operating_day; clustering columns in the order shown.
SELECT table_name, column_name, is_partitioning_column, clustering_ordinal_position
FROM `your-gcp-project-id.rail_weather.INFORMATION_SCHEMA.COLUMNS`
WHERE is_partitioning_column = 'YES' OR clustering_ordinal_position IS NOT NULL
UNION ALL
SELECT table_name, column_name, is_partitioning_column, clustering_ordinal_position
FROM `your-gcp-project-id.rail_weather_raw.INFORMATION_SCHEMA.COLUMNS`
WHERE is_partitioning_column = 'YES' OR clustering_ordinal_position IS NOT NULL
ORDER BY table_name, clustering_ordinal_position;

-- 5. One partition per loaded day. Expect one row per day and table, total_rows equal to query 1.
SELECT table_name, partition_id, total_rows
FROM `your-gcp-project-id.rail_weather.INFORMATION_SCHEMA.PARTITIONS`
WHERE table_name IN ('fact_stop_event', 'dim_weather_hour') AND partition_id <> '__NULL__'
ORDER BY table_name, partition_id;

-- 6. Delays per day (measured times of trains that ran). Expect a median arrival delay of about 0-1 minute
--    and a share of late (3 minutes or more) between a few and about 20 percent; departures run later than arrivals.
SELECT operating_day,
       COUNTIF(departure_delay_min IS NOT NULL)                                                AS measured_departures,
       ROUND(100 * COUNTIF(is_late_departure) / COUNTIF(departure_delay_min IS NOT NULL), 1)   AS pct_late_departures,
       ROUND(100 * COUNTIF(is_late_arrival) / COUNTIF(arrival_delay_min IS NOT NULL), 1)       AS pct_late_arrivals,
       APPROX_QUANTILES(arrival_delay_min, 100)[OFFSET(50)]                                    AS median_arrival_delay_min
FROM `your-gcp-project-id.rail_weather.fact_stop_event`
GROUP BY operating_day
ORDER BY operating_day;

-- 7. Stop events without a weather classification (is_calm is NULL when a weather type is unknown). Expect two
--    kinds of rows: trains after midnight (calendar day = operating day + 1) of the LAST loaded day (about 200),
--    and the days with a weather gap: LUZ rain on 8 to 10 Nov 2026 (about 6,000 stop events at the stops served
--    by LUZ, left out of the aggregate on purpose).
SELECT operating_day,
       DATE(event_scheduled_local) AS calendar_day,
       COUNT(*)                    AS stop_events
FROM `your-gcp-project-id.rail_weather.fact_stop_event`
WHERE is_calm IS NULL
GROUP BY operating_day, calendar_day
ORDER BY operating_day;

-- 8. Planned line closures that were flagged (left out of the weather comparison). Expect few rows: a line
--    with at least 20 and at least 30 percent cancelled stop events (8 Oct 2026: S9, 496 of 1,084).
SELECT operating_day, line, COUNT(*) AS stop_events, COUNTIF(is_cancelled) AS cancelled
FROM `your-gcp-project-id.rail_weather.fact_stop_event`
WHERE is_line_closure
GROUP BY operating_day, line
ORDER BY operating_day, line;

-- 9. The weather classification per station and day: hours per severity level of rain. Expect 24 hours per
--    station and day and plausible levels (level 3 only after heavy rain; compare with the rain total of query 10).
SELECT operating_day, station,
       COUNT(*)                         AS hours,
       COUNTIF(rain_severity = 0)       AS rain_none,
       COUNTIF(rain_severity = 1)       AS rain_light,
       COUNTIF(rain_severity = 2)       AS rain_moderate,
       COUNTIF(rain_severity = 3)       AS rain_severe,
       COUNTIF(snow_severity > 0)       AS snow_hours,
       COUNTIF(frost_severity > 0)      AS frost_hours
FROM `your-gcp-project-id.rail_weather.dim_weather_hour`
GROUP BY operating_day, station
ORDER BY operating_day, station;

-- 10. Raw weather per station and day, to compare with query 9. Expect similar values at neighbouring stations.
SELECT operating_day, station,
       ROUND(SUM(rre150h0), 1) AS rain_mm,
       MIN(tre200hn)           AS min_temp_c,
       MAX(tre200hx)           AS max_temp_c,
       MAX(fu3010h1)           AS max_gust_kmh
FROM `your-gcp-project-id.rail_weather_raw.weather_hourly`
GROUP BY operating_day, station
ORDER BY operating_day, station;

-- 11. Question 1 (use_case.md): how likely is a late train (3 minutes or more) per weather type and severity,
--     next to the calm baseline? Read late / measured with the counts: with a few days of data the high
--     levels rest on few observations and prove nothing. Closures are already excluded.
SELECT weather_type, severity_level,
       SUM(departures_measured)                                    AS measured_departures,
       ROUND(100 * SAFE_DIVIDE(SUM(departures_late), SUM(departures_measured)), 1)  AS pct_late_departures,
       SUM(arrivals_measured)                                      AS measured_arrivals,
       ROUND(100 * SAFE_DIVIDE(SUM(arrivals_late), SUM(arrivals_measured)), 1)      AS pct_late_arrivals
FROM `your-gcp-project-id.rail_weather.agg_weather_punctuality`
GROUP BY weather_type, severity_level
ORDER BY weather_type, severity_level;

-- 12. Question 3: from which severity do cancellations rise? Share of cancelled stop events per type and level.
SELECT weather_type, severity_level,
       SUM(stop_events)                                  AS stop_events,
       SUM(cancelled)                                    AS cancelled,
       ROUND(100 * SAFE_DIVIDE(SUM(cancelled), SUM(stop_events)), 2) AS pct_cancelled
FROM `your-gcp-project-id.rail_weather.agg_weather_punctuality`
GROUP BY weather_type, severity_level
ORDER BY weather_type, severity_level;

-- 13. Question 4: the stops with the highest share of late departures in rain (level 1 or more), at least 100 measured
--     departures. Joined with dim_station for the weather station that serves the stop.
SELECT a.stop_number, s.stop_name, s.weather_station,
       SUM(a.departures_measured) AS measured_departures,
       ROUND(100 * SAFE_DIVIDE(SUM(a.departures_late), SUM(a.departures_measured)), 1) AS pct_late_departures
FROM `your-gcp-project-id.rail_weather.agg_weather_punctuality` AS a
JOIN `your-gcp-project-id.rail_weather.dim_station` AS s USING (stop_number)
WHERE a.weather_type = 'rain' AND a.severity_level >= 1
GROUP BY a.stop_number, s.stop_name, s.weather_station
HAVING SUM(a.departures_measured) >= 100
ORDER BY pct_late_departures DESC
LIMIT 10;

-- 14. Question 5: does the effect differ by time of day? Late departures per time band, calm against rain.
SELECT time_band,
       weather_type, severity_level,
       SUM(departures_measured) AS measured_departures,
       ROUND(100 * SAFE_DIVIDE(SUM(departures_late), SUM(departures_measured)), 1) AS pct_late_departures
FROM `your-gcp-project-id.rail_weather.agg_weather_punctuality`
WHERE (weather_type = 'calm') OR (weather_type = 'rain' AND severity_level >= 1)
GROUP BY time_band, weather_type, severity_level
ORDER BY time_band, weather_type, severity_level;

-- 15. Cost guard. A query on the fact table with a filter on the partition column reads one day only:
--     check "Bytes processed" in the console before running it (or use the dry-run). Expect well under 10 MB.
SELECT stop_number, line, COUNT(*) AS stop_events
FROM `your-gcp-project-id.rail_weather.fact_stop_event`
WHERE operating_day = '2026-11-25'
GROUP BY stop_number, line
ORDER BY stop_events DESC
LIMIT 10;

-- 16. Rolling weather windows are complete. Expect no rows. The rain/snow levels use the last 12 hours, so the
--     first hours of a day need the day before. A day built before the previous day was loaded (e.g. a backfill
--     run out of order) keeps short windows until it is rebuilt. Days whose previous day was never loaded are
--     left out: their short windows are expected (shown in window_hours_12h).
SELECT w.operating_day, w.station, COUNTIF(w.window_hours_12h < 12) AS hours_with_short_window
FROM `your-gcp-project-id.rail_weather.dim_weather_hour` AS w
WHERE DATE_SUB(w.operating_day, INTERVAL 1 DAY) IN (
    SELECT DISTINCT operating_day FROM `your-gcp-project-id.rail_weather.dim_weather_hour`)
GROUP BY w.operating_day, w.station
HAVING COUNTIF(w.window_hours_12h < 12) > 0
ORDER BY w.operating_day, w.station;

-- 17. Robustness of query 11 for rain: compare rain (level 1 or more) with no rain on the SAME day and in the SAME
--     time band (cells with at least 100 measured departures on both sides, closures and unknown weather left
--     out). The naive difference of query 11 mixes in the effect of rainy days and busy hours; this one removes
--     both. Expect a smaller difference than query 11 (about 1 percentage point instead of 5).
WITH base AS (
  SELECT operating_day, time_band, IF(rain_severity >= 1, 1, 0) AS rain,
         COUNT(*) AS n, COUNTIF(is_late_departure) AS late
  FROM `your-gcp-project-id.rail_weather.fact_stop_event`
  WHERE departure_delay_min IS NOT NULL AND NOT is_line_closure AND rain_severity IS NOT NULL
  GROUP BY operating_day, time_band, rain),
pair AS (
  SELECT r.operating_day, r.time_band, r.n AS rain_n, r.late AS rain_late, d.n AS dry_n, d.late AS dry_late
  FROM base AS r JOIN base AS d USING (operating_day, time_band)
  WHERE r.rain = 1 AND d.rain = 0 AND r.n >= 100 AND d.n >= 100)
SELECT COUNT(*)                                                       AS cells,
       COUNTIF(rain_late / rain_n > dry_late / dry_n)                 AS cells_rain_worse,
       COUNT(DISTINCT operating_day)                                  AS days,
       ROUND(100 * SUM(rain_n * (rain_late / rain_n - dry_late / dry_n)) / SUM(rain_n), 2) AS avg_difference_pp
FROM pair;
