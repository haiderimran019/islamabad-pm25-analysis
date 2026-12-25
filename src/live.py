"""Keep forecasting after the reference monitor went silent in February 2026.

Five low-cost sensors nearby still report. Each is calibrated against the reference monitor over the
days both were running, and their median stands in for it. No API key is needed: readings come from
OpenAQ's public archive and weather from Open-Meteo.

  update   load new sensor files, then log a forecast for tomorrow (run daily by GitHub Actions)
  replay   score the same model on every day since the reference monitor stopped

Rules the daily job keeps:
  * Loading is incremental and idempotent. It re-reads the last 7 days, because files arrive late and
    can change, and replaces those days.
  * A forecast is written once and never edited. The first one issued for a day is the one scored.
  * The model is trained on the reference monitor only, so every day since then is a fair test.
  * The archive runs about 4 days behind, so tomorrow is usually 5 days after the newest reading. The
    model is fitted for that exact gap and the page says how old the data is. Past 7 days the job fails.

State  : sensor_daily.csv and forecasts.csv. The published copy is on the `live` branch. On your own machine
         it is state/, started from the seed in data/live. The seed never changes, so the replay and the
         tests always give the same answer.
Usage  : uv run src/live.py update [--state state]
         uv run src/live.py replay
"""
from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import backtest_weather as bt

ROOT = Path(__file__).resolve().parent.parent
SEED, STATE, TAB = ROOT / "data" / "live", ROOT / "state", ROOT / "reports" / "tables"
ARCHIVE = "https://openaq-data-archive.s3.amazonaws.com"
FORECAST, PREVIOUS = "https://api.open-meteo.com/v1/forecast", "https://previous-runs-api.open-meteo.com/v1/forecast"
LAT, LON, TZ = 33.7233, 73.1183, "Asia/Karachi"
# Every sensor within 25 km that shares at least 30 complete days with the reference monitor and still
# reports, except 4515644, whose clock could not be verified (docs/data_issues.md, section 4).
SENSORS = {"4568424": "E-11/4", "6135304": "F-7/3, Street 8", "6135307": "Bahria Town, Phase 5",
           "6135310": "Bahria Town, Phase 2", "6135335": "F-6/3, Street 1"}
MIN_HOURS, MIN_SENSORS, LOOKBACK, MAX_GAP = 18, 2, 7, 7
WEATHER = bt.NEXT                                   # temp_mean, temp_min, temp_range, rh_mean, wind_mean, rain_share
FEATURES = ["pm_last", "pm_7d", "doy_sin", "doy_cos", *WEATHER]
LOG = ["issued_at_utc", "target_day", "last_data_day", "gap_days", "forecast", "lo80", "hi80", "same_as_last_reading", "month_average"]


# ---------------------------------------------------------------- load
def fetch(url: str, tries: int = 4) -> bytes:
    for k in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except OSError as e:
            if k == tries - 1:
                raise RuntimeError(f"Gave up on {url}: {e}") from e
            time.sleep(3 * 2 ** k)


def new_files(sensor: str, since: pd.Timestamp, today: pd.Timestamp) -> list[str]:
    keys = []
    for m in pd.period_range(since, today, freq="M"):
        xml = fetch(f"{ARCHIVE}/?list-type=2&prefix=records/csv.gz/locationid={sensor}/year={m.year}/month={m.month:02d}/").decode()
        keys += re.findall(r"<Key>([^<]+)</Key>", xml)
    return [k for k in keys if pd.Timestamp(k[-15:-7]) >= since]


