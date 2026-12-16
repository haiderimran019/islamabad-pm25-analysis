# Download plan: hourly PM2.5 from station 8634

> **Status:** executed 2026-12-16 with gap-fill and extension from 233470.
> A 5-hour clock error in 8634 (Jul–Nov 2023) was found afterwards and corrected;
> see [data_issues.md](data_issues.md).

**Station:** US Diplomatic Post: Islamabad, location **8634**, PM2.5 sensor **25066**
**Span:** 2019-05-23 to 2025-03-04 (local days, Asia/Karachi)

## Source

- Endpoint: OpenAQ v3 `/v3/sensors/25066/hours`, requested **one calendar
  year at a time** (`datetime_from` / `datetime_to`, with `limit=1000` and page
  through), so a page boundary never splits a day.
- About **44 to 51 requests**, with a pause of about 1.1 s between calls to stay
  under OpenAQ's per-minute limit. The key is read from `.env` and is never
  printed or logged.
- **Gap-fill (used):** also fetch `/v3/sensors/1343270/hours`
  (location 233470, the AirNow feed of the same monitor, about 29 requests) and
  use it **only to fill hours that are empty in 8634** during the overlap
  (Aug 2021 to Mar 2025). See "Why gap-fill" below.

## Files

| Stage | Path | Format | In git? |
|---|---|---|---|
| Raw | `data/raw/openaq/sensor=25066/year=YYYY/page_NNN.json.gz` | API response exactly as received, gzipped | No (ignored) |
| Clean | `data/processed/pm25_8634_hourly.parquet` | Parquet (one row per hour) | Yes |

Clean columns: `location_id`, `sensor_id`, `hour_start_utc`,
`hour_start_local`, `value_ugm3` (empty if missing), `source`
(`8634` or `233470`), `flag` (`ok`, `missing`, `negative`, `impossible`, `stuck`,
`dup_conflict`, `time_corrected_-5h`), plus the raw `value_8634` and `value_233470`.

Parquet keeps the data types and time zones exactly and is small.
Tools needed: Python 3 in `.venv` with `pandas` and `pyarrow`.

## Expected row count

- Calendar hours in the span: **50,712** (the most rows possible).
- Hourly rows implied by OpenAQ's daily summaries: **43,576** (about 44 pages).
- Rows with an actual value will be **fewer** than 43,576. In the two months I
  sampled, Jan 2020 had 0 of 720 rows empty, but Dec 2022 had **619 of 720**
  empty. The true count is **not verified** until the download.
- After each step the scripts report: rows, rows with a value, and the first and last
  timestamp (UTC and local).

## Time zones

- OpenAQ gives each hour as a UTC time plus a local time (+05:00). **UTC is
  the stored key**, and local time is derived from it with the IANA zone
  `Asia/Karachi`. Pakistan last used daylight saving in 2009, so throughout
  2019–2025 local time is simply UTC+5, with no repeated or skipped hours.
- Each row covers one hour, **labelled by its start**. This is verified: the
  hour `2024-12-08T00:00+05:00 -> 01:00+05:00` is the first hour of
  8 Dec local. "Hour of day" and "day" in the analysis will use **local time**,
  matching OpenAQ's daily summaries.

## Duplicates

- Key: (`sensor_id`, `hour_start_utc`). No duplicates were seen in the
  1,440 sampled hours.
- Same hour with the same value: keep one row and count how many were dropped.
- Same hour with different values: keep neither as "ok". Log both to
  `data/processed/duplicate_conflicts.csv`, flag the hour, and report the count.
- Paging overlap: `datetime_to` is exclusive, and the year windows don't overlap.

## Checks after download (before any analysis)

1. Rows per local day compared with OpenAQ's daily `observedCount`. List the
   mismatches.
2. Rebuild the "good days per month" table from **real non-empty hours**
   (a good day has at least 18 of 24 hours with a value), replacing the
   OpenAQ-summary version.
3. Spot-check 3 days against the earlier lookups (e.g. 2020-01-15, 2022-12-09,
   2024-12-08).
4. Nothing is deleted. Bad values are flagged, not removed.

## Why gap-fill (optional)

Locations 8634 and 233470 report the same monitor. On 2024-12-08 all 24 hours
are identical. On 2022-12-09, 8634 has **19 empty hours**, while 233470 has
values for all 24, and the 5 hours both feeds have match exactly. Without
gap-fill, winters 2022-23 and 2023-24 at 8634 are thin.
