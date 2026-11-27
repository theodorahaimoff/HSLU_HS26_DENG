-- Curated dimension: the stops and their weather station.
-- Grain: one of the 51 rail stops in the canton of Lucerne. Full snapshot of raw.stops, rebuilt on every run.
-- Together with fact_stop_event.stop_number / weather_station it is the stop-to-weather-station mapping (D4).

CREATE OR REPLACE TABLE `$project.$curated.dim_station`
CLUSTER BY stop_number
OPTIONS (description = 'One row = one rail stop in the canton of Lucerne, with coordinates, altitude and its assigned SwissMetNet station (distance, altitude difference).')
AS
SELECT
    number                AS stop_number,
    sloid,
    name                  AS stop_name,
    canton,
    wgs84_lat,
    wgs84_lon,
    height_m,
    weather_station,
    station_distance_km,
    station_height_diff_m
FROM `$project.$raw.stops`;