def daily_means(raw: pd.DataFrame) -> pd.DataFrame:
    """Hourly sensor rows -> one mean per local day with at least 18 valid hours.

    The archive stamps the END of each hour (a day's file runs 01:00 to 00:00), so step back an hour."""
    r = raw[raw["parameter"] == "pm25"].copy()
    r["value"] = pd.to_numeric(r["value"], errors="coerce")
    r = r[r["value"].between(0, 1000)]
    start = pd.to_datetime(r["datetime"], utc=True, format="ISO8601") - pd.Timedelta(hours=1)
    r["hour"], r["day"] = start.dt.floor("h"), start.dt.tz_convert(TZ).dt.strftime("%Y-%m-%d")
    h = r.groupby(["location_id", "day", "hour"], as_index=False)["value"].mean()
    d = h.groupby(["day", "location_id"], as_index=False).agg(pm25=("value", "mean"), hours=("value", "size"))
    d = d.rename(columns={"location_id": "sensor"}).astype({"sensor": str})
    return d[d["hours"] >= MIN_HOURS].round({"pm25": 2}).reset_index(drop=True)


def upsert(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """Replace any (day, sensor) that arrives again; keep the rest."""
    both = pd.concat([old, new], ignore_index=True)
    return both.drop_duplicates(["day", "sensor"], keep="last").sort_values(["day", "sensor"]).reset_index(drop=True)


def load_new(state: pd.DataFrame, today: pd.Timestamp) -> pd.DataFrame:
    frames = []
    for s in SENSORS:
        seen = state.loc[state["sensor"] == s, "day"]
        since = pd.Timestamp(seen.max()) - pd.Timedelta(days=LOOKBACK) if len(seen) else pd.Timestamp("2025-05-29")
        keys = new_files(s, since, today)
        with ThreadPoolExecutor(8) as ex:
            frames += [pd.read_csv(io.BytesIO(b), compression="gzip", dtype=str) for b in ex.map(lambda k: fetch(f"{ARCHIVE}/{k}"), keys)]
        print(f"  {s} {SENSORS[s]:<22} {len(keys):>3} files since {since:%Y-%m-%d}")
    return upsert(state, daily_means(pd.concat(frames, ignore_index=True))) if frames else state


def read_state(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"sensor": str, "day": str})


# ---------------------------------------------------------------- calibrate
class Calibration:
    """log(reference) = a + b log(sensor), one line per sensor, then the median across sensors."""

    def __init__(self, wide: pd.DataFrame, ref: pd.Series):
        self.lines, rows = {}, []
        for s in SENSORS:
            k = pd.DataFrame({"x": wide[s], "y": ref.reindex(wide.index)}).dropna()
            x, y = np.log(k["x"].clip(lower=1)), np.log(k["y"].clip(lower=1))
            b, a = np.polyfit(x, y, 1)
            smear = float(np.exp(y - a - b * x).mean())
            self.lines[s] = (a, b, smear)
            rows.append({"sensor": s, "name": SENSORS[s], "shared_days": len(k), "correlation": np.corrcoef(x, y)[0, 1],
                         "intercept": a, "slope": b, "smearing": smear})
        self.table = pd.DataFrame(rows)

    def apply(self, wide: pd.DataFrame) -> pd.Series:
        x = pd.DataFrame({s: np.exp(a + b * np.log(wide[s].clip(lower=1))) * m for s, (a, b, m) in self.lines.items()})
        return x.median(axis=1).where(x.notna().sum(axis=1) >= MIN_SENSORS)


def pivot(daily: pd.DataFrame) -> pd.DataFrame:
    w = daily.assign(day=pd.to_datetime(daily["day"])).pivot(index="day", columns="sensor", values="pm25")
    return w.reindex(columns=list(SENSORS)).asfreq("D")


