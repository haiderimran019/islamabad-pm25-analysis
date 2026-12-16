"""Part B: can we predict tomorrow's PM2.5 one day ahead?

Set-up
  * Forecast is issued at the END of local day D (after 23:59 Asia/Karachi),
    using only hourly data up to then. Target = daily mean PM2.5 of day D+1.
  * Only good days (>= 18 real hours) are used as targets.
  * Time-based split (no shuffling): train on targets up to 2023-06-30,
    test on targets from 2023-07-01 to 2026-02-16 (3 winters never seen in training).
  * All models are scored on exactly the same test days.

Models
  persistence   tomorrow = today's mean
  seasonal      tomorrow = training-period average for tomorrow's calendar month
  linear        ridge regression on log PM2.5 (today, evening, 7-day mean, season)
  boosted       gradient-boosted trees on all features (handles missing values)

Input : data/processed/pm25_8634_hourly.parquet
Output: reports/tables/forecast_*.csv, reports/figures/04-05_*.png
Usage : .venv/bin/python src/predict_next_day.py
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: E402
from sklearn.linear_model import Ridge  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "processed" / "pm25_8634_hourly.parquet"
TAB, FIG = ROOT / "reports" / "tables", ROOT / "reports" / "figures"
TZ = "Asia/Karachi"
GOOD_DAY_HOURS = 18
SPLIT = pd.Timestamp("2023-07-01")
WINTER = [11, 12, 1, 2]
BANDS = [0, 35, 75, 150, np.inf]
BAND_NAMES = ["≤35", "35–75", "75–150", ">150"]
SEED = 42

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def daily_table() -> pd.DataFrame:
    h = pd.read_parquet(DATA)
    h = h[h["value_ugm3"].notna() & ~h["flag"].str.contains("negative|impossible")].copy()
    loc = pd.to_datetime(h["hour_start_local"]).dt.tz_convert(TZ)
    h["day"] = loc.dt.tz_localize(None).dt.normalize()
    h["hour"] = loc.dt.hour
    g = h.groupby("day")
    d = pd.DataFrame({
        "mean": g["value_ugm3"].mean(),
        "hours": g.size(),
        "evening": h[h["hour"] >= 18].groupby("day")["value_ugm3"].mean(),   # 18:00-23:59
        "late": h[h["hour"] >= 21].groupby("day")["value_ugm3"].mean(),      # 21:00-23:59
        "max": g["value_ugm3"].max(),
    })
    d = d.reindex(pd.date_range(d.index.min(), d.index.max(), freq="D"))
    d.loc[d["hours"].fillna(0) < GOOD_DAY_HOURS, ["mean", "max"]] = np.nan
    return d


def build_features(d: pd.DataFrame) -> pd.DataFrame:
    f = pd.DataFrame(index=d.index)                    # row = issue day D
    f["pm_today"] = d["mean"]
    f["pm_yesterday"] = d["mean"].shift(1)
    f["pm_3d"] = d["mean"].rolling(3, min_periods=2).mean()
    f["pm_7d"] = d["mean"].rolling(7, min_periods=4).mean()
    f["pm_evening"] = d["evening"]
    f["pm_late"] = d["late"]
    f["max_today"] = d["max"]
    f["change_1d"] = f["pm_today"] - f["pm_yesterday"]
    tomorrow = d.index + pd.Timedelta(days=1)
    doy = tomorrow.day_of_year
    f["doy_sin"], f["doy_cos"] = np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)
    f["month_tomorrow"] = tomorrow.month
    f["target_day"] = tomorrow
    f["target"] = d["mean"].shift(-1)                  # D+1 daily mean
    return f


def metrics(y, p) -> dict:
    e = p - y
    return {"MAE": np.mean(np.abs(e)), "RMSE": np.sqrt(np.mean(e ** 2)),
            "bias": np.mean(e), "R2": 1 - np.sum(e ** 2) / np.sum((y - y.mean()) ** 2)}


def style(ax, title, ylabel):
    ax.set_title(title, loc="left", color=INK, fontsize=12, pad=12)
    ax.set_ylabel(ylabel, color=INK2, fontsize=9)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)


def main() -> None:
    TAB.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    d = daily_table()
    f = build_features(d)
    f = f[f["target"].notna() & f["pm_today"].notna()]   # same rows for every model
    train, test = f[f["target_day"] < SPLIT], f[f["target_day"] >= SPLIT]
    print(f"Forecast pairs (good today -> good tomorrow): {len(f):,}")
    print(f"  train: {len(train):,} ({train.target_day.min():%Y-%m-%d} .. {train.target_day.max():%Y-%m-%d}), "
          f"winter days {int(train.month_tomorrow.isin(WINTER).sum())}")
    print(f"  test : {len(test):,} ({test.target_day.min():%Y-%m-%d} .. {test.target_day.max():%Y-%m-%d}), "
          f"winter days {int(test.month_tomorrow.isin(WINTER).sum())}")

    preds = pd.DataFrame(index=test.index)
    preds["actual"] = test["target"]
    preds["persistence"] = test["pm_today"]
    clim = train.groupby("month_tomorrow")["target"].mean()
    preds["seasonal"] = test["month_tomorrow"].map(clim)

    lin_cols = ["pm_today", "pm_evening", "pm_7d", "doy_sin", "doy_cos"]
    lin_tr = train.dropna(subset=lin_cols)
    lin = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
    X = lambda df: np.column_stack([np.log1p(df[c]) if c.startswith("pm") else df[c] for c in lin_cols])
    lin.fit(X(lin_tr), np.log1p(lin_tr["target"]))
    te_filled = test[lin_cols].fillna({"pm_evening": test["pm_today"], "pm_7d": test["pm_today"]})
    # log-model back-transform with smearing correction (Duan) for the mean
    smear = np.mean(np.expm1(np.log1p(lin_tr["target"]) - lin.predict(X(lin_tr))) + 1)
    preds["linear"] = np.expm1(lin.predict(X(te_filled))) * smear

    gb_cols = ["pm_today", "pm_yesterday", "pm_3d", "pm_7d", "pm_evening", "pm_late",
               "max_today", "change_1d", "doy_sin", "doy_cos"]
    gb = HistGradientBoostingRegressor(loss="absolute_error", max_iter=300, learning_rate=0.05,
                                       max_leaf_nodes=15, min_samples_leaf=20, random_state=SEED)
    gb.fit(train[gb_cols], train["target"])
    preds["boosted"] = gb.predict(test[gb_cols])

    models = ["persistence", "seasonal", "linear", "boosted"]
    winter = test["month_tomorrow"].isin(WINTER)
    rows = []
    for m in models:
        for label, mask in (("all test days", slice(None)), ("winter test days", winter),
                            ("rest of year", ~winter)):
            r = metrics(preds.loc[mask, "actual"].to_numpy(), preds.loc[mask, m].to_numpy())
            rows.append({"model": m, "subset": label, **r})
    res = pd.DataFrame(rows)
    pmae = res[res.model == "persistence"].set_index("subset")["MAE"]
    res["skill_vs_persistence"] = 1 - res["MAE"] / res["subset"].map(pmae)
    res.round(3).to_csv(TAB / "forecast_scores.csv", index=False)
    print("\nSCORES (µg/m³; skill = % less error than 'tomorrow = today')")
    for label in ("all test days", "winter test days", "rest of year"):
        print(f"  {label}")
        for _, r in res[res.subset == label].iterrows():
            print(f"    {r['model']:<12} MAE {r['MAE']:6.1f}  RMSE {r['RMSE']:6.1f}  bias {r['bias']:+6.1f}  "
                  f"R² {r['R2']:5.2f}  skill {r['skill_vs_persistence']:+5.0%}")

    # Category view: does the forecast put tomorrow in the right band?
    print("\nBANDS (≤35, 35–75, 75–150, >150 µg/m³)")
    cat = lambda s: pd.cut(s, BANDS, labels=BAND_NAMES)
    a = cat(preds["actual"])
    band_rows = []
    for m in models:
        p = cat(preds[m])
        exact = (p == a).mean()
        within = (abs(p.cat.codes - a.cat.codes) <= 1).mean()
        hi_a, hi_p = preds["actual"] > 75, preds[m] > 75
        vh_a, vh_p = preds["actual"] > 150, preds[m] > 150
        r = {"model": m, "right_band": exact, "within_one_band": within,
             "hit_rate_>75": (hi_a & hi_p).sum() / hi_a.sum(),
             "false_alarm_>75": (hi_p & ~hi_a).sum() / max(hi_p.sum(), 1),
             "hit_rate_>150": (vh_a & vh_p).sum() / max(vh_a.sum(), 1),
             "n_>150_actual": int(vh_a.sum())}
        band_rows.append(r)
        print(f"  {m:<12} right band {exact:5.0%}  within one band {within:5.0%}  "
              f">75 caught {r['hit_rate_>75']:5.0%} (false alarms {r['false_alarm_>75']:4.0%})  "
              f">150 caught {r['hit_rate_>150']:5.0%} of {r['n_>150_actual']}")
    pd.DataFrame(band_rows).round(3).to_csv(TAB / "forecast_bands.csv", index=False)
    print("  actual test days per band:", a.value_counts().reindex(BAND_NAMES).to_dict())

    # Biggest misses for the best model
    best = res[res.subset == "all test days"].sort_values("MAE").iloc[0]["model"]
    miss = preds.assign(error=preds[best] - preds["actual"])
    miss.index = test["target_day"].dt.strftime("%Y-%m-%d")
    big = miss.reindex(miss["error"].abs().sort_values(ascending=False).index).head(8)
    print(f"\nLARGEST MISSES ({best}), target day: actual vs forecast")
    print(big[["actual", "persistence", best, "error"]].round(0).to_string())
    preds.round(1).assign(target_day=test["target_day"]).to_csv(TAB / "forecast_test_predictions.csv", index=False)

    # Chart 4: MAE by model, winter vs rest
    fig, ax = plt.subplots(figsize=(9, 4.4), dpi=150)
    x = np.arange(len(models))
    for k, (label, c) in enumerate((("winter test days", ORANGE), ("rest of year", BLUE))):
        v = res[res.subset == label].set_index("model").loc[models, "MAE"]
        bars = ax.bar(x + (k - 0.5) * 0.36, v, width=0.34, color=c, edgecolor="white", linewidth=2,
                      label=label.replace(" test days", "").capitalize() + (" (Nov–Feb)" if k == 0 else " (Mar–Oct)"))
        for b, val in zip(bars, v):
            ax.text(b.get_x() + b.get_width() / 2, val + 0.8, f"{val:.0f}", ha="center", fontsize=8.5, color=INK)
    names = {"persistence": "Tomorrow = today", "seasonal": "Month average",
             "linear": "Linear model", "boosted": "Boosted trees"}
    ax.set_xticks(x, [names[m] for m in models])
    ax.legend(frameon=False, fontsize=9, labelcolor=INK, loc="upper right")
    style(ax, "Next-day forecast error (lower is better)", "Mean absolute error, µg/m³")
    ax.text(0, -0.16, f"Test period {test.target_day.min():%b %Y} – {test.target_day.max():%b %Y}, "
            f"{len(test):,} days, never used in training.", transform=ax.transAxes, fontsize=7.5, color=INK2)
    fig.tight_layout()
    fig.savefig(FIG / "04_forecast_error_by_model.png")
    plt.close(fig)

    # Chart 5: one winter, actual vs best model vs persistence
    w = preds.assign(day=test["target_day"].to_numpy()).set_index("day")
    w = w.loc["2024-11-01":"2025-02-28"].asfreq("D")
    fig, ax = plt.subplots(figsize=(9, 4.4), dpi=150)
    ax.plot(w.index, w["actual"], color=INK, linewidth=2, label="Actual")
    ax.plot(w.index, w[best], color=ORANGE, linewidth=2, label=f"Forecast ({names[best].lower()})")
    ax.plot(w.index, w["persistence"], color=BLUE, linewidth=1.2, linestyle=(0, (4, 3)),
            label="Tomorrow = today")
    ax.legend(frameon=False, fontsize=9, labelcolor=INK, loc="upper left")
    style(ax, "Winter 2024-25: forecasts follow the trend but lag sudden jumps",
          "Daily mean PM2.5, µg/m³")
    ax.text(0, -0.16, "Gaps = days without a good forecast pair (missing data).",
            transform=ax.transAxes, fontsize=7.5, color=INK2)
    fig.tight_layout()
    fig.savefig(FIG / "05_forecast_winter_2024_25.png")
    plt.close(fig)
    print(f"\nBest model on all test days: {best}. Charts and tables saved.")


if __name__ == "__main__":
    main()
