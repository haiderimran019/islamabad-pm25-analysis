-- The target equals the next calendar day's mean. This is the leakage check on the feature table.
SELECT f.issue_day FROM mart.forecast_features f
LEFT JOIN mart.daily_air a ON a.day = f.issue_day + 1
WHERE f.target IS DISTINCT FROM a.pm_mean OR f.target_day <> f.issue_day + 1;
