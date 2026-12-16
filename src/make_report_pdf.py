"""Build the 5-page manager report as a PDF.

Every number in the report is read from the analysis outputs (reports/tables/*.csv)
or recomputed from data/processed with the same rules as analysis_when_worst.py.
Pages are laid out in HTML/CSS and printed to PDF with headless Google Chrome.

Output: reports/Islamabad_PM25_Report.pdf
Usage : .venv/bin/python src/make_report_pdf.py
"""
from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_when_worst import load  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TAB = ROOT / "reports" / "tables"
BUILD = ROOT / "reports" / "pdf_build"
OUT = ROOT / "reports" / "Islamabad_PM25_Report.pdf"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# Palette (dataviz reference palette) + page accents
BLUE, ORANGE = "#257de0", "#f47230"
NAVY, INK, INK2, GRID, AXIS, LIGHT = "#0e3d7e", "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#cfcfcf"
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
BOUNDS = [0, 25, 40, 55, 75, 100, 130, 500]
FONT = "Avenir Next"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

plt.rcParams.update({
    "svg.fonttype": "none",          # keep text as text; Chrome renders it in Avenir Next
    "font.family": "sans-serif",
    "font.sans-serif": [FONT, "Helvetica Neue", "Arial"],
    "font.size": 9,
    "text.color": INK,
    "axes.edgecolor": AXIS,
})


def clean_axes(ax, grid_axis="y"):
    ax.tick_params(colors=INK2, labelsize=8.5, length=0)
    if grid_axis:
        ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)


