-- Curated aggregate: punctuality and cancellations per weather condition. This answers the analytical
-- questions of docs/use_case.md directly and feeds the dashboard.
-- Grain: one weather type x one severity level x one stop x one line x day type x time band.
-- Rebuilt completely from fact_stop_event on every run (it is small and derived, so a rebuild is the
-- simplest way to stay correct). Clustered by weather type and stop, the dashboard's two filters.
--
-- A stop event appears once for each weather type (with the severity of that type in its hour) and,
-- when every type is at level 0, once more under 'calm' = the baseline to compare with.
-- Left out: planned line closures (is_line_closure) and events without weather (severity NULL).
-- Rates are not stored, only counts, so they can be added up over any selection: rate = late / measured.
-- The quantiles are APPROX_QUANTILES (exact for small groups); NULL when nothing was measured.

CREATE OR REPLACE TABLE `$project.$curated.agg_weather_punctuality`
CLUSTER BY weather_type, stop_number
OPTIONS (description = 'One row = weather type x severity level x stop x line x day type x time band, with counts of stop events, cancellations and late arrivals/departures. Closures and events without weather excluded.')
AS
WITH conditions AS (
    SELECT
        f.*,
        c.weather_type,
        c.severity_level
    FROM `$project.$curated.fact_stop_event` AS f
    CROSS JOIN UNNEST([
        STRUCT('rain' AS weather_type, f.rain_severity AS severity_level),
        STRUCT('snow', f.snow_severity),
        STRUCT('wind', f.wind_severity),
        STRUCT('heat', f.heat_severity),
        STRUCT('frost', f.frost_severity),
        STRUCT('thunderstorm', f.thunderstorm_severity),
        STRUCT('icy', f.icy_severity),
        STRUCT('calm', IF(f.is_calm, 0, NULL))
    ]) AS c
    WHERE NOT f.is_line_closure
      AND c.severity_level IS NOT NULL
)
SELECT
    weather_type,
    severity_level,
    stop_number,
    ANY_VALUE(stop_name)                                  AS stop_name,
    line,
    day_type,
    time_band,
    COUNT(*)                                              AS stop_events,
    COUNTIF(is_cancelled)                                 AS cancelled,
    COUNTIF(departure_delay_min IS NOT NULL)              AS departures_measured,
    COUNTIF(is_late_departure)                            AS departures_late,
    COUNTIF(arrival_delay_min IS NOT NULL)                AS arrivals_measured,
    COUNTIF(is_late_arrival)                              AS arrivals_late,
    APPROX_QUANTILES(departure_delay_min, 100)[SAFE_OFFSET(50)] AS departure_delay_median_min,
    APPROX_QUANTILES(departure_delay_min, 100)[SAFE_OFFSET(90)] AS departure_delay_p90_min,
    APPROX_QUANTILES(arrival_delay_min, 100)[SAFE_OFFSET(50)]   AS arrival_delay_median_min,
    APPROX_QUANTILES(arrival_delay_min, 100)[SAFE_OFFSET(90)]   AS arrival_delay_p90_min,
    CURRENT_TIMESTAMP()                                   AS built_at
FROM conditions
GROUP BY weather_type, severity_level, stop_number, line, day_type, time_band;
