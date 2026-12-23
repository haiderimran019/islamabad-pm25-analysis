-- Real hours are between 0 and 1000 µg/m³.
SELECT * FROM core.fct_pm25_hourly WHERE is_real_hour AND (pm25 IS NULL OR pm25 < 0 OR pm25 > 1000);
