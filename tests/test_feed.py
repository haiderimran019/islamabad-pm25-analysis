"""Tests for the published data feed and the "What this means" text. No network."""
import json
import os
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import build_dashboard  # noqa: E402
import build_warehouse  # noqa: E402
import feed  # noqa: E402
import guidance  # noqa: E402
import live  # noqa: E402

NOW = pd.Timestamp("2026-12-24T16:00Z")


def log_row(day, forecast=60.0, lo=40.0, hi=90.0):
    return ["2026-12-14T14:35Z", day, "2026-12-10", 5, forecast, lo, hi, 55.0, 108.6]


@pytest.fixture(scope="module")
def estimates():
    return pd.Series([70.0, 95.0], index=pd.to_datetime(["2026-12-15", "2026-12-16"]))


@pytest.fixture(scope="module")
def track(estimates):
    log = pd.DataFrame([log_row("2026-12-17"), log_row("2026-12-15"), log_row("2026-12-16")], columns=live.LOG)
    return feed.track_record(log, estimates)


@pytest.fixture(scope="module")
def published():
    """The real page data, built from the seed that is kept in the repository."""
    os.chdir(ROOT)
    build_warehouse.main()
    pm, sensors, t = build_dashboard.load_live(live.SEED)
    return pm, sensors, t, build_dashboard.collect(pm, t)


# ---------------------------------------------------------------- the feed
def test_track_record_scores_what_it_can_and_leaves_the_rest_empty(track):
    assert track["target_day"].tolist() == ["2026-12-15", "2026-12-16", "2026-12-17"]
    assert track["error"].tolist()[:2] == [-10.0, -35.0]
    assert track["inside_interval"].tolist() == [True, False, None]
    assert track.iloc[2][["sensor_estimate", "error"]].isna().all()


def test_the_feed_keeps_the_forecast_exactly_as_it_was_logged(track):
    assert feed.FORECAST == live.LOG
    assert track.iloc[2][live.LOG].tolist() == log_row("2026-12-17")


def test_files_match_the_documented_schema(track, estimates, tmp_path):
    out = feed.forecast_feed(track, estimates, pd.Series([4, 5], index=estimates.index), NOW)
    feed.write(tmp_path, out, track)
    j = json.loads((tmp_path / "forecast.json").read_text(encoding="utf-8"))
    assert list(j) == ["schema_version", "generated_at_utc", "forecast", "latest_sensor_estimate", "place", "pollutant", "unit",
                       "statistic", "method", "limits", "license", "sources", "links"]
    assert j["schema_version"] == 1 and j["unit"] == "µg/m³"
    assert j["forecast"] == dict(zip(live.LOG, log_row("2026-12-17")))
    assert j["latest_sensor_estimate"] == {"day": "2026-12-16", "pm25": 95.0, "sensors": 5}
    lines = (tmp_path / "track_record.csv").read_text().splitlines()
    assert lines[0] == ("issued_at_utc,target_day,last_data_day,gap_days,forecast,lo80,hi80,same_as_last_reading,month_average,"
                        "sensor_estimate,error,inside_interval")
    assert lines[1].endswith(",70.0,-10.0,True") and lines[3].endswith(",108.6,,,")
    guide = (ROOT / "docs" / "data_feed.md").read_text(encoding="utf-8")
    assert not [k for k in [*j, *j["forecast"], *j["latest_sensor_estimate"], *feed.TRACK] if f"`{k}`" not in guide]


def test_the_feed_works_before_the_first_forecast(published):
    pm, sensors, t, data = published
    assert t.empty and list(t.columns) == feed.TRACK
    j = feed.forecast_feed(t, pm, sensors, NOW)
    assert j["forecast"] is None and j["latest_sensor_estimate"]["sensors"] >= live.MIN_SENSORS
    assert data["live"]["means"]["level"].startswith(("Within", "Above", "About"))


def test_the_page_links_the_feed_and_the_daily_job_publishes_the_folder():
    page = (ROOT / "src" / "dashboard.html").read_text(encoding="utf-8")
    assert 'href="forecast.json"' in page and 'href="track_record.csv"' in page
    assert guidance.WHO_LEVELS in page and guidance.WHO_ADVICE in page
    assert re.search(r"upload-pages-artifact@v\d+\s+with: \{path: site\}", (ROOT / ".github/workflows/daily.yml").read_text())


# ---------------------------------------------------------------- what this means
@pytest.mark.parametrize("pm, words", [
    (15.4, "Within the WHO daily guideline"), (15.6, "Above the WHO daily guideline"), (24, "About 1.6 times"), (78.4, "About 5 times")])
def test_level_compares_with_the_who_guideline(pm, words):
    assert guidance.level(pm).startswith(words)


@pytest.mark.parametrize("pm, target", [(20, "25"), (37, "37.5"), (38, "50"), (75, "75")])
def test_detail_names_the_interim_target_that_is_met(pm, target):
    assert f"interim target of {target}," in guidance.detail(pm)


def test_detail_uses_the_forecast_range():
    assert "above all four" in guidance.detail(76) and "low end" not in guidance.detail(76, 14, 90)
    assert "low end of the likely range, 49" in guidance.detail(78.4, 48.5, 116.3)
    assert guidance.detail(12, 8, 20) == "The high end of the likely range, 20, would be above it."


def test_usual_hours_finds_stretches_and_wraps_past_midnight():
    profile = [(1, h, 100.0) for h in range(24)]
    for h, v in {23: 10, 0: 10, 1: 10, 12: 50, 13: 50, 14: 50, 18: 200, 19: 200, 20: 200}.items():
        profile[h] = (1, h, float(v))
    u = guidance.usual_hours(profile, 1)
    assert (u["cleanest"], u["daytime"], u["worst"]) == (23, 12, 18)
    assert guidance.stretch(23) == "11 pm to 2 am" and guidance.stretch(10) == "10 am to 1 pm" and guidance.stretch(21) == "9 pm to midnight"
    with pytest.raises(ValueError, match="all 24 hours"):
        guidance.usual_hours(profile[:-1], 1)


def test_every_month_has_a_full_usual_day_and_december_matches_the_report(published):
    hours = published[3]["hours"]
    for month in range(1, 13):
        u = guidance.usual_hours(hours, month)
        assert u["mean"][u["cleanest"]] <= u["mean"][u["daytime"]] < u["mean"][u["worst"]]
    dec = guidance.usual_hours(hours, 12)
    assert (dec["cleanest"], dec["daytime"], dec["worst"]) == (3, 10, 18)