def calibration_error(wide: pd.DataFrame, ref: pd.Series) -> dict:
    """Leave out two weeks at a time, so neighbouring days can't help."""
    ref = ref.reindex(wide.index)
    block = pd.Series((wide.index - wide.index[0]).days // 14, index=wide.index)
    est = pd.concat([Calibration(wide[block != b], ref[block != b]).apply(wide[block == b]) for b in block[ref.notna()].unique()])
    e = (est - ref).dropna()
    return {"days": len(e), "mae": e.abs().mean(), "bias": e.mean(), "reference_mean": ref[e.index].mean(),
            "correlation": np.corrcoef(est[e.index], ref[e.index])[0, 1]}


# ---------------------------------------------------------------- forecast
def reference() -> tuple[pd.Series, pd.DataFrame, pd.DataFrame]:
    """Daily PM2.5, airport weather and archived day-ahead forecasts from the warehouse."""
    with duckdb.connect(str(ROOT / "data" / "warehouse.duckdb"), read_only=True) as con:
        t = [con.execute(f"SELECT * FROM mart.{n} ORDER BY day").df() for n in ("daily_air", "daily_weather", "daily_gfs_day1")]
    air, obs, gfs = (d.set_index(pd.to_datetime(d["day"])) for d in t)
    return air["pm_mean"].dropna().astype(float), obs[WEATHER], gfs[WEATHER]


def daily_weather(hourly: dict) -> pd.DataFrame:
    """The same daily summary as mart.daily_gfs_day1: 00:00 to 22:59 local, complete days only."""
    g = pd.DataFrame(hourly).rename(columns=lambda c: c.replace("_previous_day1", ""))
    t = pd.to_datetime(g["time"], utc=True).dt.tz_convert(TZ).dt.tz_localize(None)
    g = g.assign(day=t.dt.normalize())[t.dt.hour <= 22].dropna()
    d = g.groupby("day")
    out = pd.DataFrame({"temp_mean": d["temperature_2m"].mean(), "temp_min": d["temperature_2m"].min(),
                        "temp_range": d["temperature_2m"].max() - d["temperature_2m"].min(), "rh_mean": d["relative_humidity_2m"].mean(),
                        "wind_mean": d["wind_speed_10m"].mean(), "rain_share": d["precipitation"].agg(lambda x: (x >= 0.1).mean())})
    return out[d.size() == 23]


def open_meteo(url: str, suffix: str = "", **extra) -> pd.DataFrame:
    names = [f"{v}{suffix}" for v in ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "precipitation")]
    q = {"latitude": LAT, "longitude": LON, "hourly": ",".join(names), "models": "gfs_global", "wind_speed_unit": "ms", "timezone": "UTC", **extra}
    return daily_weather(json.loads(fetch(f"{url}?{urllib.parse.urlencode(q)}"))["hourly"])


def features(pm: pd.Series, gap: int, weather: pd.DataFrame) -> pd.DataFrame:
    """Row = target day. PM2.5 columns stop `gap` days earlier."""
    pm = pm.asfreq("D")
    days = pd.date_range(pm.index[0], pm.index[-1] + pd.Timedelta(days=gap))
    past = pm.reindex(days)
    f = pd.DataFrame({"pm_last": past.shift(gap), "pm_7d": past.rolling(7, min_periods=4).mean().shift(gap)}, index=days)
    angle = 2 * np.pi * days.day_of_year / 365.25
    return f.assign(doy_sin=np.sin(angle), doy_cos=np.cos(angle), target=past).join(weather)


class Model:
    """The ridge from backtest_weather.py, fitted for a fixed gap between the last reading and the target.

    Trained on observed weather. A forecast's own bias against the airport is removed first."""

    def __init__(self, pm: pd.Series, obs: pd.DataFrame, gfs: pd.DataFrame, gap: int):
        self.bias = (gfs - obs.reindex(gfs.index)).dropna().mean()
        t = features(pm, gap, obs).dropna()
        self.model = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(self._x(t), np.log1p(t["target"]))
        self.smear = float(np.exp(np.log1p(t["target"]) - self.model.predict(self._x(t))).mean())

    @staticmethod
    def _x(f: pd.DataFrame) -> pd.DataFrame:
        return f[FEATURES].assign(pm_last=np.log1p(f["pm_last"]), pm_7d=np.log1p(f["pm_7d"]))

    def predict(self, f: pd.DataFrame) -> pd.Series:
        f = f.dropna(subset=FEATURES)
        x = f.assign(**{c: f[c] - self.bias[c] for c in WEATHER})
        return pd.Series(np.exp(self.model.predict(self._x(x))) * self.smear - 1, index=f.index)


