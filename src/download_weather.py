"""Download weather for the forecast: airport observations and archived day-ahead forecasts.

Two free sources, neither needs a key:

  1. Observations: routine METAR reports from Islamabad International Airport (OPIS),
     archived by the Iowa Environmental Mesonet (IEM). About one report every 30 minutes.
     The airport is about 27 km south-west of the PM2.5 monitor.
  2. Forecasts: what NOAA's GFS model predicted for each hour ONE DAY EARLIER, archived by
     Open-Meteo ("previous runs"). Wind and humidity are only archived from 2024, so this
     source is used for evaluation, not for training.

Output: data/raw/weather/opis_<year>.csv, data/raw/weather/gfs_day1_<year>.json   (git-ignored)
        data/processed/weather_opis_hourly.parquet
        data/processed/gfs_day1_hourly.parquet
Usage : .venv/bin/python src/download_weather.py [--refresh]
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "weather"
OUT = ROOT / "data" / "processed"
TZ = "Asia/Karachi"
START, END = "2019-05-01", "2026-02-28"
MONITOR = (33.7233, 73.1183)          # approximate, Diplomatic Enclave

IEM = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
OPEN_METEO = "https://previous-runs-api.open-meteo.com/v1/forecast"
GFS_START = "2024-01-01"
GFS_VARS = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "precipitation"]

# Physical limits for Islamabad. Values outside are set to missing and counted, never clipped.
LIMITS = {"temp_c": (-10, 50), "dewpoint_c": (-30, 35), "rh_pct": (0, 100),
          "wind_ms": (0, 50), "visibility_km": (0, 20)}
KNOT, MILE = 0.514444, 1.609344


def fetch(url: str, params: dict, retries: int = 5) -> bytes:
    full = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(full, timeout=180) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            code = getattr(e, "code", None)
            if code is not None and code != 429 and code < 500:
                raise
            wait = 5 * 2 ** (attempt - 1)
            print(f"  attempt {attempt} failed ({e}); waiting {wait}s")
            time.sleep(wait)
    raise RuntimeError(f"Gave up after {retries} attempts: {url}")


def download(refresh: bool) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for year in range(int(START[:4]), int(END[:4]) + 1):
        a = max(pd.Timestamp(START), pd.Timestamp(year, 1, 1))
        b = min(pd.Timestamp(END), pd.Timestamp(year, 12, 31)) + pd.Timedelta(days=1)
        path = RAW / f"opis_{year}.csv"
        if refresh or not path.exists():
            path.write_bytes(fetch(IEM, {
                "station": "OPIS", "data": ["tmpc", "dwpc", "relh", "sknt", "vsby", "wxcodes"],
                "year1": a.year, "month1": a.month, "day1": a.day,
                "year2": b.year, "month2": b.month, "day2": b.day,
                "tz": "Etc/UTC", "format": "onlycomma", "latlon": "no", "missing": "empty",
                "trace": "0.0001", "report_type": [3, 4]}))
            print(f"  downloaded {path.name} ({path.stat().st_size:,} bytes)")
            time.sleep(2)
        if a.year < int(GFS_START[:4]):
            continue
        path = RAW / f"gfs_day1_{year}.json"
        if refresh or not path.exists():
            path.write_bytes(fetch(OPEN_METEO, {
                "latitude": MONITOR[0], "longitude": MONITOR[1],
                "start_date": f"{a:%Y-%m-%d}", "end_date": f"{b - pd.Timedelta(days=1):%Y-%m-%d}",
                "hourly": ",".join(f"{v}_previous_day1" for v in GFS_VARS),
                "models": "gfs_global", "wind_speed_unit": "ms", "timezone": "UTC"}))
            print(f"  downloaded {path.name} ({path.stat().st_size:,} bytes)")


def clean_metar(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Raw METAR rows -> one row per UTC hour. Returns the table and a count of rejected values."""
    m = pd.DataFrame({
        "valid": pd.to_datetime(raw["valid"], utc=True),
        "temp_c": pd.to_numeric(raw["tmpc"], errors="coerce"),
        "dewpoint_c": pd.to_numeric(raw["dwpc"], errors="coerce"),
        "rh_pct": pd.to_numeric(raw["relh"], errors="coerce"),
        "wind_ms": pd.to_numeric(raw["sknt"], errors="coerce") * KNOT,
        "visibility_km": pd.to_numeric(raw["vsby"], errors="coerce") * MILE,
    })
    wx = raw["wxcodes"].fillna("").astype(str)
    m["fog"] = wx.str.contains("FG")
    m["haze_smoke"] = wx.str.contains("HZ|FU")
    m["rain"] = wx.str.contains("RA|DZ|TS")
    rejected = {}
    for col, (lo, hi) in LIMITS.items():
        bad = m[col].notna() & ~m[col].between(lo, hi)
        rejected[col] = int(bad.sum())
        m.loc[bad, col] = np.nan
    before = len(m)
    m = m.drop_duplicates("valid")
    rejected["duplicate_reports"] = before - len(m)
    m["hour_start_utc"] = m["valid"].dt.floor("h")
    h = m.groupby("hour_start_utc").agg(
        temp_c=("temp_c", "mean"), dewpoint_c=("dewpoint_c", "mean"), rh_pct=("rh_pct", "mean"),
        wind_ms=("wind_ms", "mean"), visibility_km=("visibility_km", "mean"),
        fog=("fog", "max"), haze_smoke=("haze_smoke", "max"), rain=("rain", "max"),
        n_reports=("valid", "size")).reset_index()
    return h, rejected


def build() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    raw = pd.concat([pd.read_csv(p, dtype=str) for p in sorted(RAW.glob("opis_*.csv"))], ignore_index=True)
    h, rejected = clean_metar(raw)
    h.round(2).to_parquet(OUT / "weather_opis_hourly.parquet", index=False)
    span = pd.date_range(h.hour_start_utc.min(), h.hour_start_utc.max(), freq="h")
    print(f"Airport observations: {len(raw):,} reports -> {len(h):,} hours "
          f"({len(h) / len(span):.1%} of hours, {h.hour_start_utc.min():%Y-%m-%d} .. {h.hour_start_utc.max():%Y-%m-%d})")
    print(f"  rejected: {rejected}")

    parts = []
    for p in sorted(RAW.glob("gfs_day1_*.json")):
        parts.append(pd.DataFrame(json.loads(p.read_text())["hourly"]))
    g = pd.concat(parts, ignore_index=True)
    g["hour_start_utc"] = pd.to_datetime(g.pop("time"), utc=True)
    g.columns = [c.replace("_previous_day1", "") for c in g.columns]
    g = g.rename(columns={"temperature_2m": "temp_c", "relative_humidity_2m": "rh_pct",
                          "wind_speed_10m": "wind_ms", "precipitation": "rain_mm"})
    g = g[["hour_start_utc", "temp_c", "rh_pct", "wind_ms", "rain_mm"]].dropna(subset=["temp_c", "wind_ms"])
    g.to_parquet(OUT / "gfs_day1_hourly.parquet", index=False)
    print(f"GFS day-ahead forecasts: {len(g):,} hours ({g.hour_start_utc.min():%Y-%m-%d} .. {g.hour_start_utc.max():%Y-%m-%d})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refresh", action="store_true", help="download again even if raw files exist")
    download(ap.parse_args().refresh)
    build()
