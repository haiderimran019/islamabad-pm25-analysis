"""Build one clean hourly PM2.5 table from the raw OpenAQ pages.

Merge and quality rules:
  * Main source is location 8634. Location 233470 (same monitor, AirNow feed)
    fills hours where 8634 has no value, and extends the series after 8634 ends.
  * Where both have a value for the same hour, 8634 is kept.
  * Every row gets `source` = "8634" or "233470".
  * Nothing is deleted. Suspicious values are flagged:
      missing     value is empty
      negative    value < 0
      impossible  value > 1000 µg/m³
      stuck       same value for >= 6 consecutive hours
      dup_conflict  the API returned the same hour twice with different values
      time_corrected_-5h  timestamp moved 5 h earlier (known 8634 clock error,
                          13 Jul - 2 Nov 2023; see TIME_CORRECTIONS)
  * A "real hour" has a value that is not negative or impossible.
    A "good day" is a local (Asia/Karachi) day with >= 18 real hours.

Output: data/processed/pm25_8634_hourly.parquet
        data/processed/good_days_per_month.csv
        data/processed/duplicate_conflicts.csv (only if there are any)
Usage:  .venv/bin/python src/build_hourly.py
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from openaq_client import PROJECT_ROOT  # noqa: E402

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "openaq"
OUT_DIR = PROJECT_ROOT / "data" / "processed"
TZ = "Asia/Karachi"

SENSOR_OF = {"8634": 25066, "233470": 1343270}
# Hourly rows implied by OpenAQ's daily summaries (sum of daily observedCount),
# from the small lookups made on 2026-12-16 before downloading.
EXPECTED_ROWS = {"8634": 43_576, "233470": 28_954}

# Known clock error, found 2026-12-16 (see docs/data_issues.md):
# between these local times, location 8634 stamped every reading 5 hours late.
# Evidence: 8634(t) == 233470(t - 5h) on 2,119 of 2,122 hours, and 8634's daily
# pattern in this window is the normal pattern shifted 5 h later.
# Correction: move 8634 timestamps in this window 5 hours earlier.
TIME_CORRECTIONS = [
    # (source, first bad hour_start local, last bad hour_start local, shift)
    ("8634", "2023-07-13 17:00", "2023-11-02 17:00", pd.Timedelta(hours=-5)),
]

STUCK_RUN_HOURS = 6
MAX_PLAUSIBLE = 1000.0
GOOD_DAY_HOURS = 18
WINTER = {11, 12, 1, 2}


def load_raw(source: str) -> pd.DataFrame:
    recs = []
    for path in sorted((RAW_DIR / f"sensor={SENSOR_OF[source]}").glob("year=*/page_*.json.gz")):
        with gzip.open(path, "rt") as f:
            for r in json.load(f)["results"]:
                recs.append({
                    "hour_start_utc": r["period"]["datetimeFrom"]["utc"],
                    "api_local": r["period"]["datetimeFrom"]["local"],
                    "value": r["value"],
                })
    df = pd.DataFrame(recs)
    df["hour_start_utc"] = pd.to_datetime(df["hour_start_utc"], utc=True)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    # Time-zone sanity check: OpenAQ's local time must equal UTC converted to Asia/Karachi.
    derived = df["hour_start_utc"].dt.tz_convert(TZ)
    api_local = pd.to_datetime(df["api_local"], utc=True).dt.tz_convert(TZ)
    bad_tz = int((derived != api_local).sum()) + int((~df["api_local"].str.endswith("+05:00")).sum())
    df.attrs["bad_tz"] = bad_tz
    return df.drop(columns="api_local")


def apply_time_corrections(df: pd.DataFrame, source: str) -> pd.DataFrame:
    df = df.copy()
    df["time_corrected"] = False
    for src, first, last, shift in TIME_CORRECTIONS:
        if src != source:
            continue
        lo = pd.Timestamp(first, tz=TZ)
        hi = pd.Timestamp(last, tz=TZ)
        mask = (df["hour_start_utc"] >= lo) & (df["hour_start_utc"] <= hi)
        df.loc[mask, "hour_start_utc"] = df.loc[mask, "hour_start_utc"] + shift
        df.loc[mask, "time_corrected"] = True
        print(f"  {source}: time correction {shift / pd.Timedelta(hours=1):+.0f} h applied to {int(mask.sum()):,} rows "
              f"({first} .. {last} local)")
    return df


def dedupe(df: pd.DataFrame, source: str) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    g = df.groupby("hour_start_utc", sort=True)["value"]
    out = pd.DataFrame({
        "n_rows": g.size(),
        "n_distinct": g.agg(lambda s: s.dropna().nunique()),
        "value": g.first(),            # first non-empty value in the group
        "time_corrected": df.groupby("hour_start_utc", sort=True)["time_corrected"].any(),
    })
    conflict = out["n_distinct"] > 1
    out.loc[conflict, "value"] = np.nan
    conflicts = df[df["hour_start_utc"].isin(out.index[conflict])].assign(source=source)
    stats = {
        "raw_rows": len(df),
        "unique_hours": len(out),
        "identical_duplicates_dropped": int((out.loc[~conflict, "n_rows"] - 1).sum()),
        "conflicting_hours": int(conflict.sum()),
    }
    out = out[["value", "time_corrected"]].assign(dup_conflict=conflict)
    return out, stats, conflicts


def flag_values(v: pd.Series) -> pd.DataFrame:
    """v is indexed by hour_start_utc, sorted. Returns boolean flag columns."""
    t = v.index.to_series()
    new_run = (v != v.shift()) | (t.diff() != pd.Timedelta(hours=1)) | v.isna()
    run_len = v.groupby(new_run.cumsum()).transform("size")
    return pd.DataFrame({
        "missing": v.isna(),
        "negative": v < 0,
        "impossible": v > MAX_PLAUSIBLE,
        "stuck": v.notna() & (run_len >= STUCK_RUN_HOURS),
    }, index=v.index)


def good_days_per_month(v: pd.Series) -> pd.Series:
    f = flag_values(v)
    real = ~(f["missing"] | f["negative"] | f["impossible"])
    local_day = v.index.tz_convert(TZ).normalize().tz_localize(None)
    hours_per_day = real.groupby(local_day).sum()
    good = hours_per_day >= GOOD_DAY_HOURS
    return good.groupby(good.index.to_period("M")).sum().astype(int)


def print_month_table(title: str, counts: pd.Series, first: str, last: str) -> None:
    months = pd.period_range(first, last, freq="M")
    counts = counts.reindex(months, fill_value=0)
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    print(f"\n{title}  (* = Nov-Feb month with < 20 good days)")
    print("Year  " + " ".join(f"{m:>4}" for m in names) + "  Total")
    for year in range(months[0].year, months[-1].year + 1):
        cells, total = [], 0
        for m in range(1, 13):
            p = pd.Period(f"{year}-{m:02d}", "M")
            if p not in counts.index:
                cells.append("   -")
                continue
            n = int(counts[p])
            total += n
            cells.append(f"{n:>3}{'*' if m in WINTER and n < 20 else ' '}")
        print(f"{year}  " + " ".join(cells) + f"  {total:>5}")
    print(f"Total good days: {int(counts.sum()):,}")


def describe(label: str, idx: pd.DatetimeIndex) -> str:
    loc = idx.tz_convert(TZ)
    return f"{label}: first {loc.min():%Y-%m-%d %H:%M} local, last {loc.max():%Y-%m-%d %H:%M} local"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    per_source, all_conflicts = {}, []

    print("STEP 1 - load and de-duplicate each source")
    for source in ("8634", "233470"):
        raw = load_raw(source)
        bad_tz = raw.attrs["bad_tz"]
        raw = apply_time_corrections(raw, source)
        raw.attrs["bad_tz"] = bad_tz
        clean, stats, conflicts = dedupe(raw, source)
        per_source[source] = clean
        all_conflicts.append(conflicts)
        print(f"  {source}: expected {EXPECTED_ROWS[source]:,} rows, got {stats['raw_rows']:,} "
              f"(diff {stats['raw_rows'] - EXPECTED_ROWS[source]:+,}); unique hours {stats['unique_hours']:,}; "
              f"with a value {int(clean['value'].notna().sum()):,}; "
              f"identical duplicates dropped {stats['identical_duplicates_dropped']}; "
              f"conflicting hours {stats['conflicting_hours']}; time-zone mismatches {raw.attrs['bad_tz']}")
        print("    " + describe("range", clean.index))

    a, b = per_source["8634"], per_source["233470"]

    print("\nSTEP 2 - compare hours where both sources have a value")
    both = a["value"].notna() & b["value"].reindex(a.index).notna()
    va, vb = a.loc[both, "value"], b["value"].reindex(a.index)[both]
    diff = (va - vb).abs()
    n_match = int((diff < 0.05).sum())
    print(f"  hours with a value in both: {int(both.sum()):,}")
    print(f"  identical (|diff| < 0.05 µg/m³): {n_match:,}; different: {int(both.sum()) - n_match:,}")
    if len(diff):
        t = diff.idxmax()
        print(f"  biggest difference: {diff.max():.1f} µg/m³ at {t.tz_convert(TZ):%Y-%m-%d %H:%M} local "
              f"(8634={va[t]}, 233470={vb[t]})")
        big = diff[diff >= 1]
        print(f"  hours differing by >= 1 µg/m³: {len(big):,}")

    print("\nSTEP 3 - merge (8634 first, 233470 fills gaps and extends)")
    m = a.rename(columns={"value": "value_8634", "dup_conflict": "conflict_8634",
                          "time_corrected": "tc_8634"}).join(
        b.rename(columns={"value": "value_233470", "dup_conflict": "conflict_233470",
                          "time_corrected": "tc_233470"}), how="outer")
    m["in_8634"] = m.index.isin(a.index)
    m["value_ugm3"] = m["value_8634"].where(m["value_8634"].notna(), m["value_233470"])
    m["source"] = np.select(
        [m["value_8634"].notna(), m["value_233470"].notna(), m["in_8634"]],
        ["8634", "233470", "8634"], default="233470")
    m = m.sort_index()

    f = flag_values(m["value_ugm3"])
    f["dup_conflict"] = m["conflict_8634"].fillna(False).astype(bool) | m["conflict_233470"].fillna(False).astype(bool)
    # Flag rows whose chosen value came from a time-corrected reading.
    tc = np.where(m["source"] == "8634", m["tc_8634"].fillna(False), m["tc_233470"].fillna(False))
    f["time_corrected_-5h"] = tc.astype(bool) & m["value_ugm3"].notna().to_numpy()
    m["flag"] = f.apply(lambda r: ";".join(c for c in f.columns if r[c]) or "ok", axis=1)

    out = pd.DataFrame({
        "hour_start_utc": m.index,
        "hour_start_local": m.index.tz_convert(TZ),
        "value_ugm3": m["value_ugm3"].to_numpy(),
        "source": m["source"].to_numpy(),
        "location_id": m["source"].astype(int).to_numpy(),
        "sensor_id": m["source"].map(SENSOR_OF).to_numpy(),
        "flag": m["flag"].to_numpy(),
        "value_8634": m["value_8634"].to_numpy(),
        "value_233470": m["value_233470"].to_numpy(),
    })
    out_path = OUT_DIR / "pm25_8634_hourly.parquet"
    out.to_parquet(out_path, index=False)

    print(f"  merged rows: {len(out):,}  ->  {out_path.relative_to(PROJECT_ROOT)}")
    print("  " + describe("range", m.index))
    for s in ("8634", "233470"):
        rows = out[out["source"] == s]
        print(f"  source {s}: {len(rows):,} rows, {int(rows['value_ugm3'].notna().sum()):,} with a value")
    filled = int((m["value_8634"].isna() & m["in_8634"] & m["value_233470"].notna()).sum())
    extended = int((~m["in_8634"] & m["value_233470"].notna()).sum())
    print(f"  233470 values used: {filled:,} filling empty 8634 hours, "
          f"{extended:,} for hours 8634 has no row (gaps and after it ends)")

    print("\nSTEP 4 - flags (rows are kept, never deleted)")
    for c in f.columns:
        print(f"  {c:<13} {int(f[c].sum()):>7,}")
    print(f"  {'ok':<13} {int((out['flag'] == 'ok').sum()):>7,}")

    conflicts = pd.concat(all_conflicts)
    if len(conflicts):
        conflicts.to_csv(OUT_DIR / "duplicate_conflicts.csv", index=False)

    print("\nSTEP 5 - good days per month (local day with >= 18 real hours)")
    before = good_days_per_month(a["value"])
    after = good_days_per_month(m["value_ugm3"])
    print_month_table("BEFORE gap-fill: 8634 only", before, "2019-05", "2025-03")
    print_month_table("AFTER gap-fill: 8634 + 233470", after, "2019-05", "2026-02")
    months = pd.period_range("2019-05", "2026-02", freq="M")
    pd.DataFrame({
        "month": months.astype(str),
        "good_days_before": before.reindex(months, fill_value=0).to_numpy(),
        "good_days_after": after.reindex(months, fill_value=0).to_numpy(),
    }).to_csv(OUT_DIR / "good_days_per_month.csv", index=False)


if __name__ == "__main__":
    main()
