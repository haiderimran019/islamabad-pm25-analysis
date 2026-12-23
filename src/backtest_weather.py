"""Part C: does weather make tomorrow's PM2.5 easier to predict? A rolling-origin backtest.

Part B used one train/test split and PM2.5 history only. This script fixes both:
  * Rolling origin. Every quarter from Jul 2021 the models are refitted on everything before
    that quarter and scored on the quarter itself, so each score is a real forecast.
  * Weather. Three versions that differ only in what they know about the weather:
      ridge_pm        PM2.5 history (the Part B model)
      ridge_weather   + airport observations up to the issue time (usable today)
      ridge_gfs       + the GFS forecast for tomorrow made a day earlier (usable today, 2024 on)
      ridge_ceiling   + the weather actually observed tomorrow. NOT a forecast: it shows the most
                        that better weather information could add with this kind of model.
  * boosted_weather checks whether a flexible model does better with the same inputs.
  * Every model is scored on the same days, and differences get a 95% interval from a
    block bootstrap (14-day blocks, because PM2.5 errors are correlated from day to day).

Also: a >150 µg/m³ alert (logistic regression, threshold chosen on past data only) and 80%
prediction intervals built from past out-of-sample errors.

Input : data/warehouse.duckdb (mart.forecast_features)
Output: reports/tables/backtest_*.csv
Usage : .venv/bin/python src/backtest_weather.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "warehouse.duckdb"
TAB = ROOT / "reports" / "tables"
FIRST_TEST = pd.Timestamp("2021-07-01")
ALERT = 150.0
SEED, BLOCK_DAYS, N_BOOT = 42, 14, 2000

PM = ["pm_today", "pm_evening", "pm_7d", "doy_sin", "doy_cos"]
WX = ["wx_temp_mean", "wx_temp_min", "wx_temp_range", "wx_rh_mean", "wx_wind_mean",
      "wx_wind_evening", "wx_visibility_mean", "wx_calm_share", "wx_fog_share", "wx_rain_share"]
NEXT = ["temp_mean", "temp_min", "temp_range", "rh_mean", "wind_mean", "rain_share"]
NEXTOBS, NEXTGFS = [f"nextobs_{c}" for c in NEXT], [f"nextgfs_{c}" for c in NEXT]
LOG_COLS = {"pm_today", "pm_evening", "pm_7d"}
MODELS = ["persistence", "ridge_pm", "ridge_weather", "boosted_weather", "ridge_gfs", "ridge_ceiling"]


def load_features() -> pd.DataFrame:
    with duckdb.connect(str(DB), read_only=True) as con:
        f = con.execute("SELECT * FROM mart.forecast_features ORDER BY issue_day").df()
    f["target_day"] = pd.to_datetime(f["target_day"])
    return f[f["target"].notna() & f["pm_today"].notna()].reset_index(drop=True)


def design(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    X = df[cols].astype(float).copy()
    for c in LOG_COLS & set(cols):
        X[c] = np.log1p(X[c])
    return X


class LogRidge:
    """Ridge on log PM2.5 with Duan smearing, the same recipe as Part B."""

    def __init__(self, cols: list[str]):
        self.cols = cols
        self.model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=1.0))

    def fit(self, df: pd.DataFrame) -> "LogRidge":
        X, y = design(df, self.cols), np.log1p(df["target"])
        self.model.fit(X, y)
        self.smear = float(np.mean(np.exp(y - self.model.predict(X))))
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return np.exp(self.model.predict(design(df, self.cols))) * self.smear - 1


def gfs_as_observed(past: pd.DataFrame, now: pd.DataFrame) -> pd.DataFrame | None:
    """Put GFS forecasts on the airport's scale using only earlier days, then use them as inputs.

    The model is trained on observed weather; a raw GFS value has its own bias (grid cell vs
    airport), so the mean difference over past days is removed first."""
    both = past.dropna(subset=NEXTGFS + NEXTOBS)
    if len(both) < 60:
        return None
    out = now.copy()
    for g, o in zip(NEXTGFS, NEXTOBS):
        out[o] = now[g] - (both[g] - both[o]).mean()
    out.loc[now[NEXTGFS].isna().any(axis=1), NEXTOBS] = np.nan
    return out


def choose_threshold(train: pd.DataFrame, make) -> float:
    """Pick the alert threshold on the last 365 days of training, by F2 (a miss costs more)."""
    cut = train["target_day"].max() - pd.Timedelta(days=365)
    a, b = train[train["target_day"] <= cut], train[train["target_day"] > cut]
    y = b["target"] > ALERT
    if (a["target"] > ALERT).sum() < 5 or y.sum() < 3:
        return 0.3
    p = make().fit(design(a, PM + WX), a["target"] > ALERT).predict_proba(design(b, PM + WX))[:, 1]
    grid = np.arange(0.05, 0.95, 0.05)
    f2 = [5 * ((p >= t) & y).sum() / max(4 * y.sum() + (p >= t).sum(), 1) for t in grid]
    return float(grid[int(np.argmax(f2))])


def backtest(f: pd.DataFrame) -> pd.DataFrame:
    starts = pd.date_range(FIRST_TEST, f["target_day"].max(), freq="QS")
    rows = []
    for start in starts:
        train = f[f["target_day"] < start]
        test = f[(f["target_day"] >= start) & (f["target_day"] < start + pd.DateOffset(months=3))]
        if test.empty:
            continue
        p = test[["target_day", "target_is_winter", "target"]].copy()
        p["fold"], p["n_train"] = start, len(train)
        p["persistence"] = test["pm_today"]
        p["ridge_pm"] = LogRidge(PM).fit(train).predict(test)
        p["ridge_weather"] = LogRidge(PM + WX).fit(train).predict(test)
        ceiling = LogRidge(PM + WX + NEXTOBS).fit(train)
        known = test[NEXTOBS].notna().all(axis=1)
        p["ridge_ceiling"] = np.where(known, ceiling.predict(test), np.nan)
        g = gfs_as_observed(train, test)
        p["ridge_gfs"] = np.nan if g is None else np.where(g[NEXTOBS].notna().all(axis=1), ceiling.predict(g), np.nan)
        gb = HistGradientBoostingRegressor(loss="absolute_error", max_iter=300, learning_rate=0.05,
                                           max_leaf_nodes=15, min_samples_leaf=20, random_state=SEED)
        p["boosted_weather"] = gb.fit(train[PM + WX], train["target"]).predict(test[PM + WX])

        def make():
            return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000))
        p["alert_threshold"] = choose_threshold(train, make)
        p["alert_prob"] = (make().fit(design(train, PM + WX), train["target"] > ALERT)
                           .predict_proba(design(test, PM + WX))[:, 1])
        rows.append(p)
    return pd.concat(rows, ignore_index=True)


def add_intervals(p: pd.DataFrame, model: str = "ridge_weather") -> pd.DataFrame:
    """80% interval for each fold from the log errors of all EARLIER folds."""
    p["lo80"], p["hi80"] = np.nan, np.nan
    err = np.log1p(p["target"]) - np.log1p(p[model])
    for fold in p["fold"].unique():
        past, now = p["fold"] < fold, p["fold"] == fold
        for season in (True, False):
            e, m = err[past & (p["target_is_winter"] == season)], now & (p["target_is_winter"] == season)
            if len(e) >= 60 and m.any():
                q = np.quantile(e, [0.1, 0.9])
                p.loc[m, "lo80"] = np.expm1(np.log1p(p.loc[m, model]) + q[0])
                p.loc[m, "hi80"] = np.expm1(np.log1p(p.loc[m, model]) + q[1])
    return p


def block_bootstrap_gain(p: pd.DataFrame, model: str, base: str) -> tuple[float, float, float]:
    """% reduction in MAE of `model` against `base`, with a 95% interval. Resamples 14-day blocks."""
    d = p.dropna(subset=[model, base])
    block = (d["target_day"] - d["target_day"].min()).dt.days // BLOCK_DAYS
    g = pd.DataFrame({"b": block, "m": (d[model] - d["target"]).abs(), "r": (d[base] - d["target"]).abs()}).groupby("b").sum()
    m, r = g["m"].to_numpy(), g["r"].to_numpy()
    idx = np.random.default_rng(SEED).integers(0, len(g), (N_BOOT, len(g)))
    gains = 1 - m[idx].sum(1) / r[idx].sum(1)
    return 1 - m.sum() / r.sum(), *np.quantile(gains, [0.025, 0.975])


def score(p: pd.DataFrame, models: list[str], window: str) -> pd.DataFrame:
    p = p.dropna(subset=models)
    out = []
    for subset, d in (("all days", p), ("winter", p[p.target_is_winter]), ("rest of year", p[~p.target_is_winter])):
        for m in models:
            e = d[m] - d["target"]
            gain, lo, hi = (0.0, 0.0, 0.0) if m == "persistence" else block_bootstrap_gain(d, m, "persistence")
            out.append({"window": window, "subset": subset, "model": m, "days": len(d), "MAE": e.abs().mean(),
                        "RMSE": np.sqrt((e ** 2).mean()), "bias": e.mean(),
                        "gain_vs_persistence": gain, "gain_lo95": lo, "gain_hi95": hi})
    return pd.DataFrame(out)


def alert_scores(p: pd.DataFrame) -> pd.DataFrame:
    y = p["target"] > ALERT
    rules = {"today > 150 (persistence)": p["persistence"] > ALERT,
             "ridge_weather forecast > 150": p["ridge_weather"] > ALERT,
             "alert model (threshold from past data)": p["alert_prob"] >= p["alert_threshold"]}
    return pd.DataFrame([{"rule": k, "days_over_150": int(y.sum()), "caught": int((v & y).sum()),
                          "hit_rate": (v & y).sum() / y.sum(), "false_alarms": int((v & ~y).sum()),
                          "precision": (v & y).sum() / max(v.sum(), 1)} for k, v in rules.items()])


def main() -> None:
    warnings.filterwarnings("ignore", message="Skipping features without any observed values")
    TAB.mkdir(parents=True, exist_ok=True)
    f = load_features()
    p = add_intervals(backtest(f))
    print(f"Backtest: {len(p):,} forecasts in {p.fold.nunique()} quarterly folds, "
          f"{p.target_day.min():%Y-%m-%d} .. {p.target_day.max():%Y-%m-%d}")

    long = [m for m in MODELS if m != "ridge_gfs"]
    s = pd.concat([score(p, long, "all folds"), score(p, MODELS, "GFS period")], ignore_index=True)
    s.round(4).to_csv(TAB / "backtest_scores.csv", index=False)
    for (w, sub), d in s.groupby(["window", "subset"], sort=False):
        print(f"\n{w}, {sub} ({d.days.iloc[0]:,} days)")
        for r in d.itertuples():
            print(f"  {r.model:<16} MAE {r.MAE:5.2f}  RMSE {r.RMSE:5.2f}  bias {r.bias:+5.1f}  "
                  f"gain {r.gain_vs_persistence:+6.1%} [{r.gain_lo95:+.1%}, {r.gain_hi95:+.1%}]")

    step = []
    print("\nWhat weather adds on top of the PM2.5-only model")
    for model in ("ridge_weather", "ridge_gfs"):
        for sub, d in (("all days", p), ("winter", p[p.target_is_winter])):
            g, lo, hi = block_bootstrap_gain(d, model, "ridge_pm")
            n = int(d[model].notna().sum())
            step.append({"comparison": f"{model} vs ridge_pm", "subset": sub, "days": n, "gain": g, "lo95": lo, "hi95": hi})
            print(f"  {model:<14} {sub:<9} {n:>5,} days  {g:+.1%} [{lo:+.1%}, {hi:+.1%}]")
    pd.DataFrame(step).round(4).to_csv(TAB / "backtest_weather_gain.csv", index=False)

    a = alert_scores(p)
    a.round(3).to_csv(TAB / "backtest_alerts.csv", index=False)
    print("\n>150 alerts\n" + a.round(2).to_string(index=False))
    iv = p.dropna(subset=["lo80"])
    cover = ((iv.target >= iv.lo80) & (iv.target <= iv.hi80)).mean()
    print(f"\n80% interval covered {cover:.1%} of {len(iv):,} days")
    pd.DataFrame([{"nominal": 0.8, "covered": round(cover, 4), "days": len(iv)}]).to_csv(TAB / "backtest_interval_coverage.csv", index=False)
    num = p.select_dtypes("number").columns
    p[num] = p[num].round(3)
    p.drop(columns=["n_train"]).to_csv(TAB / "backtest_predictions.csv", index=False)


if __name__ == "__main__":
    main()
