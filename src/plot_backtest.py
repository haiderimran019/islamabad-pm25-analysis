"""Static charts for Part C, in the same style as Parts A and B.

Input : reports/tables/backtest_*.csv, data/warehouse.duckdb
Output: reports/figures/06_weather_gain.png, 07_winter_wind.png
Usage : uv run src/plot_backtest.py
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from charts import AXIS, BLUE, GRID, INK, INK2, plt, style

ROOT = Path(__file__).resolve().parent.parent
TAB, FIG = ROOT / "reports" / "tables", ROOT / "reports" / "figures"

NAMES = {"ridge_pm": "PM2.5 history only", "ridge_weather": "+ airport weather today",
         "ridge_gfs": "+ weather forecast for tomorrow", "ridge_ceiling": "Ceiling: tomorrow's real weather"}


def gain_chart() -> None:
    s = pd.read_csv(TAB / "backtest_scores.csv")
    s = s[(s.window == "GFS period") & (s.subset == "all days")].set_index("model").loc[list(NAMES)]
    fig, ax = plt.subplots(figsize=(9, 3.6), dpi=150)
    for i, (m, r) in enumerate(s.iterrows()):
        c = "#8a8a8a" if m == "ridge_ceiling" else BLUE
        ax.plot([100 * r.gain_lo95, 100 * r.gain_hi95], [i, i], color=c, linewidth=2)
        ax.plot(100 * r.gain_vs_persistence, i, "o", color=c, markersize=9)
        ax.text(100 * r.gain_hi95 + 0.6, i, f"{r.gain_vs_persistence:.1%}", va="center", fontsize=9.5, color=INK)
    style(ax, "A weather forecast for tomorrow makes tomorrow's PM2.5 easier to predict", "")
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_yticks(range(len(s)), [NAMES[m] for m in s.index], color=INK)
    ax.set_xlim(0, 30)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    ax.axvline(0, color=AXIS, linewidth=1)
    ax.set_ylim(3.5, -0.5)
    ax.text(0, -0.2, f"Less error than \"tomorrow = today\", with 95% intervals. {int(s.days.iloc[0])} days, "
            "Apr 2024 – Feb 2026.\nEach forecast comes from a model trained on earlier quarters only.",
            transform=ax.transAxes, fontsize=7.5, color=INK2, va="top")
    fig.tight_layout()
    fig.savefig(FIG / "06_weather_gain.png")
    plt.close(fig)


def wind_chart() -> None:
    with duckdb.connect(str(ROOT / "data" / "warehouse.duckdb"), read_only=True) as con:
        w = con.execute("SELECT * FROM mart.winter_wind_effect").df()
    fig, ax = plt.subplots(figsize=(9, 4), dpi=150)
    bars = ax.bar(range(4), w.mean_pm25, width=0.55, color=BLUE)
    for b, r in zip(bars, w.itertuples()):
        ax.text(b.get_x() + b.get_width() / 2, r.mean_pm25 + 2, f"{r.mean_pm25:.0f}", ha="center", color=INK)
    ax.set_xticks(range(4), [f"{n}\n{r.wind_from:.1f}–{r.wind_to:.1f} m/s" for n, r in
                             zip(["Calmest quarter", "Second", "Third", "Windiest quarter"], w.itertuples())])
    style(ax, "Winter days with more wind are cleaner", "Mean PM2.5, µg/m³")
    fig.tight_layout()
    fig.savefig(FIG / "07_winter_wind.png")
    plt.close(fig)


if __name__ == "__main__":
    gain_chart()
    wind_chart()
    print("Saved 06_weather_gain.png and 07_winter_wind.png")
