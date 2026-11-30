-- Curated dimension: the weather of one station in one hour, with a severity level per weather type.
-- Grain: one SwissMetNet station x one hour (UTC, end of the hour, as in the source).
-- Partitioned by Swiss calendar day, clustered by station. One run replaces one day.
--
-- RANGE BETWEEN 39600 / 7200 = 11 h / 2 h in seconds: the hour itself plus 11 (or 2) before it.
-- Parameter @day = the calendar day to (re)build. The window functions look back up to 12 hours, so
-- the previous day is read too; at the very first loaded day the windows are shorter, which
-- window_hours_12h shows (12 = complete).
--
-- Severity levels: 0 none, 1 light, 2 moderate, 3 severe; NULL when the measurement is missing,
-- so an unknown hour is never counted as calm. The rules are WORKING VALUES (D18); their wording is in
-- 10_dim_weather_severity.sql. KEEP IN SYNC.
-- - Rain and snow are separated by temperature: precipitation at 1 degC or colder counts as snow.
-- - Rain and snow look at the hour and at the total of the last 12 h (official rain levels are
--   12 h / 24 h totals, see docs/use_case.md). RANGE with seconds keeps the window correct when an
--   hour is missing.
-- - Thunderstorm and icy conditions are proxies: the stations measure no lightning, hail or road state.
-- - Frost and icy conditions use the hourly minimum AIR temperature at every station. The temperature 5 cm
--   above grass is only measured at LUZ and is colder at night, so using it there alone would give the
--   stops of LUZ more frost hours than the others. It stays in the table as grass_temperature_min_c (D18).

