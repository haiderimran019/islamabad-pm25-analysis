-- Marts: what the analysis, the models and the dashboard read.
CREATE SCHEMA IF NOT EXISTS mart;

-- One row per calendar day, including days without data.
-- A "good day" has at least 18 real hours; only good days get a daily mean.
CREATE OR REPLACE TABLE mart.daily_air AS
WITH agg AS (
    SELECT day,
           count(pm25)                            AS real_hours,
           avg(pm25)                              AS mean_any,
           max(pm25)                              AS max_any,
           avg(pm25) FILTER (WHERE hour >= 18)    AS pm_evening,
           avg(pm25) FILTER (WHERE hour >= 21)    AS pm_late
    FROM core.fct_pm25_hourly GROUP BY day
)
SELECT d.*, coalesce(a.real_hours, 0) AS real_hours,
       coalesce(a.real_hours, 0) >= 18                         AS is_good_day,
       CASE WHEN a.real_hours >= 18 THEN a.mean_any END        AS pm_mean,
       CASE WHEN a.real_hours >= 18 THEN a.max_any  END        AS pm_max,
       a.pm_evening, a.pm_late, b.band
FROM core.dim_date d
LEFT JOIN agg a USING (day)
LEFT JOIN core.dim_band b
       ON a.real_hours >= 18 AND a.mean_any > b.lower_exclusive AND a.mean_any <= b.upper_inclusive;

-- Daily weather from the airport. Needs 18 observed hours, the same rule as PM2.5.
CREATE OR REPLACE TABLE mart.daily_weather AS
SELECT day,
       count(temp_c)                                AS weather_hours,
       avg(temp_c)                                  AS temp_mean,
       min(temp_c)                                  AS temp_min,
       max(temp_c) - min(temp_c)                    AS temp_range,
       avg(rh_pct)                                  AS rh_mean,
       avg(wind_ms)                                 AS wind_mean,
       avg(wind_ms) FILTER (WHERE hour >= 18)       AS wind_evening,
       avg(visibility_km)                           AS visibility_mean,
       avg(CAST(wind_ms < 1.5 AS INT))              AS calm_share,
       avg(CAST(fog AS INT))                        AS fog_share,
       avg(CAST(rain AS INT))                       AS rain_share
FROM core.fct_weather_hourly
GROUP BY day HAVING count(temp_c) >= 18;

-- GFS runs start at 00, 06, 12 and 18 UTC and take about 4-5 hours to publish. The archived
-- "one day earlier" value for 17:00-22:59 local comes from the 12 UTC run (17:00 local), which is
-- out before the 23:59 issue time. The 23:00 value comes from the 18 UTC run, which is not, so
-- that hour is left out.
CREATE OR REPLACE TABLE mart.daily_gfs_day1 AS
SELECT CAST(hour_local AS DATE)     AS day,
       avg(temp_c)                  AS temp_mean,
       min(temp_c)                  AS temp_min,
       max(temp_c) - min(temp_c)    AS temp_range,
       avg(rh_pct)                  AS rh_mean,
       avg(wind_ms)                 AS wind_mean,
       avg(CAST(rain_mm >= 0.1 AS INT)) AS rain_share
FROM staging.gfs_day1_hourly
WHERE hour(hour_local) <= 22
GROUP BY 1 HAVING count(*) = 23;

-- Point-in-time feature table. Row = issue day D (forecast made at 23:59 local), target = D+1.
-- Naming is the leakage guard: only columns starting with nextobs_ or nextgfs_ describe D+1.
--   nextobs_  weather that was actually observed on D+1. Unknowable at issue time: ceiling only.
--   nextgfs_  weather GFS predicted for D+1 one day ahead. Legitimately known at issue time.
CREATE OR REPLACE TABLE mart.forecast_features AS
WITH w AS (
    SELECT day,
           pm_mean                                                                       AS pm_today,
           lag(pm_mean) OVER (ORDER BY day)                                              AS pm_yesterday,
           CASE WHEN count(pm_mean) OVER w3 >= 2 THEN avg(pm_mean) OVER w3 END           AS pm_3d,
           CASE WHEN count(pm_mean) OVER w7 >= 4 THEN avg(pm_mean) OVER w7 END           AS pm_7d,
           pm_evening, pm_late, pm_max                                                   AS max_today,
           lead(pm_mean) OVER (ORDER BY day)                                             AS target
    FROM mart.daily_air
    WINDOW w3 AS (ORDER BY day ROWS BETWEEN 2 PRECEDING AND CURRENT ROW),
           w7 AS (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
)
SELECT w.day AS issue_day, w.day + 1 AS target_day,
       month(w.day + 1) AS target_month, month(w.day + 1) IN (11, 12, 1, 2) AS target_is_winter,
       w.* EXCLUDE (day), pm_today - pm_yesterday AS change_1d,
       sin(2 * pi() * dayofyear(w.day + 1) / 365.25) AS doy_sin,
       cos(2 * pi() * dayofyear(w.day + 1) / 365.25) AS doy_cos,
       t.temp_mean AS wx_temp_mean, t.temp_min AS wx_temp_min, t.temp_range AS wx_temp_range,
       t.rh_mean AS wx_rh_mean, t.wind_mean AS wx_wind_mean, t.wind_evening AS wx_wind_evening,
       t.visibility_mean AS wx_visibility_mean, t.calm_share AS wx_calm_share,
       t.fog_share AS wx_fog_share, t.rain_share AS wx_rain_share,
       n.temp_mean AS nextobs_temp_mean, n.temp_min AS nextobs_temp_min, n.temp_range AS nextobs_temp_range,
       n.rh_mean AS nextobs_rh_mean, n.wind_mean AS nextobs_wind_mean, n.rain_share AS nextobs_rain_share,
       g.temp_mean AS nextgfs_temp_mean, g.temp_min AS nextgfs_temp_min, g.temp_range AS nextgfs_temp_range,
       g.rh_mean AS nextgfs_rh_mean, g.wind_mean AS nextgfs_wind_mean, g.rain_share AS nextgfs_rain_share
FROM w
LEFT JOIN mart.daily_weather  t ON t.day = w.day
LEFT JOIN mart.daily_weather  n ON n.day = w.day + 1
LEFT JOIN mart.daily_gfs_day1 g ON g.day = w.day + 1
ORDER BY issue_day;

-- What the wind does to the air, within season so summer/winter is not doing the work.
CREATE OR REPLACE VIEW mart.winter_wind_effect AS
SELECT q AS wind_quartile, count(*) AS days, round(min(wind_mean), 2) AS wind_from, round(max(wind_mean), 2) AS wind_to,
       round(avg(pm_mean), 1) AS mean_pm25, round(100 * avg(CAST(pm_mean > 150 AS INT)), 1) AS pct_days_over_150
FROM (SELECT a.pm_mean, w.wind_mean, ntile(4) OVER (ORDER BY w.wind_mean) AS q
      FROM mart.daily_air a JOIN mart.daily_weather w USING (day)
      WHERE a.is_winter AND a.pm_mean IS NOT NULL)
GROUP BY q ORDER BY q;

CREATE OR REPLACE VIEW mart.data_quality_monthly AS
SELECT date_trunc('month', day) AS month, count(*) AS days,
       count(*) FILTER (WHERE is_good_day) AS good_days,
       round(sum(real_hours) / (24.0 * count(*)), 3) AS hour_coverage
FROM mart.daily_air GROUP BY 1 ORDER BY 1;
