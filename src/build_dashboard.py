"""Build the interactive dashboard: one HTML file with its data inside, no server and no libraries.

Reads the warehouse and the backtest tables, so every number on the page comes from the pipeline.

Output: site/index.html
Usage : uv run src/build_dashboard.py [--state state]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

import live

ROOT = Path(__file__).resolve().parent.parent
TAB = ROOT / "reports" / "tables"


def rows(d: pd.DataFrame) -> list:
    return d.astype(object).where(d.notna(), None).values.tolist()


def collect_live(state: Path) -> dict:
    """Recent air from the calibrated sensors, the replay since February 2026 and every forecast issued."""
    ref, *_ = live.reference()
    pm, _ = live.extended(ref, live.read_state(state / "sensor_daily.csv"))
    pm = pm.round(1)
    log = pd.read_csv(state / "forecasts.csv") if (state / "forecasts.csv").exists() else pd.DataFrame(columns=live.LOG)
    log["actual"] = log["target_day"].map(dict(zip(pm.index.strftime("%Y-%m-%d"), pm)))
    rep = pd.read_csv(TAB / "live_replay_predictions.csv").query("gap_days == 5")
    return {"recent": [[f"{d:%Y-%m-%d}", v] for d, v in pm[pm.index > ref.index[-1]].items()],
            "replay": rows(rep[["target_day", "model", "lo80", "hi80"]]),
            "issued": rows(log[["target_day", "forecast", "lo80", "hi80", "actual", "last_data_day", "gap_days", "issued_at_utc", "same_as_last_reading", "month_average"]]),
            "scores": pd.read_csv(TAB / "live_replay_scores.csv").query("subset == 'all days'").to_dict("records"),
            "calibration": pd.read_csv(TAB / "live_calibration_error.csv").to_dict("records")[0]}


def collect(state: Path) -> dict:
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
        "live": collect_live(state), "daily": daily, "hours": hours, "nHours": n_hours,
        "wind": wind.to_dict("records"),
        "pred": p.values.tolist(),
        "scores": scores.to_dict("records"),
        "gain": pd.read_csv(TAB / "backtest_weather_gain.csv").to_dict("records"),
        "alerts": pd.read_csv(TAB / "backtest_alerts.csv").to_dict("records"),
        "coverage": pd.read_csv(TAB / "backtest_interval_coverage.csv").to_dict("records")[0],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state", type=Path, default=live.STATE if live.STATE.exists() else live.SEED)
    state = ap.parse_args().state
    html = (ROOT / "src" / "dashboard.html").read_text()
    data = json.dumps(collect(state), separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    out = ROOT / "site" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html.replace("/*DATA*/null", data))
    print(f"Wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