def save(fig, name):
    path = BUILD / name
    fig.savefig(path, transparent=True, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    return path.name


# ---------------------------------------------------------------- charts
def chart_months(mon: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(7.1, 2.75))
    vals = mon.loc[MONTHS, "mean"].to_numpy()
    colors = [ORANGE if m in ("Nov", "Dec", "Jan", "Feb") else BLUE for m in MONTHS]
    ax.bar(range(12), vals, width=0.66, color=colors, edgecolor="white", linewidth=2, zorder=2)
    for i, v in enumerate(vals):
        ax.text(i, v + 2.5, f"{v:.0f}", ha="center", va="bottom", fontsize=9, color=INK, fontweight="bold")
    ax.axhline(15, color=INK, linewidth=1, linestyle=(0, (4, 3)), alpha=0.55, zorder=3)
    ax.set_xticks(range(12), MONTHS)
    ax.set_ylim(0, 125)
    ax.set_yticks([0, 25, 50, 75, 100, 125])
    clean_axes(ax)
    return save(fig, "c1_months.svg")


def chart_clock(h: pd.DataFrame) -> str:
    winter = h[h["month"].isin([11, 12, 1, 2])].groupby("hour")["value_ugm3"].mean()
    rest = h[~h["month"].isin([11, 12, 1, 2])].groupby("hour")["value_ugm3"].mean()
    cmap = matplotlib.colors.ListedColormap(SEQ)
    norm = matplotlib.colors.BoundaryNorm(BOUNDS, cmap.N)
    fig = plt.figure(figsize=(3.6, 3.6))
    ax = fig.add_subplot(projection="polar")
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    width = 2 * np.pi / 24
    theta = np.arange(24) * width + width / 2
    ax.bar(theta, 0.36, width=width, bottom=0.64, color=cmap(norm(winter.to_numpy())),
           edgecolor="white", linewidth=1.6)
    ax.bar(theta, 0.24, width=width, bottom=0.36, color=cmap(norm(rest.to_numpy())),
           edgecolor="white", linewidth=1.6)
    for hr, lab in ((0, "midnight"), (6, "6 am"), (12, "noon"), (18, "6 pm")):
        ax.text(hr * width, 1.13, lab, ha="center", va="center", fontsize=8, color=INK2)
    ax.text(0, 0, "", ha="center")
    ax.annotate("", xy=(0, 0))
    ax.set_ylim(0, 1.2)
    ax.set_axis_off()
    fig.text(0.5, 0.5, "24 h", ha="center", va="center", fontsize=10, color=INK, fontweight="bold")
    return save(fig, "c2_clock.svg")


def chart_winters(w: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(3.55, 2.65))
    partial = w["good_days"] < 100
    colors = [matplotlib.colors.to_rgba(ORANGE, 0.45) if p else ORANGE for p in partial]
    ax.bar(range(len(w)), w["mean"], width=0.64, color=colors, edgecolor="white", linewidth=2, zorder=2)
    for i, (v, p) in enumerate(zip(w["mean"], partial)):
        ax.text(i, v + 2, f"{v:.0f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=INK)
    ax.set_xticks(range(len(w)), [s.replace("-", "–\n") for s in w.index], fontsize=7.5)
    ax.set_ylim(0, 125)
    ax.set_yticks([0, 50, 100])
    clean_axes(ax)
    return save(fig, "c3_winters.svg")


def chart_heatmap(d: pd.DataFrame) -> str:
    ym = d.groupby("ym")["mean"].agg(mean="mean", days="size")
    ym = ym[ym["days"] >= 15]
    heat = ym.assign(year=ym.index.year, month=ym.index.month).pivot(
        index="year", columns="month", values="mean").reindex(columns=range(1, 13))
    cmap = matplotlib.colors.ListedColormap(SEQ)
    norm = matplotlib.colors.BoundaryNorm(BOUNDS, cmap.N)
    cmap = cmap.with_extremes(bad="#ececec")       # months without enough data
    fig, ax = plt.subplots(figsize=(3.55, 2.65))
    arr = heat.to_numpy(dtype=float)
    ax.imshow(arr, cmap=cmap, norm=norm, aspect="auto")
    for (i, j), v in np.ndenumerate(arr):
        if not np.isnan(v) and v >= 100:
            ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=6, color="white")
    ax.set_xticks(range(12), [m[0] for m in MONTHS], fontsize=7.5)
    ax.set_yticks(range(len(heat.index)), heat.index, fontsize=7.5)
    ax.set_xticks(np.arange(-0.5, 12), minor=True)
    ax.set_yticks(np.arange(-0.5, len(heat.index)), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.6)
    ax.tick_params(which="both", length=0, colors=INK2)
    for s in ax.spines.values():
        s.set_visible(False)
    return save(fig, "c4_heatmap.svg")


def chart_forecast_error(scores: pd.DataFrame) -> str:
    s = scores[scores.subset == "all test days"].set_index("model")
    order = ["persistence", "linear", "boosted", "seasonal"]
    names = {"persistence": "Tomorrow = today", "linear": "Simple model",
             "boosted": "Machine learning", "seasonal": "Usual level for the month"}
    colors = {"persistence": BLUE, "linear": ORANGE, "boosted": LIGHT, "seasonal": LIGHT}
    fig, ax = plt.subplots(figsize=(3.6, 2.2))
    y = np.arange(len(order))[::-1]
    for yi, m in zip(y, order):
        v = s.loc[m, "MAE"]
        ax.barh(yi, v, height=0.58, color=colors[m], edgecolor="white", linewidth=2)
        ax.text(v + 0.4, yi, f"±{v:.0f}", va="center", fontsize=9, fontweight="bold", color=INK)
    ax.set_yticks(y, [names[m] for m in order], fontsize=8.5)
    ax.set_xlim(0, 23)
    ax.set_xticks([])
    clean_axes(ax, grid_axis=None)
    ax.spines["bottom"].set_visible(False)
    return save(fig, "c5_forecast_error.svg")


def chart_forecast_line(pred: pd.DataFrame) -> str:
    p = pred.assign(day=pd.to_datetime(pred["target_day"])).set_index("day").sort_index()
    p = p.loc["2024-12-10":"2025-01-20"].asfreq("D")
    fig, ax = plt.subplots(figsize=(7.1, 2.2))
    ax.plot(p.index, p["actual"], color=INK, linewidth=2.2, label="What actually happened")
    ax.plot(p.index, p["persistence"], color=BLUE, linewidth=1.4, linestyle=(0, (4, 3)),
            label="Tomorrow = today")
    ax.plot(p.index, p["linear"], color=ORANGE, linewidth=2, label="Simple model")
    spike = p["actual"].idxmax()
    ax.annotate(f"{spike:%-d %b}: {p.loc[spike, 'actual']:.0f}\nforecast {p.loc[spike, 'linear']:.0f}",
                (spike, p.loc[spike, "actual"]), xytext=(14, -6), textcoords="offset points",
                fontsize=8, color=INK, va="top")
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="upper left", bbox_to_anchor=(0, 1.16))
    ax.set_ylim(0, 250)
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%-d %b"))
    clean_axes(ax)
    return save(fig, "c6_forecast_line.svg")


