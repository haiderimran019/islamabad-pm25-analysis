"""Tests for the daily job. No network: downloads are not exercised here, the logic around them is."""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import build_warehouse  # noqa: E402
import live  # noqa: E402


@pytest.fixture(scope="module")
def ref():
    os.chdir(ROOT)
    build_warehouse.main()
    return live.reference()


@pytest.fixture(scope="module")
def daily():
    return live.read_state(live.STATE / "sensor_daily.csv")


def raw(day="2026-12-10", hours=24, sensor="6135304", value=50.0, **kw):
    end = pd.date_range(f"{day} 01:00", periods=hours, freq="h", tz=live.TZ)      # stamps mark the end of the hour
    return pd.DataFrame({"location_id": sensor, "parameter": "pm25", "datetime": [t.isoformat() for t in end], "value": str(value)} | kw)


def test_midnight_stamp_belongs_to_the_day_before():
    d = live.daily_means(raw())
    assert d.to_dict("records") == [{"day": "2026-12-10", "sensor": "6135304", "pm25": 50.0, "hours": 24}]


def test_short_days_bad_values_and_other_pollutants_are_left_out():
    assert live.daily_means(raw(hours=17)).empty
    bad = raw()
    bad.loc[:9, "value"] = ["-5", "5000", "", "x", "-1", "-1", "-1", "-1", "-1", "-1"]
    assert live.daily_means(bad).empty                                            # 14 valid hours are left
    assert live.daily_means(raw(parameter="pm1")).empty


def test_repeated_hours_do_not_count_twice():
    assert live.daily_means(pd.concat([raw(hours=12), raw(hours=12)])).empty


def test_loading_twice_changes_nothing_and_a_corrected_day_replaces_the_old_one():
    a = live.daily_means(pd.concat([raw(), raw("2026-12-11")]))
    assert live.upsert(a, a).equals(a)
    b = live.upsert(a, live.daily_means(raw(value=80)))
    assert len(b) == 2 and b.loc[b["day"] == "2026-12-10", "pm25"].item() == 80


def test_calibration_recovers_a_known_relationship():
    days = pd.date_range("2025-06-01", periods=80)
    truth = pd.Series(np.random.default_rng(0).uniform(10, 200, 80), index=days)
    wide = pd.DataFrame({s: (truth / 1.5) ** (1 / 0.8) for s in live.SENSORS})
    np.testing.assert_allclose(live.Calibration(wide, truth).apply(wide), truth, rtol=1e-6)


def test_one_sensor_alone_is_not_enough(ref, daily):
    wide = live.pivot(daily)
    cal = live.Calibration(wide, ref[0])
    alone = wide.copy()
    alone.iloc[:, 1:] = np.nan
    assert cal.apply(alone).isna().all() and cal.apply(wide).notna().sum() > 300


@pytest.mark.parametrize("gap", [1, 5])
def test_features_never_see_the_days_inside_the_gap(ref, gap):
    pm, obs, _ = ref
    pm = pm[pm.index >= "2024-01-01"].asfreq("D")
    target = pd.Timestamp("2025-01-15")
    changed = pm.copy()
    changed[changed.index > target - pd.Timedelta(days=gap)] = 999.0
    cols = ["pm_last", "pm_7d"]
    a, b = (live.features(x, gap, obs).loc[target, cols] for x in (pm, changed))
    pd.testing.assert_series_equal(a, b)
    changed[target - pd.Timedelta(days=gap)] = 999.0
    assert live.features(changed, gap, obs).loc[target, "pm_last"] == 999.0


@pytest.fixture(scope="module")
def tomorrow():
    return pd.DataFrame([[10, 5, 12, 60, 1.5, 0.0]], columns=live.WEATHER, index=[pd.Timestamp("2026-12-24")], dtype=float)


def test_a_forecast_is_issued_once_and_never_rewritten(ref, daily, tomorrow):
    pm, _ = live.extended(ref[0], daily)
    now = pd.Timestamp("2026-12-23T14:30Z")
    log = live.issue(pd.DataFrame(columns=live.LOG), pm, *ref, tomorrow, now)
    row = log.iloc[0]
    assert (row["target_day"], row["last_data_day"], row["gap_days"]) == ("2026-12-24", "2026-12-19", 5)
    assert row["lo80"] < row["forecast"] < row["hi80"]
    again = live.issue(log, pm * 3, *ref, tomorrow, now + pd.Timedelta(hours=2))
    pd.testing.assert_frame_equal(again, log)


def test_it_refuses_to_forecast_on_old_data(ref, daily, tomorrow):
    pm, _ = live.extended(ref[0], daily)
    with pytest.raises(SystemExit, match="data that old"):
        live.issue(pd.DataFrame(columns=live.LOG), pm[pm.index < "2026-12-10"], *ref, tomorrow, pd.Timestamp("2026-12-23T14:30Z"))


def test_the_model_never_trains_on_the_sensors(ref, daily):
    """The replay is only a fair test if training stops where the reference monitor does."""
    pm, _ = live.extended(ref[0], daily)
    assert ref[0].index[-1] < pd.Timestamp("2026-02-17") < pm.index[-1]
    replayed = pd.read_csv(live.TAB / "live_replay_predictions.csv")["target_day"]
    assert replayed.min() > f"{ref[0].index[-1]:%Y-%m-%d}"
