"""Part A: when is Islamabad's PM2.5 worst?

Input : data/processed/pm25_8634_hourly.parquet  (built by build_hourly.py)
Output: tables printed to screen, CSVs in reports/tables/, charts in reports/figures/

Rules
  * Real hour   = a value that is present and not flagged negative/impossible.
  * Good day    = local (Asia/Karachi) day with >= 18 real hours; its daily mean
                  is the mean of its real hours.
  * Month view  = for each year-month with >= 15 good days, the mean of daily
                  means; then each calendar month is averaged across years with
                  equal weight per year (so well-covered years don't dominate).
  * Thresholds  = 15 µg/m³ (WHO 2021 24-hour guideline) and 35 µg/m³
                  (US EPA 24-hour standard), plus 75 and 150 for "very high" days.
Usage: .venv/bin/python src/analysis_when_worst.py
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "processed" / "pm25_8634_hourly.parquet"
TAB = ROOT / "reports" / "tables"
FIG = ROOT / "reports" / "figures"
TZ = "Asia/Karachi"
GOOD_DAY_HOURS = 18
MIN_DAYS_PER_MONTH = 15
WINTER = [11, 12, 1, 2]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
THRESHOLDS = [15, 35, 75, 150]

# Chart styling (dataviz reference palette, light mode, static PNG)
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID, AXIS, MUTED = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#b0b0b0"
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    h = pd.read_parquet(DATA)
    bad = h["flag"].str.contains("negative|impossible")
    h = h[h["value_ugm3"].notna() & ~bad].copy()
    h["local"] = pd.to_datetime(h["hour_start_local"]).dt.tz_convert(TZ)
    h["day"] = h["local"].dt.tz_localize(None).dt.normalize()
    h["hour"] = h["local"].dt.hour
    h["month"] = h["local"].dt.month
    d = h.groupby("day")["value_ugm3"].agg(mean="mean", hours="size")
    d = d[d["hours"] >= GOOD_DAY_HOURS].copy()
    d["year"], d["month"] = d.index.year, d.index.month
    d["weekday"] = d.index.day_of_week
    d["ym"] = d.index.to_period("M")
    # winter season label: Nov-Dec belong to the winter starting that year
    d["winter"] = np.where(d["month"].isin(WINTER),
                           np.where(d["month"] >= 11, d["year"], d["year"] - 1), -1)
    return h, d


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
    h, d = load()
    print(f"Real hours: {len(h):,}  ({h['local'].min():%Y-%m-%d} .. {h['local'].max():%Y-%m-%d} local)")
    print(f"Good days : {len(d):,}  ({d.index.min():%Y-%m-%d} .. {d.index.max():%Y-%m-%d})")

    # ---- 1. By calendar month -------------------------------------------------
    ym = d.groupby("ym")["mean"].agg(mean="mean", days="size")
    ym = ym[ym["days"] >= MIN_DAYS_PER_MONTH]
    ym["year"], ym["month"] = ym.index.year, ym.index.month
    mon = ym.groupby("month")["mean"].agg(mean="mean", years="size", low="min", high="max")
    mon["median_daily"] = d.groupby("month")["mean"].median()
    mon["good_days"] = d.groupby("month").size()
    for t in THRESHOLDS:
        mon[f"pct_days_over_{t}"] = d.groupby("month")["mean"].apply(lambda s: (s > t).mean() * 100)
    mon.index = [MONTHS[i - 1] for i in mon.index]
    mon.round(1).to_csv(TAB / "by_month.csv")
    print("\n1) BY CALENDAR MONTH (µg/m³; mean = average of yearly monthly means)")
    print(mon[["mean", "low", "high", "years", "good_days", "median_daily",
               "pct_days_over_35", "pct_days_over_75"]].round(1).to_string())

    # ---- 2. By year and by winter --------------------------------------------
    heat = ym.pivot(index="year", columns="month", values="mean").reindex(columns=range(1, 13))
    heat.columns = MONTHS
    heat.round(1).to_csv(TAB / "year_month_mean.csv")
    print("\n2a) MONTHLY MEAN BY YEAR (blank = fewer than 15 good days)")
    print(heat.round(0).to_string(na_rep="  -"))
    w = d[d["winter"] >= 0].groupby("winter")["mean"].agg(
        mean="mean", median="median", good_days="size",
        pct_over_75=lambda s: (s > 75).mean() * 100)
    w.index = [f"{y}-{str(y + 1)[2:]}" for y in w.index]
    w["possible_days"] = [
        len(pd.date_range(f"{y[:4]}-11-01", f"{int(y[:4]) + 1}-02-28")) +
        (1 if pd.Timestamp(f"{int(y[:4]) + 1}-01-01").is_leap_year else 0) for y in w.index]
    w.round(1).to_csv(TAB / "by_winter.csv")
    print("\n2b) WINTER SEASONS (Nov-Feb)")
    print(w.round(1).to_string())

    # ---- 3. By hour of day ----------------------------------------------------
    h["season"] = np.where(h["month"].isin(WINTER), "Winter (Nov-Feb)", "Rest of year (Mar-Oct)")
    hr = h.groupby(["season", "hour"])["value_ugm3"].agg(["mean", "median", "size"]).unstack(0)
    hr.round(1).to_csv(TAB / "by_hour.csv")
    print("\n3) BY LOCAL HOUR (mean µg/m³)")
    print(hr["mean"].round(0).T.to_string())
    for s in hr["mean"].columns:
        col = hr["mean"][s]
        print(f"   {s}: peak {col.idxmax():02d}:00 ({col.max():.0f}), lowest {col.idxmin():02d}:00 "
              f"({col.min():.0f}), peak/low ratio {col.max() / col.min():.1f}x")

    # ---- 4. By weekday (anomaly vs. its own month, removes season effects) ----
    d["anom"] = d["mean"] - d.groupby("ym")["mean"].transform("mean")
    wk = d.groupby("weekday")["anom"].agg(["mean", "std", "size"])
    wk["se"] = wk["std"] / np.sqrt(wk["size"])
    wk.index = WEEKDAYS
    wk.round(2).to_csv(TAB / "by_weekday.csv")
    print("\n4) BY WEEKDAY (difference from that month's average, µg/m³ ± 1 standard error)")
    for day, r in wk.iterrows():
        print(f"   {day}: {r['mean']:+5.1f} ± {r['se']:.1f}  (n={int(r['size'])})")

    # ---- 5. Worst days and threshold summary ---------------------------------
    worst = d.sort_values("mean", ascending=False).head(15)[["mean", "hours"]]
    worst.index = worst.index.strftime("%Y-%m-%d (%a)")
    worst.round(1).to_csv(TAB / "worst_days.csv")
    print("\n5a) 15 WORST DAYS (daily mean µg/m³, real hours)")
    print(worst.round(0).to_string())
    print("\n5b) SHARE OF ALL GOOD DAYS ABOVE EACH LEVEL")
    for t in THRESHOLDS:
        n = int((d["mean"] > t).sum())
        print(f"   > {t:>3} µg/m³: {n:,} of {len(d):,} days ({n / len(d):.0%})")
    worst_mon = d.loc[d["mean"] > 150, "month"].value_counts().sort_index()
    print("   days > 150 by month:", {MONTHS[m - 1]: int(n) for m, n in worst_mon.items()})

    # ---- Charts ----------------------------------------------------------------
    # A. Monthly bars with each year's monthly mean as dots
    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=150)
    order = list(range(1, 13))
    vals = [mon.loc[MONTHS[m - 1], "mean"] for m in order]
    ax.bar(range(12), vals, width=0.62, color=[ORANGE if m in WINTER else BLUE for m in order],
           edgecolor="white", linewidth=2, zorder=2)
    for i, m in enumerate(order):
        ys = ym.loc[ym["month"] == m, "mean"].to_numpy()
        ax.scatter(np.full(len(ys), i) + np.linspace(-0.15, 0.15, len(ys)), ys, s=14,
                   color="white", edgecolor=INK2, linewidth=0.8, zorder=3)
        ax.text(i, 4, f"{vals[i]:.0f}", ha="center", va="bottom", fontsize=8.5,
                color="white", fontweight="bold", zorder=4)
    ax.axhline(15, color=INK, linewidth=1, linestyle=(0, (4, 3)), zorder=3, alpha=0.6)
    ax.set_xticks(range(12), MONTHS)
    style(ax, "PM2.5 by month: Dec-Jan is about 4x the August low",
          "Average of daily means, µg/m³")
    ax.text(0, -0.2, "Bars: average across years (equal weight); orange = Nov-Feb. Dots: each year's "
            "monthly mean (months with ≥15 good days).\nDashed line: WHO 24-hour guideline, 15 µg/m³. "
            "US Embassy monitor, Islamabad, May 2019 to Feb 2026.",
            transform=ax.transAxes, fontsize=7.5, color=INK2, va="top")
    fig.tight_layout()
    fig.savefig(FIG / "01_by_month.png")
    plt.close(fig)

    # B. Hour of day, two seasons
    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=150)
    for s, c in (("Winter (Nov-Feb)", ORANGE), ("Rest of year (Mar-Oct)", BLUE)):
        y = hr["mean"][s]
        ax.plot(y.index, y.values, color=c, linewidth=2, marker="o", markersize=4, zorder=3)
        ax.text(23.3, y.iloc[-1], s, va="center", fontsize=8.5, color=INK)
        ax.annotate(f"{y.max():.0f} at {y.idxmax():02d}:00", (y.idxmax(), y.max()),
                    xytext=(0, 8), textcoords="offset points", ha="center", fontsize=8, color=INK2)
        if s.startswith("Winter"):
            am = y.loc[5:11]
            ax.annotate(f"{am.max():.0f} at {am.idxmax():02d}:00", (am.idxmax(), am.max()),
                        xytext=(0, 8), textcoords="offset points", ha="center", fontsize=8, color=INK2)
    ax.set_xticks(range(0, 24, 2), [f"{x:02d}:00" for x in range(0, 24, 2)])
    ax.set_xlim(-0.5, 28)
    ax.set_ylim(0, 170)
    style(ax, "PM2.5 by hour of day: worst at 7 pm, and in winter also at 8 am",
          "Average hourly PM2.5, µg/m³")
    ax.text(0, -0.16, "Local time (Asia/Karachi). Hour labels mark the start of each hour.",
            transform=ax.transAxes, fontsize=7.5, color=INK2)
    fig.tight_layout()
    fig.savefig(FIG / "02_by_hour.png")
    plt.close(fig)

    # C. Year x month heatmap (sequential blue, grey = not enough data)
    fig, ax = plt.subplots(figsize=(9, 3.9), dpi=150)
    bounds = [0, 25, 40, 55, 75, 100, 130, 500]
    cmap = matplotlib.colors.ListedColormap(SEQ)
    norm = matplotlib.colors.BoundaryNorm(bounds, cmap.N)
    ax.set_facecolor("#f2f2f2")
    ax.imshow(heat.to_numpy(dtype=float), cmap=cmap, norm=norm, aspect="auto")
    for (i, j), v in np.ndenumerate(heat.to_numpy(dtype=float)):
        if not np.isnan(v):
            ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7.5,
                    color="white" if v >= 75 else INK)
    ax.set_xticks(range(12), MONTHS)
    ax.set_yticks(range(len(heat.index)), heat.index)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xticks(np.arange(-0.5, 12), minor=True)
    ax.set_yticks(np.arange(-0.5, len(heat.index)), minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.tick_params(which="minor", length=0)
    ax.set_title("Monthly mean PM2.5 (µg/m³) by year: the winter peak repeats every year",
                 loc="left", color=INK, fontsize=12, pad=12)
    ax.text(0, -0.14, "Grey = fewer than 15 good days that month. Darker = worse.",
            transform=ax.transAxes, fontsize=7.5, color=INK2)
    fig.tight_layout()
    fig.savefig(FIG / "03_year_month_heatmap.png")
    plt.close(fig)
    print(f"\nCharts saved to {FIG.relative_to(ROOT)}/, tables to {TAB.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
