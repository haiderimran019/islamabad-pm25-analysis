-- Bands cover every value exactly once.
SELECT day, count(*) AS n FROM mart.daily_air WHERE is_good_day GROUP BY day HAVING n <> 1 OR count(band) <> 1;