# ---------------------------------------------------------------- page html
CSS = f"""
@page {{ size: A4; margin: 0; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ font-family: "{FONT}", "Helvetica Neue", Arial, sans-serif; color: {INK};
  -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.page {{ width: 210mm; height: 297mm; padding: 15mm 16mm 14mm; position: relative;
  page-break-after: always; overflow: hidden; background: #fff; }}
.page:last-child {{ page-break-after: auto; }}
.kicker {{ font-size: 8.5pt; letter-spacing: .14em; text-transform: uppercase; color: {ORANGE};
  font-weight: 600; }}
h1 {{ font-family: Georgia, serif; font-weight: 400; font-size: 25pt; line-height: 1.12;
  color: {NAVY}; margin: 2mm 0 2.5mm; }}
h2 {{ font-size: 12.5pt; font-weight: 600; color: {INK}; margin: 0 0 1.5mm; }}
p, li {{ font-size: 10pt; line-height: 1.5; color: #333; }}
.lede {{ font-size: 11.5pt; line-height: 1.5; color: #333; max-width: 165mm; }}
.muted {{ color: {INK2}; font-size: 8.5pt; line-height: 1.45; }}
.rule {{ height: 1px; background: {GRID}; margin: 5mm 0; }}
.footer {{ position: absolute; left: 16mm; right: 16mm; bottom: 8mm; display: flex;
  justify-content: space-between; font-size: 7.5pt; color: #999; border-top: 1px solid {GRID};
  padding-top: 2.5mm; }}
.row {{ display: flex; gap: 7mm; }}
.col {{ flex: 1; min-width: 0; }}
.card {{ background: #f7f8fa; border-radius: 4mm; padding: 5mm 5.5mm; }}
.chart img {{ width: 100%; display: block; }}
.caption {{ font-size: 8pt; color: {INK2}; margin-top: 1.5mm; }}
/* stat circles */
.stats {{ display: flex; justify-content: space-between; margin: 7mm 0 6mm; }}
.stat {{ width: 39mm; text-align: center; }}
.circle {{ width: 34mm; height: 34mm; border-radius: 50%; margin: 0 auto 3mm; display: flex;
  flex-direction: column; align-items: center; justify-content: center; border: 1.6mm solid; }}
.circle .num {{ font-size: 24pt; font-weight: 700; line-height: 1; }}
.circle .unit {{ font-size: 7.5pt; color: {INK2}; margin-top: 1mm; }}
.stat .lab {{ font-size: 9pt; line-height: 1.35; color: #333; }}
.c-orange {{ border-color: {ORANGE}; }} .c-orange .num {{ color: {ORANGE}; }}
.c-navy {{ border-color: {NAVY}; }} .c-navy .num {{ color: {NAVY}; }}
.c-blue {{ border-color: {BLUE}; }} .c-blue .num {{ color: {BLUE}; }}
/* donuts */
.donut {{ width: 30mm; height: 30mm; border-radius: 50%; margin: 0 auto 2.5mm; position: relative; }}
.donut::after {{ content: ""; position: absolute; inset: 4.2mm; background: #fff; border-radius: 50%; }}
.donut span {{ position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  z-index: 1; font-size: 17pt; font-weight: 700; }}
/* weekday dots */
.week {{ display: flex; justify-content: space-between; margin-top: 3mm; }}
.wd {{ text-align: center; width: 17mm; }}
.wd .dot {{ width: 13mm; height: 13mm; border-radius: 50%; background: {BLUE}; margin: 0 auto 1.5mm;
  color: #fff; font-size: 7.5pt; font-weight: 600; display: flex; align-items: center;
  justify-content: center; }}
.wd .n {{ font-size: 8.5pt; color: {INK2}; }}
/* cover */
.cover-band {{ background: {NAVY}; color: #fff; margin: -15mm -16mm 0; padding: 17mm 16mm 12mm; }}
.cover-band h1 {{ color: #fff; font-size: 31pt; margin: 3mm 0 4mm; }}
.cover-band .kicker {{ color: #ffb48f; }}
.cover-band .sub {{ font-size: 11.5pt; color: #d6e3f5; line-height: 1.5; max-width: 160mm; }}
.answer {{ border-left: 1.4mm solid {ORANGE}; padding: 1mm 0 1mm 5mm; }}
.answer p {{ font-size: 11pt; }}
ul.clean {{ list-style: none; }}
ul.clean li {{ position: relative; padding-left: 5mm; margin-bottom: 1.6mm; }}
ul.clean li::before {{ content: ""; position: absolute; left: 0; top: 2.1mm; width: 2mm; height: 2mm;
  border-radius: 50%; background: {ORANGE}; }}
table {{ width: 100%; border-collapse: collapse; font-size: 9pt; }}
th {{ text-align: left; font-weight: 600; color: {INK2}; font-size: 7.5pt; text-transform: uppercase;
  letter-spacing: .08em; padding: 0 0 2mm; border-bottom: 1px solid {GRID}; }}
td {{ padding: 2mm 0; border-bottom: 1px solid {GRID}; }}
td.r, th.r {{ text-align: right; }}
.pill {{ display: inline-block; padding: .6mm 2.4mm; border-radius: 3mm; font-size: 7.5pt;
  font-weight: 600; color: #fff; background: {NAVY}; }}
.legend {{ display: flex; gap: 1mm; align-items: center; font-size: 7.5pt; color: {INK2}; margin-top: 2mm; }}
.legend i {{ display: inline-block; width: 7mm; height: 3mm; }}
.num-big {{ font-size: 30pt; font-weight: 700; color: {ORANGE}; line-height: 1; }}
"""


