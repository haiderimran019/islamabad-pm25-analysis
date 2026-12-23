-- No PM2.5 hour falls outside dim_date.
SELECT f.* FROM core.fct_pm25_hourly f ANTI JOIN core.dim_date d USING (day);
