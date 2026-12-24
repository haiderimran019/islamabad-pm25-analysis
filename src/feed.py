"""The open data feed published next to the page: forecast.json and track_record.csv.

Field names are a promise to whoever reads the files. Add fields freely, but if one is renamed, removed
or changes meaning, raise SCHEMA_VERSION. docs/data_feed.md describes every field.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

SCHEMA_VERSION = 1
PAGE = "https://haiderimran019.github.io/islamabad-pm25-analysis/"
REPO = "https://github.com/haiderimran019/islamabad-pm25-analysis"
FORECAST = ["issued_at_utc", "target_day", "last_data_day", "gap_days", "forecast", "lo80", "hi80", "same_as_last_reading", "month_average"]
TRACK = [*FORECAST, "sensor_estimate", "error", "inside_interval"]
ABOUT = {
    "place": {"name": "Islamabad, Pakistan", "latitude": 33.7233, "longitude": 73.1183, "timezone": "Asia/Karachi"},
    "pollutant": "PM2.5",
    "unit": "µg/m³",
    "statistic": "mean over one local day",
    "method": "Ridge regression on recent PM2.5, the time of year and a GFS weather forecast. Trained on the US Embassy "
              "reference monitor, which stopped in February 2026. Recent PM2.5 now comes from five low-cost sensors, each calibrated "
              "against that monitor. The range should contain the real value about 8 times in 10.",
    "limits": "One model run by a student project, not an official warning. No reference monitor is left to check the sensors against.",
    "license": {"code": "MIT", "data": "The source data belongs to its providers and keeps their terms. Credit them when you reuse this feed."},
    "sources": [
        {"name": "OpenAQ", "url": "https://openaq.org", "used_for": "PM2.5 readings (US State Department monitor, AirGradient, Hawanama)"},
        {"name": "Open-Meteo", "url": "https://open-meteo.com/", "used_for": "GFS weather forecasts (CC BY 4.0)"},
        {"name": "Iowa Environmental Mesonet", "url": "https://mesonet.agron.iastate.edu/", "used_for": "airport weather used in training"},
    ],
    "links": {"page": PAGE, "track_record": f"{PAGE}track_record.csv", "field_guide": f"{REPO}/blob/main/docs/data_feed.md", "code": REPO},
}


def plain(row: pd.Series) -> dict:
    """A row as plain Python values, so it can go into JSON."""
    return {k: None if pd.isna(v) else v.item() if hasattr(v, "item") else v for k, v in row.items()}


def track_record(log: pd.DataFrame, estimates: pd.Series) -> pd.DataFrame:
    """Every forecast issued, with its result once the sensor files for that day have arrived."""
    t = log[FORECAST].sort_values("target_day").reset_index(drop=True)
    t["sensor_estimate"] = t["target_day"].map({f"{d:%Y-%m-%d}": v for d, v in estimates.items()}).astype(float).round(1)
    t["error"] = (t["forecast"] - t["sensor_estimate"]).round(1)
    scored = t["sensor_estimate"].notna()
    t["inside_interval"] = t["sensor_estimate"].between(t["lo80"], t["hi80"]).astype(object).where(scored, None)
    return t[TRACK]


def forecast_feed(track: pd.DataFrame, estimates: pd.Series, sensors: pd.Series, now: pd.Timestamp) -> dict:
    """The newest forecast (null if none was issued yet) and the newest sensor estimate, with what is needed to use them."""
    day = estimates.index[-1]
    return {"schema_version": SCHEMA_VERSION, "generated_at_utc": f"{now:%Y-%m-%dT%H:%MZ}",
            "forecast": None if track.empty else plain(track[FORECAST].iloc[-1]),
            "latest_sensor_estimate": {"day": f"{day:%Y-%m-%d}", "pm25": round(float(estimates.iloc[-1]), 1), "sensors": int(sensors[day])},
            **ABOUT}


def write(site: Path, feed: dict, track: pd.DataFrame) -> None:
    (site / "forecast.json").write_text(json.dumps(feed, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    track.to_csv(site / "track_record.csv", index=False, lineterminator="\n")