def winter(days) -> np.ndarray:
    return pd.DatetimeIndex(days).month.isin([11, 12, 1, 2])


def past_errors(pm, obs, gfs, gap: int) -> pd.Series:
    """Log errors of quarterly refits on the reference monitor: what the 80% interval is built from."""
    out = []
    for q in pd.date_range(gfs.index[0] + pd.Timedelta(days=90), pm.index[-1], freq="QS"):
        f = features(pm, gap, gfs)
        f = f[(f.index >= q) & (f.index < q + pd.DateOffset(months=3))].dropna()
        if len(f):
            p = Model(pm[pm.index < q], obs[obs.index < q], gfs[gfs.index < q], gap).predict(f)
            out.append(np.log1p(f["target"]) - np.log1p(p))
    return pd.concat(out)


def interval(point: pd.Series, errors: pd.Series) -> pd.DataFrame:
    out = pd.DataFrame(index=point.index, columns=["lo80", "hi80"], dtype=float)
    for w in (True, False):
        q, m = np.quantile(errors[winter(errors.index) == w], [0.1, 0.9]), winter(point.index) == w
        for c, v in zip(out, q):
            out.loc[m, c] = np.expm1(np.log1p(point[m]) + v)
    return out


def extended(ref: pd.Series, daily: pd.DataFrame) -> tuple[pd.Series, Calibration]:
    """Reference values while they exist, calibrated sensors afterwards."""
    wide = pivot(daily)
    cal = Calibration(wide, ref)
    est = cal.apply(wide)
    return pd.concat([ref, est[est.index > ref.index[-1]].dropna()]), cal