def footer(n: int) -> str:
    return (f'<div class="footer"><span>Islamabad air quality · PM2.5 · US Embassy reference monitor '
            f'(OpenAQ 8634 / 233470) · May 2019 – Feb 2026</span><span>{n} / 5</span></div>')


def fmt_week(x: float) -> str:
    s = f"{x:+.1f}"
    return "0.0" if s in ("+0.0", "-0.0") else s


def build_html(v: dict, ch: dict) -> str:
    seq_legend = "".join(f'<i style="background:{c}"></i>' for c in SEQ)
    week_dots = "".join(
        f'<div class="wd"><div class="dot">{fmt_week(v["week"][day])}</div><div class="n">{day}</div></div>'
        for day in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    worst_rows = "".join(
        f"<tr><td>{r['date']}</td><td class='r'><b>{r['mean']:.0f}</b> µg/m³</td>"
        f"<td class='r'>{r['x']:.0f}× WHO</td></tr>" for r in v["worst"])

    def donut(pct, color, label):
        return (f'<div class="stat"><div class="donut" style="background: conic-gradient({color} 0 {pct}%, '
                f'#eceef2 {pct}% 100%)"><span style="color:{color}">{pct:.0f}%</span></div>'
                f'<div class="lab">{label}</div></div>')

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Islamabad PM2.5 report</title>
<style>{CSS}</style></head><body>

<!-- PAGE 1: cover + key findings -->
<section class="page">
  <div class="cover-band">
    <div class="kicker">Air quality analysis · Islamabad</div>
    <h1>When is Islamabad's air at its worst,<br>and can we see it coming?</h1>
    <div class="sub">Seven years of hourly readings from the city's only reference-grade
      PM2.5 monitor: {v['hours']:,} hours and {v['days']:,} complete days,
      May 2019 to February 2026.</div>
  </div>
  <div class="stats">
    <div class="stat"><div class="circle c-orange"><div class="num">{v['dec']:.0f}</div>
      <div class="unit">µg/m³</div></div><div class="lab">Average PM2.5 in <b>December</b>, the worst month</div></div>
    <div class="stat"><div class="circle c-navy"><div class="num">{v['dec']/15:.0f}×</div>
      <div class="unit">WHO safe level</div></div><div class="lab">How far December air is above the <b>WHO guideline</b></div></div>
    <div class="stat"><div class="circle c-blue"><div class="num">{v['pct15']:.0f}%</div>
      <div class="unit">of days</div></div><div class="lab">Days <b>above the WHO safe level</b>, all year round</div></div>
    <div class="stat"><div class="circle c-orange"><div class="num">7 pm</div>
      <div class="unit">daily peak</div></div><div class="lab">Worst hour of the day; in winter also <b>8 am</b></div></div>
  </div>
  <div class="answer">
    <div class="kicker" style="margin-bottom:2mm">The answer in brief</div>
    <ul class="clean">
      <li><b>Worst in winter:</b> December and January average {v['dec']:.0f} and {v['jan']:.0f} µg/m³,
        about {v['dec']/v['aug']:.0f}× the August level ({v['aug']:.0f}), the cleanest month. All {v['n150']} days above
        150 µg/m³ fell in November–January.</li>
      <li><b>Worst at rush hours:</b> pollution peaks around 7 pm, and on winter mornings around 8 am.
        Weekends are no cleaner than weekdays.</li>
      <li><b>Unhealthy almost every day:</b> {v['pct15']:.0f}% of days exceed the WHO safe level and
        {v['pct35']:.0f}% exceed the stricter US standard of 35.</li>
      <li><b>Next-day forecasting works roughly:</b> tomorrow can be predicted to about ±{v['mae']:.0f} µg/m³,
        mostly because tomorrow resembles today. Spotting sudden spike days needs <b>weather data</b>.</li>
    </ul>
  </div>
  <div class="rule"></div>
  <div class="row">
    <div class="col"><h2>What we measured</h2><p>PM2.5: fine particles of smoke, dust and soot
      small enough to enter the lungs and blood. Measured in micrograms per cubic metre (µg/m³);
      higher is worse.</p></div>
    <div class="col"><h2>Where the data comes from</h2><p>The US Embassy monitor in Islamabad, via the
      OpenAQ open-data platform. Real sensor readings only: nothing modelled or estimated.</p></div>
  </div>
  <div class="card" style="margin-top:7mm">
    <div class="kicker" style="margin-bottom:3mm">Inside this report</div>
    <div class="row" style="gap:4mm">
      <div class="col"><b style="color:{NAVY}">2 · Season</b><p class="muted">Which months are worst</p></div>
      <div class="col"><b style="color:{NAVY}">3 · Time of day</b><p class="muted">Peak hours and weekdays</p></div>
      <div class="col"><b style="color:{NAVY}">4 · Year to year</b><p class="muted">Trend and worst days</p></div>
      <div class="col"><b style="color:{NAVY}">5 · Forecasting</b><p class="muted">Can we predict tomorrow?</p></div>
    </div>
  </div>
  {footer(1)}
</section>

<!-- PAGE 2: seasons -->
<section class="page">
  <div class="kicker">1 · Season</div>
  <h1>Winter air is four times dirtier than August</h1>
  <p class="lede">Pollution climbs from October, peaks in December and January, and only falls back
    in March. The monsoon months of July and August are the cleanest, but even they stay above
    the WHO safe level.</p>
  <div class="chart" style="margin-top:6mm"><img src="{ch['months']}"></div>
  <div class="caption">Average PM2.5 by month, all years combined (each year counted equally).
    Orange = winter, November–February. Dashed line = WHO safe level (15 µg/m³).</div>
  <div class="row" style="margin-top:7mm">
    <div class="col card"><div class="num-big">{v['n150']}</div><h2 style="margin-top:2mm">very bad days</h2>
      <p>Days averaging above 150 µg/m³. Every one was in <b>Nov, Dec or Jan</b>:
      {v['n150_jan']} in January, {v['n150_dec']} in December, {v['n150_nov']} in November.</p></div>
    <div class="col card"><div class="num-big">{v['dec_pct75']:.0f}%</div><h2 style="margin-top:2mm">of December days</h2>
      <p>are above 75 µg/m³, five times the WHO safe level. In July and August,
      almost none are.</p></div>
    <div class="col card"><div class="num-big" style="color:{BLUE}">{v['aug']:.0f}</div><h2 style="margin-top:2mm">cleanest month</h2>
      <p>August's average, thanks to monsoon rain. Still {v['aug']/15:.1f}× the WHO safe level.</p></div>
  </div>
  <div class="rule"></div>
  <h2>What this means</h2>
  <ul class="clean">
    <li>Health advice, outdoor events and school activities should plan around <b>November to February</b>.</li>
    <li>The problem isn't only in winter: <b>{v['pct35']:.0f}%</b> of all days exceed 35 µg/m³.</li>
  </ul>
  {footer(2)}
</section>

<!-- PAGE 3: time of day + weekday -->
<section class="page">
  <div class="kicker">2 · Time of day</div>
  <h1>Two daily peaks: the morning and evening rush</h1>
  <p class="lede">Within a day, PM2.5 is highest around <b>7 pm</b> all year. In winter there's a second,
    almost equally high peak around <b>8 am</b>. Cold, still air near the ground traps traffic and heating
    smoke at these times; this is the usual explanation, not something this data proves.</p>
  <div class="row" style="margin-top:6mm; align-items:center">
    <div class="col chart" style="flex:0 0 82mm"><img src="{ch['clock']}">
      <div class="legend">cleaner {seq_legend} dirtier</div>
      <p class="muted" style="margin-top:1.5mm"><b>Outer ring:</b> winter (Nov–Feb) · <b>Inner ring:</b> rest of year.
      Read it like a clock, midnight at the top.</p></div>
    <div class="col">
      <table>
        <tr><th></th><th class="r">Winter</th><th class="r">Rest of year</th></tr>
        <tr><td>Worst hour</td><td class="r"><b>7 pm · {v['w_pm']:.0f}</b></td><td class="r">7 pm · {v['r_pm']:.0f}</td></tr>
        <tr><td>Morning peak</td><td class="r"><b>8 am · {v['w_am']:.0f}</b></td><td class="r">7 am · {v['r_am']:.0f}</td></tr>
        <tr><td>Cleanest hour</td><td class="r">4 am · {v['w_low']:.0f}</td><td class="r">2 am · {v['r_low']:.0f}</td></tr>
        <tr><td>Worst vs cleanest</td><td class="r"><b>{v['w_pm']/v['w_low']:.1f}×</b></td><td class="r">{v['r_pm']/v['r_low']:.1f}×</td></tr>
      </table>
      <p class="muted" style="margin-top:3mm">Average hourly PM2.5, µg/m³. Pakistan time.</p>
      <div class="card" style="margin-top:5mm"><h2>Better times to be outside in winter</h2>
        <p><b>Before 6 am</b> and <b>10 am – 4 pm</b>. Avoid 7–9 am and 6–10 pm.</p></div>
    </div>
  </div>
  <div class="rule"></div>
  <div class="kicker">3 · Day of week</div>
  <h2 style="margin-top:2mm; font-size:15pt">Weekends are no cleaner</h2>
  <p>Each day's level compared with its month's average. Every weekday is within about
    ±2 µg/m³, which is too small to matter.</p>
  <div class="week">{week_dots}</div>
  <p class="muted" style="margin-top:2mm">Difference from the monthly average, µg/m³.</p>
  {footer(3)}
</section>

<!-- PAGE 4: years + worst days -->
<section class="page">
  <div class="kicker">4 · Year to year</div>
  <h1>The winter peak returns every year, and may be rising</h1>
  <p class="lede">The same winter pattern appears in every year of data. Recent winters average
    around {v['w_recent_lo']:.0f}–{v['w_recent_hi']:.0f} µg/m³, against {v['w_first']:.0f} in 2019-20, and Decembers have climbed from
    {v['dec_2020']:.0f} (2020) to {v['dec_2025']:.0f} (2025). With only seven winters and some gaps,
    this is a <b>possible</b> trend, not yet a proven one.</p>
  <div class="row" style="margin-top:6mm">
    <div class="col chart"><h2>Winter average (Nov–Feb)</h2><img src="{ch['winters']}">
      <div class="caption">µg/m³. Paler bars = fewer than 100 days of complete data.</div></div>
    <div class="col chart"><h2>Every month, every year</h2><img src="{ch['heatmap']}">
      <div class="legend">cleaner {seq_legend} dirtier</div>
      <div class="caption">Monthly average; months above 100 are labelled. Grey = not enough data.</div></div>
  </div>
  <div class="rule"></div>
  <div class="row">
    <div class="col" style="flex:1.2"><h2>The five worst days on record</h2>
      <table style="margin-top:2mm"><tr><th>Date</th><th class="r">Daily average</th><th class="r">vs WHO</th></tr>
      {worst_rows}</table></div>
    <div class="col card"><span class="pill">Note</span>
      <h2 style="margin-top:2.5mm">January 2024 stands out</h2>
      <p>It's the worst month on record ({v['jan24']:.0f} µg/m³) and holds {v['jan24_top15']} of the
      15 worst days. Its readings look genuine, but they come from one of the monitor's two data
      feeds only.</p></div>
  </div>
  {footer(4)}
</section>

<!-- PAGE 5: forecasting + next steps -->
<section class="page">
  <div class="kicker">5 · Forecasting</div>
  <h1>Tomorrow looks like today, until it doesn't</h1>
  <p class="lede">We tested next-day forecasts on {v['test_days']:,} days the models had never seen
    (Jul 2023 – Feb 2026). Tomorrow can be predicted to within about <b>±{v['mae']:.0f} µg/m³</b> on a typical
    day (±{v['mae_w']:.0f} in winter). But simply assuming <b>"tomorrow = today"</b> does almost as well, and
    it's better at catching the most dangerous days.</p>
  <div class="row" style="margin-top:5mm; align-items:flex-start">
    <div class="col chart"><h2>Typical forecast error</h2><img src="{ch['ferr']}">
      <div class="caption">Average miss, µg/m³. Lower is better.</div></div>
    <div class="col"><h2>Very bad days (above 150) caught in advance</h2>
      <div class="stats" style="margin:4mm 0 0; justify-content:space-around">
        {donut(v['hit150_p'], BLUE, '<b>Tomorrow = today</b>')}
        {donut(v['hit150_l'], ORANGE, '<b>Simple model</b>')}
      </div>
      <p class="muted" style="text-align:center">of {v['n150_test']} very bad days in the test period</p></div>
  </div>
  <div class="chart" style="margin-top:4mm"><h2>Every forecast lags sudden spikes</h2><img src="{ch['fline']}"></div>
  <div class="rule" style="margin:4mm 0"></div>
  <div class="row">
    <div class="col"><h2>Recommendations</h2><ul class="clean">
      <li>Focus warnings and planning on <b>Nov–Feb</b>, and on <b>7–9 am</b> and <b>6–10 pm</b>.</li>
      <li>For next-day warnings, use <b>"tomorrow = today"</b> for now.</li>
      <li>Add <b>weather data</b> (wind, temperature, fog, rain) to catch spike days.</li></ul></div>
    <div class="col"><h2>Keep in mind</h2><ul class="clean">
      <li>One monitor (the Diplomatic Enclave); busier areas may be worse.</li>
      <li>Some months have gaps; 2023 clock errors were found and corrected.</li>
      <li>This shows <i>when</i> air is bad, not yet <i>why</i>.</li></ul></div>
  </div>
  {footer(5)}
</section>
</body></html>"""


def gather_values(h: pd.DataFrame, d: pd.DataFrame) -> dict:
    mon = pd.read_csv(TAB / "by_month.csv", index_col=0)
    w = pd.read_csv(TAB / "by_winter.csv", index_col=0)
    worst = pd.read_csv(TAB / "worst_days.csv")
    scores = pd.read_csv(TAB / "forecast_scores.csv")
    bands = pd.read_csv(TAB / "forecast_bands.csv").set_index("model")
    pred = pd.read_csv(TAB / "forecast_test_predictions.csv")
    win = h["month"].isin([11, 12, 1, 2])
    wh = h[win].groupby("hour")["value_ugm3"].mean()
    rh = h[~win].groupby("hour")["value_ugm3"].mean()
    d = d.copy()
    d["anom"] = d["mean"] - d.groupby("ym")["mean"].transform("mean")
    week = d.groupby("weekday")["anom"].mean()
    ym = d.groupby("ym")["mean"].mean()
    big = d[d["mean"] > 150]
    s = scores[scores.subset == "all test days"].set_index("model")
    sw = scores[scores.subset == "winter test days"].set_index("model")
    recent = w.loc[["2022-23", "2023-24", "2024-25", "2025-26"], "mean"]
    v = {
        "hours": len(h), "days": len(d),
        "dec": mon.loc["Dec", "mean"], "jan": mon.loc["Jan", "mean"], "aug": mon.loc["Aug", "mean"],
        "dec_pct75": mon.loc["Dec", "pct_days_over_75"],
        "pct15": (d["mean"] > 15).mean() * 100, "pct35": (d["mean"] > 35).mean() * 100,
        "n150": len(big), "n150_jan": int((big["month"] == 1).sum()),
        "n150_dec": int((big["month"] == 12).sum()), "n150_nov": int((big["month"] == 11).sum()),
        "w_pm": wh.loc[19], "w_am": wh.loc[8], "w_low": wh.min(),
        "r_pm": rh.loc[19], "r_am": rh.loc[7], "r_low": rh.min(),
        "week": {k: week.loc[i] for i, k in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])},
        "w_first": w.loc["2019-20", "mean"], "w_recent_lo": recent.min(), "w_recent_hi": recent.max(),
        "dec_2020": ym.loc[pd.Period("2020-12", "M")], "dec_2025": ym.loc[pd.Period("2025-12", "M")],
        "jan24": ym.loc[pd.Period("2024-01", "M")],
        "jan24_top15": int(worst["day"].str.startswith("2024-01").sum()),
        "worst": [{"date": pd.Timestamp(r["day"][:10]).strftime("%-d %B %Y"), "mean": r["mean"],
                   "x": r["mean"] / 15} for _, r in worst.head(5).iterrows()],
        "mae": s.loc["linear", "MAE"], "mae_w": sw.loc["linear", "MAE"],
        "test_days": len(pred),
        "hit150_p": bands.loc["persistence", "hit_rate_>150"] * 100,
        "hit150_l": bands.loc["linear", "hit_rate_>150"] * 100,
        "n150_test": int(bands.loc["persistence", "n_>150_actual"]),
    }
    # sanity checks: the wording in the report assumes these hold
    assert wh.idxmax() == 19 and rh.idxmax() == 19 and wh.loc[5:11].idxmax() == 8
    assert wh.idxmin() == 4 and rh.idxmin() == 2 and rh.loc[5:11].idxmax() == 7
    assert set(big["month"]) <= {11, 12, 1}
    return v, mon, w, scores, pred


def main() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    h, d = load()
    v, mon, w, scores, pred = gather_values(h, d)
    ch = {
        "months": chart_months(mon), "clock": chart_clock(h), "winters": chart_winters(w),
        "heatmap": chart_heatmap(d), "ferr": chart_forecast_error(scores),
        "fline": chart_forecast_line(pred),
    }
    html = BUILD / "report.html"
    html.write_text(build_html(v, ch), encoding="utf-8")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--no-first-run", "--disable-extensions",
                    f"--print-to-pdf={OUT}", html.as_uri()],
                   check=True, capture_output=True, timeout=120)
    print(f"Wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.2f} MB), built {date.today()}")


if __name__ == "__main__":
    main()
