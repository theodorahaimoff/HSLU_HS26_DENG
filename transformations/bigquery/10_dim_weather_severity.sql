-- Curated dimension: the weather classification, one row per weather type and severity level.
-- Grain: one weather type x one severity level (7 types x 4 levels, plus 'calm').
-- The dashboard uses it for legends and labels; the rules are the ones in 11_dim_weather_hour.sql.
-- KEEP IN SYNC: when a threshold changes in 11_dim_weather_hour.sql, change the text here too.
--
-- These are WORKING VALUES (D18). Only the rain level 3 (20 mm in 12 h, MeteoSwiss level 2 north of the
-- Alps, see docs/use_case.md) is taken from an official source; the others are our own scale and still
-- have to be checked against the MeteoSwiss threshold tables.

CREATE OR REPLACE TABLE `$project.$curated.dim_weather_severity`
OPTIONS (description = 'Weather classification. One row = one weather type x one severity level, with the rule in words. Working values (D18).')
AS
SELECT * FROM UNNEST(ARRAY<STRUCT<weather_type STRING, severity_level INT64, severity_label STRING, rule STRING>>[
    ('rain', 0, 'none',     'no liquid precipitation'),
    ('rain', 1, 'light',    'at least 0.1 mm in the hour, or at least 1 mm in 12 h (liquid precipitation only)'),
    ('rain', 2, 'moderate', 'at least 4 mm in the hour, or at least 10 mm in 12 h'),
    ('rain', 3, 'severe',   'at least 10 mm in the hour, or at least 20 mm in 12 h'),
    ('snow', 0, 'none',     'no snowfall'),
    ('snow', 1, 'light',    'precipitation at 1 degC or colder, at least 0.1 mm water equivalent in the hour'),
    ('snow', 2, 'moderate', 'snowfall of at least 0.5 mm water equivalent in the hour, or at least 3 mm in 12 h'),
    ('snow', 3, 'severe',   'snowfall of at least 2 mm water equivalent in the hour, or at least 10 mm in 12 h'),
    ('wind', 0, 'none',     'gust peak below 40 km/h'),
    ('wind', 1, 'light',    'gust peak of at least 40 km/h'),
    ('wind', 2, 'moderate', 'gust peak of at least 60 km/h'),
    ('wind', 3, 'severe',   'gust peak of at least 80 km/h'),
    ('heat', 0, 'none',     'hourly maximum air temperature below 25 degC'),
    ('heat', 1, 'light',    'hourly maximum air temperature of at least 25 degC'),
    ('heat', 2, 'moderate', 'hourly maximum air temperature of at least 30 degC'),
    ('heat', 3, 'severe',   'hourly maximum air temperature of at least 33 degC'),
    ('frost', 0, 'none',     'minimum temperature of 0 degC or warmer (5 cm above grass where measured, else air)'),
    ('frost', 1, 'light',    'minimum temperature below 0 degC'),
    ('frost', 2, 'moderate', 'minimum temperature of -5 degC or colder'),
    ('frost', 3, 'severe',   'minimum temperature of -10 degC or colder'),
    ('thunderstorm', 0, 'none',     'proxy: not met (no lightning or hail data)'),
    ('thunderstorm', 1, 'light',    'proxy: at least 5 mm rain in the hour and gusts of at least 40 km/h'),
    ('thunderstorm', 2, 'moderate', 'proxy: at least 10 mm rain in the hour and gusts of at least 50 km/h'),
    ('thunderstorm', 3, 'severe',   'proxy: at least 30 mm rain in the hour, or at least 10 mm and gusts of at least 80 km/h'),
    ('icy', 0, 'none',     'proxy: not met'),
    ('icy', 1, 'light',    'proxy: at least 0.1 mm precipitation in the last 3 h, not snowing now, minimum temperature at or below 0 degC'),
    ('icy', 2, 'moderate', 'proxy: as light, with at least 1 mm precipitation in the last 3 h'),
    ('icy', 3, 'severe',   'proxy: as light, with at least 3 mm precipitation in the last 3 h'),
    ('calm', 0, 'calm',     'baseline: all seven types are at level 0')
]);
