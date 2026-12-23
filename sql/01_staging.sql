-- Staging: typed views over the processed files. One rule lives here and nowhere else:
-- what counts as a real PM2.5 hour.
CREATE SCHEMA IF NOT EXISTS staging;

CREATE OR REPLACE TABLE staging.pm25_hourly AS
SELECT
    hour_start_utc,
    timezone('Asia/Karachi', hour_start_utc)                                 AS hour_local,
    value_ugm3,
    source,
    flag,
    value_ugm3 IS NOT NULL AND NOT regexp_matches(flag, 'negative|impossible') AS is_real_hour
FROM read_parquet('data/processed/pm25_8634_hourly.parquet');

CREATE OR REPLACE TABLE staging.weather_hourly AS
SELECT *, timezone('Asia/Karachi', hour_start_utc) AS hour_local
FROM read_parquet('data/processed/weather_opis_hourly.parquet');

CREATE OR REPLACE TABLE staging.gfs_day1_hourly AS
SELECT *, timezone('Asia/Karachi', hour_start_utc) AS hour_local
FROM read_parquet('data/processed/gfs_day1_hourly.parquet');
