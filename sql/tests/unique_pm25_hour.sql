-- Every UTC hour appears once.
SELECT hour_start_utc, count(*) AS n FROM core.fct_pm25_hourly GROUP BY 1 HAVING n > 1;
