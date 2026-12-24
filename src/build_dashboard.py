"""Build the published site: the dashboard (one HTML file with its data inside, no server and no
libraries) and the open data feed next to it.

Reads the warehouse and the backtest tables, so every number on the page comes from the pipeline.

Input : src/dashboard.html, data/warehouse.duckdb, reports/tables/*.csv, and the live state (state/ if it exists, else data/live)
Output: site/index.html, site/forecast.json, site/track_record.csv
Usage : uv run src/build_dashboard.py [--state state]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

import feed
import guidance
import live

ROOT = Path(__file__).resolve().parent.parent
TAB = ROOT / "reports" / "tables"


def rows(d: pd.DataFrame) -> list:
    return d.astype(object).where(d.notna(), None).values.tolist()


def load_live(state: Path) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Estimates since the reference monitor stopped, how many sensors are behind each, and every forecast with its result."""
    ref, *_ = live.reference()
    daily = live.read_state(state / "sensor_daily.csv")
    pm, _ = live.extended(ref, daily)
    pm = pm[pm.index > ref.index[-1]].round(1)
    log = pd.read_csv(state / "forecasts.csv") if (state / "forecasts.csv").exists() else pd.DataFrame(columns=live.LOG)
    return pm, live.pivot(daily).notna().sum(axis=1), feed.track_record(log, pm)


def collect_live(pm: pd.Series, track: pd.DataFrame, hours: list) -> dict:
    """Recent air, the replay since February 2026, every forecast issued, and what the newest one means."""
    rep = pd.read_csv(TAB / "live_replay_predictions.csv").query("gap_days == 5")
    if track.empty:
        day, shown = pm.index[-1], (pm.iloc[-1], None, None)
    else:
        last = track.iloc[-1]
        day, shown = pd.Timestamp(last["target_day"]), (last["forecast"], last["lo80"], last["hi80"])
    return {"recent": [[f"{d:%Y-%m-%d}", v] for d, v in pm.items()],
            "replay": rows(rep[["target_day", "model", "lo80", "hi80"]]),
            "issued": rows(track[["target_day", "forecast", "lo80", "hi80", "sensor_estimate", "last_data_day",
                                  "gap_days", "issued_at_utc", "same_as_last_reading", "month_average"]]),
            "means": guidance.explain(*shown, hours, day.month),
            "scores": pd.read_csv(TAB / "live_replay_scores.csv").query("subset == 'all days'").to_dict("records"),
            "calibration": pd.read_csv(TAB / "live_calibration_error.csv").to_dict("records")[0]}


def collect(pm: pd.Series, track: pd.DataFrame) -> dict:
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
        "live": collect_live(pm, track, hours), "daily": daily, "hours": hours, "nHours": n_hours,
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
    pm, sensors, track = load_live(state)
    data = json.dumps(collect(pm, track), separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    out = ROOT / "site" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html.replace("/*DATA*/null", data))
    feed.write(out.parent, feed.forecast_feed(track, pm, sensors, pd.Timestamp.now(tz="UTC")), track)
    for f in ("index.html", "forecast.json", "track_record.csv"):
        print(f"Wrote site/{f} ({(out.parent / f).stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
