-- Core: a small star schema. Facts are hourly; every fact joins to dim_date by local day.
CREATE SCHEMA IF NOT EXISTS core;

CREATE OR REPLACE TABLE core.dim_date AS
SELECT
    CAST(d AS DATE)                                   AS day,
    year(d)                                           AS year,
    month(d)                                          AS month,
    strftime(d, '%b')                                 AS month_name,
    isodow(d)                                         AS iso_weekday,
    dayofyear(d)                                      AS day_of_year,
    month(d) IN (11, 12, 1, 2)                        AS is_winter,
    -- Nov-Dec belong to the winter that starts that year, Jan-Feb to the one before.
    CASE WHEN month(d) >= 11 THEN year(d)
         WHEN month(d) <= 2  THEN year(d) - 1 END     AS winter_start_year
FROM generate_series(
        (SELECT date_trunc('day', min(hour_local)) FROM staging.pm25_hourly),
        (SELECT date_trunc('day', max(hour_local)) FROM staging.pm25_hourly) + INTERVAL 1 DAY,
        INTERVAL 1 DAY) AS t(d);

CREATE OR REPLACE TABLE core.dim_band AS
SELECT * FROM (VALUES
    (1, '≤35',      0.0,  35.0),
    (2, '35–75',   35.0,  75.0),
    (3, '75–150',  75.0, 150.0),
    (4, '>150',   150.0, 'infinity'::DOUBLE)
) AS t(band_id, band, lower_exclusive, upper_inclusive);

CREATE OR REPLACE TABLE core.fct_pm25_hourly AS
SELECT hour_start_utc, CAST(hour_local AS DATE) AS day, hour(hour_local) AS hour,
       source, flag, is_real_hour, CASE WHEN is_real_hour THEN value_ugm3 END AS pm25
FROM staging.pm25_hourly;

CREATE OR REPLACE TABLE core.fct_weather_hourly AS
SELECT hour_start_utc, CAST(hour_local AS DATE) AS day, hour(hour_local) AS hour,
       temp_c, dewpoint_c, rh_pct, wind_ms, visibility_km, fog, haze_smoke, rain, n_reports
FROM staging.weather_hourly;
