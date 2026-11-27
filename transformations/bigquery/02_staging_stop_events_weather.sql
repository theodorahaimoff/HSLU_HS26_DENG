-- Staging: every stop event with the weather of its station in the hour of the train.
-- Grain: one journey at one stop on one operating day, the same rows as staging.stop_events.
-- BigQuery version of transformations/02_staging_stop_events_weather.sql (D15).
--
-- Which time: the SCHEDULED time of the stop event (departure, or arrival at the terminus). It exists
-- for every row, including cancelled trains, which have no actual time.
--
-- Which hour: MeteoSwiss timestamps are UTC and mark the END of the hour. A train at 07:40 Swiss time
-- falls in the hour 07:00-08:00, which MeteoSwiss labels with its end. So: start of the local hour,
-- read in the Swiss time zone, plus one hour, as a UTC timestamp.
--
-- LEFT JOIN: (station, hour) is unique in raw.weather_hourly (checked by validate_cloud.py), so each
-- stop event matches at most one weather row and no row is lost or duplicated. Weather is NULL when
-- that hour isn't loaded, e.g. a train after midnight whose calendar day hasn't been loaded yet.

CREATE OR REPLACE VIEW `$project.$staging.stop_events_weather` AS
WITH events AS (
    SELECT
        e.*,
        COALESCE(e.departure_scheduled_local, e.arrival_scheduled_local) AS event_scheduled_local
    FROM `$project.$staging.stop_events` AS e
),
hours AS (
    SELECT
        events.*,
        TIMESTAMP_ADD(TIMESTAMP(DATETIME_TRUNC(event_scheduled_local, HOUR), 'Europe/Zurich'),
                      INTERVAL 1 HOUR) AS weather_hour_end_utc
    FROM events
)
SELECT
    h.*,
    w.rre150h0                                     AS precipitation_mm,
    w.tre200h0                                     AS temperature_c,
    w.tre200hn                                     AS temperature_min_c,
    w.tre200hx                                     AS temperature_max_c,
    w.tre005hn                                     AS grass_temperature_min_c,  -- LUZ only
    w.fu3010h1                                     AS gust_max_kmh,
    w.htoauths                                     AS snow_depth_cm             -- not at EGO, MOA
FROM hours AS h
LEFT JOIN `$project.$raw.weather_hourly` AS w
       ON w.station = h.weather_station
      AND w.observed_at = h.weather_hour_end_utc;