# ---------------------------------------------------------------- jobs
def issue(log: pd.DataFrame, pm: pd.Series, ref, obs, gfs, tomorrow: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """Append a forecast for tomorrow, unless one was already issued."""
    target = now.tz_convert(TZ).tz_localize(None).normalize() + pd.Timedelta(days=1)
    if f"{target:%Y-%m-%d}" in set(log["target_day"]):
        print(f"A forecast for {target:%Y-%m-%d} was already issued; it stays as it is")
        return log
    pm = pm[pm.index < target - pd.Timedelta(days=1)]            # today is not over, so it can't be a complete day
    gap = (target - pm.index[-1]).days
    if gap > MAX_GAP:
        raise SystemExit(f"The newest complete day is {pm.index[-1]:%Y-%m-%d}, {gap} days before {target:%Y-%m-%d}. Not forecasting on data that old.")
    point = Model(ref, obs, gfs, gap).predict(features(pm, gap, tomorrow).loc[[target]])
    if point.empty:
        raise SystemExit("A model input is missing (weather for tomorrow, or fewer than 4 of the last 7 days)")
    band = interval(point, past_errors(ref, obs, gfs, gap)).iloc[0]
    row = [f"{now:%Y-%m-%dT%H:%MZ}", f"{target:%Y-%m-%d}", f"{pm.index[-1]:%Y-%m-%d}", gap, point.iloc[0], band["lo80"], band["hi80"],
           pm.iloc[-1], ref[ref.index.month == target.month].mean()]
    print(f"Forecast for {target:%Y-%m-%d}: {point.iloc[0]:.0f} µg/m³ (80% interval {band['lo80']:.0f} to {band['hi80']:.0f}), {gap} days after the newest reading")
    new = pd.DataFrame([row], columns=LOG).round(1)
    return new if log.empty else pd.concat([log, new], ignore_index=True)


def update(state: Path) -> None:
    state.mkdir(parents=True, exist_ok=True)
    if not (state / "sensor_daily.csv").exists():
        shutil.copy(SEED / "sensor_daily.csv", state)
    now = pd.Timestamp.now(tz="UTC")
    daily = load_new(read_state(state / "sensor_daily.csv"), now.tz_localize(None))
    daily.to_csv(state / "sensor_daily.csv", index=False)
    ref, obs, gfs = reference()
    pm, _ = extended(ref, daily)
    log = pd.read_csv(state / "forecasts.csv") if (state / "forecasts.csv").exists() else pd.DataFrame(columns=LOG)
    issue(log, pm, ref, obs, gfs, open_meteo(FORECAST, forecast_days=3), now).to_csv(state / "forecasts.csv", index=False)


def replay() -> None:
    ref, obs, gfs = reference()
    daily = read_state(SEED / "sensor_daily.csv")
    pm, cal = extended(ref, daily)
    err = calibration_error(pivot(daily), ref)
    cal.table.round(3).to_csv(TAB / "live_calibration.csv", index=False)
    pd.DataFrame([err]).round(3).to_csv(TAB / "live_calibration_error.csv", index=False)
    print(cal.table.round(2).to_string(index=False), f"\nLeft-out weeks: {({k: round(float(v), 2) for k, v in err.items()})}")

    start = ref.index[-1] + pd.Timedelta(days=1)
    saved = SEED / "gfs_day_ahead.csv"                # kept so the replay runs offline and gives the same answer
    if not saved.exists():
        open_meteo(PREVIOUS, "_previous_day1", start_date=f"{start - pd.Timedelta(days=1):%Y-%m-%d}", end_date=f"{pm.index[-1]:%Y-%m-%d}").round(3).to_csv(saved)
    fresh = pd.read_csv(saved, index_col="day", parse_dates=True)
    month_avg = ref.groupby(ref.index.month).mean()
    runs = {}
    for gap in range(1, MAX_GAP + 1):
        f = features(pm, gap, fresh)
        f = f[f.index >= start].dropna()
        p = Model(ref, obs, gfs, gap).predict(f)
        runs[gap] = pd.DataFrame({"target_day": f.index, "target": f["target"], "model": p, "same_as_last_reading": f["pm_last"],
                                  "month_average": f.index.month.map(month_avg)}, index=f.index).join(interval(p, past_errors(ref, obs, gfs, gap)))
    days = set.intersection(*(set(r.index) for r in runs.values()))      # every gap is scored on the same days
    rows = []
    for gap, r in runs.items():
        r = r[r.index.isin(days)]
        for subset, d in (("all days", r), ("winter", r[winter(r.index)])):
            mae = {c: (d[c] - d["target"]).abs().mean() for c in ("model", "same_as_last_reading", "month_average")}
            best = min(("same_as_last_reading", "month_average"), key=mae.get)
            gain, lo, hi = bt.block_bootstrap_gain(d, "model", best)
            rows.append({"gap_days": gap, "subset": subset, "days": len(d), **{f"mae_{k}": v for k, v in mae.items()}, "bias": (d["model"] - d["target"]).mean(),
                         "better_baseline": best, "gain": gain, "gain_lo95": lo, "gain_hi95": hi,
                         "interval_covered": ((d["target"] >= d["lo80"]) & (d["target"] <= d["hi80"])).mean()})
    s = pd.DataFrame(rows).round(3)
    s.to_csv(TAB / "live_replay_scores.csv", index=False)
    print(s.to_string(index=False))
    out = pd.concat([r[r.index.isin(days)].assign(gap_days=g) for g, r in runs.items() if g in (1, 5)])
    out["target_day"] = out["target_day"].dt.strftime("%Y-%m-%d")
    out.round(1).to_csv(TAB / "live_replay_predictions.csv", index=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("job", choices=["update", "replay"])
    ap.add_argument("--state", type=Path, default=STATE, help="used by update only")
    a = ap.parse_args()
    update(a.state) if a.job == "update" else replay()
