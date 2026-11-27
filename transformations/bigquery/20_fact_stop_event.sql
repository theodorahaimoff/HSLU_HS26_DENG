-- Curated fact: one row per stop event, with delay flags, time bands and the weather of its hour.
-- Grain: one journey at one stop on one operating day (same rows as raw.stop_events, D7, D10).
-- Partitioned by operating day, clustered by stop and line (the filters of the dashboard).
-- One run replaces one operating day.
--
-- Parameter @day = the operating day to (re)build. The daily run builds day-1 as well, because the
-- trains after midnight of day-1 get the weather of the calendar day that was loaded just now.
--
-- Decisions made here, each changeable in one place:
-- - delay_threshold_min: a train is "late" from 3 minutes (the Swiss punctuality definition; D18).
-- - Planned closures: a line with many cancelled stop events on a day (at least 30 % of its stop events
--   and at least 20 cancelled) is flagged is_line_closure and left out of the weather comparison. The
--   rows stay. Checked on 8 Oct 2026, the S9 closure: 496 of 1,084 stop events (46 %) cancelled, while
--   the busiest normal line had 7 % (RE7, 21 of 288). A rule of "nearly all trips" (90 %) would have
--   missed it, because a closure usually covers only part of a line's day (D18).
-- - day_type: weekday or weekend by the operating day. Public holidays are not considered.
-- - time_band: from the hour of the scheduled time.
-- Late flags are NULL when no delay was measured (cancelled, forecast only, no scheduled time), so a
-- missing value is never counted as punctual.

DECLARE delay_threshold_min FLOAT64 DEFAULT 3.0;
DECLARE closure_min_share FLOAT64 DEFAULT 0.3;
DECLARE closure_min_cancelled INT64 DEFAULT 20;

CREATE TEMP TABLE new_day AS
WITH events AS (
    SELECT
        s.*,
        EXTRACT(HOUR FROM s.event_scheduled_local) AS hour_of_day,
        COUNTIF(s.is_cancelled) OVER (PARTITION BY s.operating_day, s.line) AS line_cancelled,
        COUNT(*) OVER (PARTITION BY s.operating_day, s.line)               AS line_events
    FROM `$project.$staging.stop_events_weather` AS s
    WHERE s.operating_day = @day
)
SELECT
    e.operating_day,
    e.journey_id,
    e.stop_number,
    e.stop_name,
    e.weather_station,
    e.operator,
    e.line,
    e.train_category,
    e.is_cancelled,
    e.is_extra_trip,
    e.stop_role,
    e.arrival_scheduled_local,
    e.arrival_actual_local,
    e.departure_scheduled_local,
    e.departure_actual_local,
    e.arrival_basis,
    e.departure_basis,
    e.arrival_delay_min,
    e.departure_delay_min,
    e.arrival_delay_min >= delay_threshold_min   AS is_late_arrival,
    e.departure_delay_min >= delay_threshold_min AS is_late_departure,
    e.event_scheduled_local,
    e.hour_of_day,
    IF(EXTRACT(DAYOFWEEK FROM e.operating_day) IN (1, 7), 'weekend', 'weekday') AS day_type,
    CASE
        WHEN e.hour_of_day IS NULL THEN NULL
        WHEN e.hour_of_day < 5 OR e.hour_of_day >= 22 THEN 'night'
        WHEN e.hour_of_day < 6  THEN 'early_morning'
        WHEN e.hour_of_day < 9  THEN 'morning_peak'
        WHEN e.hour_of_day < 16 THEN 'midday'
        WHEN e.hour_of_day < 19 THEN 'evening_peak'
        ELSE 'evening'
    END AS time_band,
    e.line_cancelled >= closure_min_cancelled
        AND SAFE_DIVIDE(e.line_cancelled, e.line_events) >= closure_min_share AS is_line_closure,
    e.weather_hour_end_utc,
    e.precipitation_mm,
    e.temperature_c,
    e.temperature_min_c,
    e.temperature_max_c,
    e.grass_temperature_min_c,
    e.gust_max_kmh,
    e.snow_depth_cm,
    w.rain_severity,
    w.snow_severity,
    w.wind_severity,
    w.heat_severity,
    w.frost_severity,
    w.thunderstorm_severity,
    w.icy_severity,
    w.is_calm,
    CURRENT_TIMESTAMP() AS built_at
FROM events AS e
LEFT JOIN `$project.$curated.dim_weather_hour` AS w
       ON w.station = e.weather_station
      AND w.observed_at = e.weather_hour_end_utc
      -- partition filter: the hour is on the operating day or, after midnight, on the next day
      AND w.operating_day BETWEEN @day AND DATE_ADD(@day, INTERVAL 1 DAY);

CREATE TABLE IF NOT EXISTS `$project.$curated.fact_stop_event`
PARTITION BY operating_day
CLUSTER BY stop_number, line
OPTIONS (description = "One row = one stop event (operating day x journey x stop): delays, late flags, stop role, time band and the weather of the scheduled hour at the stop's weather station. Partition = operating day.")
AS SELECT * FROM new_day WHERE FALSE;

BEGIN TRANSACTION;
DELETE FROM `$project.$curated.fact_stop_event` WHERE operating_day = @day;
INSERT INTO `$project.$curated.fact_stop_event` SELECT * FROM new_day;
COMMIT TRANSACTION;
