"""The README and the method page quote results. Check them against the result files, and check the links."""
import re
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
TAB = ROOT / "reports" / "tables"
README, METHOD = ((ROOT / f).read_text(encoding="utf-8") for f in ("README.md", "docs/method.md"))


def test_readme_numbers_match_the_result_files():
    month = pd.read_csv(TAB / "by_month.csv", index_col=0)["mean"]
    assert month.idxmax() == "Dec" and month.idxmin() == "Aug" and 3.5 < month["Dec"] / month["Aug"] < 4.5
    assert f"December averages {month['Dec']:.0f} µg/m³, about four times August ({month['Aug']:.0f})" in README
    s = pd.read_csv(TAB / "backtest_scores.csv")
    g = s[(s.window == "GFS period") & (s.subset == "all days") & (s.model == "ridge_gfs")].iloc[0]
    assert f"**{g.gain_vs_persistence:.0%}** against \"tomorrow = today\" (95% interval {g.gain_lo95:.0%} to {g.gain_hi95:.0%})" in README
    r = pd.read_csv(TAB / "live_replay_scores.csv").query("gap_days == 5 and subset == 'all days'").iloc[0]
    assert f"Over {r.days} later days" in README and f"average miss was {r.mae_model:.1f} µg/m³" in README
    assert f"against {r.mae_month_average:.1f} for the usual level" in README


def test_share_of_days_above_the_guideline():
    h = pd.read_parquet(ROOT / "data/processed/pm25_8634_hourly.parquet")
    h = h[h["value_ugm3"].notna() & ~h["flag"].str.contains("negative|impossible")]
    d = h.groupby(pd.to_datetime(h["hour_start_local"]).dt.date)["value_ugm3"].agg(["mean", "size"])
    assert f"**{(d.loc[d['size'] >= 18, 'mean'] > 15).mean():.0%} of days**" in README


def test_method_page_quotes_the_replay():
    for r in pd.read_csv(TAB / "live_replay_scores.csv").query("subset == 'all days' and gap_days in (1, 3, 5, 7)").itertuples():
        row = f"| **{r.mae_model:.1f}** | {r.mae_month_average:.1f} | {r.mae_same_as_last_reading:.1f} | {r.gain:.0%} ({100 * r.gain_lo95:.0f} to {100 * r.gain_hi95:.0f}) |"
        assert row in METHOD, row


@pytest.mark.parametrize("page", ["README.md", *sorted(str(p.relative_to(ROOT)) for d in ("docs", "reports") for p in (ROOT / d).glob("*.md"))])
def test_relative_links_resolve(page):
    links = re.findall(r"\]\(([^)#\s]+)", (ROOT / page).read_text(encoding="utf-8"))
    assert not [x for x in links if not x.startswith("http") and not (ROOT / page).parent.joinpath(x).exists()]
