-- A daily mean exists exactly when the day has at least 18 real hours, and never more than 24.
SELECT * FROM mart.daily_air WHERE (real_hours >= 18) <> (pm_mean IS NOT NULL) OR real_hours > 24;
