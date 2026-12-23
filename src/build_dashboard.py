"""Build the interactive dashboard: one HTML file with its data inside, no server and no libraries.

Reads the warehouse and the backtest tables, so every number on the page comes from the pipeline.

Output: site/index.html
Usage : .venv/bin/python src/build_dashboard.py
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
TAB = ROOT / "reports" / "tables"


def collect() -> dict:
    with duckdb.connect(str(ROOT / "data" / "warehouse.duckdb"), read_only=True) as con:
        daily = con.execute("""SELECT strftime(day, '%Y-%m-%d') AS d, round(pm_mean, 1) AS v
                               FROM mart.daily_air WHERE pm_mean IS NOT NULL ORDER BY day""").fetchall()
        hours = con.execute("""SELECT d.month, f.hour, round(avg(f.pm25), 1)
                               FROM core.fct_pm25_hourly f JOIN core.dim_date d USING (day)
                               WHERE f.is_real_hour GROUP BY 1, 2 ORDER BY 1, 2""").fetchall()
        wind = con.execute("SELECT * FROM mart.winter_wind_effect").df()
        n_hours = con.execute("SELECT count(*) FROM core.fct_pm25_hourly WHERE is_real_hour").fetchone()[0]
    p = pd.read_csv(TAB / "backtest_predictions.csv")
    cols = ["target", "persistence", "ridge_weather", "ridge_gfs", "lo80", "hi80"]
    p[cols] = p[cols].round(1)
    p = p[["target_day", *cols]].astype(object).where(lambda x: x.notna(), None)
    scores = pd.read_csv(TAB / "backtest_scores.csv")
    return {
        "daily": daily, "hours": hours, "nHours": n_hours,
        "wind": wind.to_dict("records"),
        "pred": p.values.tolist(),
        "scores": scores.to_dict("records"),
        "gain": pd.read_csv(TAB / "backtest_weather_gain.csv").to_dict("records"),
        "alerts": pd.read_csv(TAB / "backtest_alerts.csv").to_dict("records"),
        "coverage": pd.read_csv(TAB / "backtest_interval_coverage.csv").to_dict("records")[0],
    }


def main() -> None:
    html = (ROOT / "site" / "template.html").read_text()
    data = json.dumps(collect(), separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    out = ROOT / "site" / "index.html"
    out.write_text(html.replace("/*DATA*/null", data))
    print(f"Wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
