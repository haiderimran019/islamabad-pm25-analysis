-- dim_date has no gaps, so lag/lead in the feature table really mean yesterday/tomorrow.
SELECT day FROM (SELECT day, lag(day) OVER (ORDER BY day) AS prev FROM core.dim_date)
WHERE prev IS NOT NULL AND day - prev <> 1;
