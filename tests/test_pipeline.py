"""Tests for the weather cleaning, the SQL marts and the backtest.

They run on the processed files in the repository, so they need no API key and no network."""
import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import backtest_weather as bt  # noqa: E402
import build_warehouse  # noqa: E402
import download_weather  # noqa: E402
import predict_next_day  # noqa: E402


@pytest.fixture(scope="session")
def con():
    os.chdir(ROOT)
    with duckdb.connect() as c:
        build_warehouse.run_models(c)
        yield c


@pytest.fixture(scope="session")
def features(con):
    f = con.execute("SELECT * FROM mart.forecast_features ORDER BY issue_day").df()
    f["target_day"] = pd.to_datetime(f["target_day"])
    return f


def test_every_sql_data_test_passes(con):
    assert {k: v for k, v in build_warehouse.run_tests(con).items() if v} == {}


def test_data_tests_can_fail(con):
    """A check that never fails proves nothing: break the data and expect a failure."""
    con.execute("BEGIN")
    con.execute("INSERT INTO core.fct_pm25_hourly SELECT * FROM core.fct_pm25_hourly LIMIT 1")
    assert build_warehouse.run_tests(con)["unique_pm25_hour"] == 1
    con.execute("ROLLBACK")


def test_sql_features_match_the_pandas_version(features):
    """The SQL marts and predict_next_day.py define the same features independently."""
    old = predict_next_day.build_features(predict_next_day.daily_table())
    new = features.set_index(features["target_day"] - pd.Timedelta(days=1))
    days = old.index.intersection(new.index)
    assert len(days) > 2400
    for col in ["pm_today", "pm_yesterday", "pm_3d", "pm_7d", "pm_evening", "pm_late", "max_today", "target"]:
        np.testing.assert_allclose(new.loc[days, col].astype(float), old.loc[days, col], atol=1e-6, err_msg=col)


def test_usable_models_never_see_observed_tomorrow():
    assert not [c for c in bt.PM + bt.WX if c.startswith("next")]


def test_future_values_do_not_change_a_forecast(features):
    """Corrupt everything after a cut-off: forecasts issued before it must not move."""
    f = features[features.target.notna() & features.pm_today.notna()]
    train = f[f.target_day < "2023-01-01"]
    test = f[(f.target_day >= "2023-01-01") & (f.target_day < "2023-02-01")]
    tampered = test.copy()
    tampered[bt.NEXTOBS] = 999.0
    tampered["target"] = 999.0
    model = bt.LogRidge(bt.PM + bt.WX).fit(train)
    np.testing.assert_array_equal(model.predict(test), model.predict(tampered))


def test_metar_cleaning_rejects_impossible_values_and_repeats():
    raw = pd.DataFrame({
        "valid": ["2024-01-01 00:00", "2024-01-01 00:00", "2024-01-01 00:30", "2024-01-01 01:00"],
        "tmpc": ["5", "5", "99", "7"], "dwpc": ["4"] * 4, "relh": ["90"] * 4,
        "sknt": ["10"] * 4, "vsby": ["1"] * 4, "wxcodes": ["FG", "FG", None, "-RA"]})
    h, rejected = download_weather.clean_metar(raw)
    assert rejected["temp_c"] == 1 and rejected["duplicate_reports"] == 1
    assert h.temp_c.tolist() == [5, 7]
    assert h.wind_ms.iloc[0] == pytest.approx(5.144, abs=0.001)
    assert h.fog.tolist() == [True, False] and h.rain.tolist() == [False, True]


def test_bootstrap_gain_is_zero_for_identical_models_and_positive_for_better():
    days = pd.date_range("2024-01-01", periods=200)
    y = pd.Series(np.linspace(20, 120, 200))
    p = pd.DataFrame({"target_day": days, "target": y, "base": y + 10, "same": y + 10, "better": y + 5})
    assert bt.block_bootstrap_gain(p, "same", "base") == (0, 0, 0)
    assert bt.block_bootstrap_gain(p, "better", "base")[0] == pytest.approx(0.5)


def test_published_scores_match_the_published_predictions():
    """The README quotes backtest_scores.csv; recompute one line of it from the predictions."""
    p = pd.read_csv(ROOT / "reports/tables/backtest_predictions.csv")
    s = pd.read_csv(ROOT / "reports/tables/backtest_scores.csv")
    d = p.dropna(subset=bt.MODELS)
    row = s[(s.window == "GFS period") & (s.subset == "all days") & (s.model == "ridge_gfs")].iloc[0]
    assert len(d) == row.days
    assert (d.ridge_gfs - d.target).abs().mean() == pytest.approx(row.MAE, abs=0.001)