CREATE TEMP TABLE new_day AS
WITH hourly AS (
    SELECT
        w.station,
        w.observed_at,
        w.operating_day,
        DATETIME(TIMESTAMP_SUB(w.observed_at, INTERVAL 1 HOUR), 'Europe/Zurich') AS hour_start_local,
        w.rre150h0                                   AS precipitation_mm,
        w.tre200h0                                   AS temperature_c,
        w.tre200hn                                   AS temperature_min_c,
        w.tre200hx                                   AS temperature_max_c,
        w.tre005hn                                   AS grass_temperature_min_c,
        w.fu3010h1                                   AS gust_max_kmh,
        w.htoauths                                   AS snow_depth_cm,
        w.tre200hn                                   AS frost_temperature_c,
        COALESCE(w.rre150h0 > 0 AND w.tre200h0 <= 1.0, FALSE) AS is_snowing,
        UNIX_SECONDS(w.observed_at)                  AS observed_unix
    FROM `$project.$raw.weather_hourly` AS w
    WHERE w.operating_day BETWEEN DATE_SUB(@day, INTERVAL 1 DAY) AND @day
),
separated AS (
    SELECT
        hourly.*,
        IF(is_snowing, 0, precipitation_mm) AS rain_mm,
        IF(is_snowing, precipitation_mm, 0) AS snow_mm
    FROM hourly
),
rolling AS (
    SELECT
        separated.*,
        SUM(rain_mm) OVER last_12h          AS rain_12h_mm,
        SUM(snow_mm) OVER last_12h          AS snow_12h_mm,
        COUNT(*) OVER last_12h              AS window_hours_12h,
        SUM(precipitation_mm) OVER last_3h  AS precipitation_3h_mm
    FROM separated
    WINDOW last_12h AS (PARTITION BY station ORDER BY observed_unix RANGE BETWEEN 39600 PRECEDING AND CURRENT ROW),
           last_3h  AS (PARTITION BY station ORDER BY observed_unix RANGE BETWEEN 7200 PRECEDING AND CURRENT ROW)
),
classified AS (
    SELECT
        rolling.*,
        CASE WHEN precipitation_mm IS NULL THEN NULL
             WHEN rain_mm >= 10 OR rain_12h_mm >= 20 THEN 3
             WHEN rain_mm >= 4  OR rain_12h_mm >= 10 THEN 2
             WHEN rain_mm >= 0.1 OR rain_12h_mm >= 1 THEN 1
             ELSE 0 END AS rain_severity,
        CASE WHEN precipitation_mm IS NULL OR temperature_c IS NULL THEN NULL
             WHEN snow_mm >= 2 OR snow_12h_mm >= 10 THEN 3
             WHEN snow_mm >= 0.5 OR snow_12h_mm >= 3 THEN 2
             WHEN snow_mm >= 0.1 THEN 1
             ELSE 0 END AS snow_severity,
        CASE WHEN gust_max_kmh IS NULL THEN NULL
             WHEN gust_max_kmh >= 80 THEN 3
             WHEN gust_max_kmh >= 60 THEN 2
             WHEN gust_max_kmh >= 40 THEN 1
             ELSE 0 END AS wind_severity,
        CASE WHEN temperature_max_c IS NULL THEN NULL
             WHEN temperature_max_c >= 33 THEN 3
             WHEN temperature_max_c >= 30 THEN 2
             WHEN temperature_max_c >= 25 THEN 1
             ELSE 0 END AS heat_severity,
        CASE WHEN frost_temperature_c IS NULL THEN NULL
             WHEN frost_temperature_c <= -10 THEN 3
             WHEN frost_temperature_c <= -5 THEN 2
             WHEN frost_temperature_c < 0 THEN 1
             ELSE 0 END AS frost_severity,
        CASE WHEN precipitation_mm IS NULL OR gust_max_kmh IS NULL THEN NULL
             WHEN rain_mm >= 30 OR (rain_mm >= 10 AND gust_max_kmh >= 80) THEN 3
             WHEN rain_mm >= 10 AND gust_max_kmh >= 50 THEN 2
             WHEN rain_mm >= 5 AND gust_max_kmh >= 40 THEN 1
             ELSE 0 END AS thunderstorm_severity,
        CASE WHEN precipitation_mm IS NULL OR frost_temperature_c IS NULL THEN NULL
             WHEN is_snowing OR frost_temperature_c > 0 THEN 0
             WHEN precipitation_3h_mm >= 3 THEN 3
             WHEN precipitation_3h_mm >= 1 THEN 2
             WHEN precipitation_3h_mm >= 0.1 THEN 1
             ELSE 0 END AS icy_severity
    FROM rolling
)
SELECT
    station, observed_at, operating_day, hour_start_local,
    precipitation_mm, temperature_c, temperature_min_c, temperature_max_c,
    grass_temperature_min_c, gust_max_kmh, snow_depth_cm,
    frost_temperature_c, is_snowing,
    rain_12h_mm, snow_12h_mm, precipitation_3h_mm, window_hours_12h,
    rain_severity, snow_severity, wind_severity, heat_severity,
    frost_severity, thunderstorm_severity, icy_severity,
    -- calm = every type at level 0. NULL if any type is unknown (the sum is NULL then).
    (rain_severity + snow_severity + wind_severity + heat_severity
        + frost_severity + thunderstorm_severity + icy_severity) = 0 AS is_calm,
    CURRENT_TIMESTAMP() AS built_at
FROM classified
WHERE operating_day = @day;

-- Created from the query itself, so the columns are defined in one place only. Empty on the first run.
CREATE TABLE IF NOT EXISTS `$project.$curated.dim_weather_hour`
PARTITION BY operating_day
CLUSTER BY station
OPTIONS (description = 'One row = one SwissMetNet station x one hour (UTC, end of the hour), with measurements and a severity level (0-3) per weather type. Partition = Swiss calendar day. Working classification (D18).')
AS SELECT * FROM new_day WHERE FALSE;

-- Replace the day in one transaction: a failure leaves the previous version.
BEGIN TRANSACTION;
DELETE FROM `$project.$curated.dim_weather_hour` WHERE operating_day = @day;
INSERT INTO `$project.$curated.dim_weather_hour` SELECT * FROM new_day;
COMMIT TRANSACTION;
