-- Every UTC hour of weather appears once.
SELECT hour_start_utc, count(*) AS n FROM core.fct_weather_hourly GROUP BY 1 HAVING n > 1;
