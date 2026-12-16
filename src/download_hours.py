"""Download hourly PM2.5 from OpenAQ and save each API page untouched.

Sources (both are the US Embassy monitor in Islamabad):
  location 8634   -> PM2.5 sensor 25066   (StateAir feed), 2019-05 .. 2025-03
  location 233470 -> PM2.5 sensor 1343270 (AirNow feed),   2021-08 .. 2026-02

Requests go one local calendar year at a time (Asia/Karachi, UTC+5), paged
1000 rows at a time. Pages already on disk are skipped, so a re-run resumes.

Output: data/raw/openaq/sensor=<id>/year=<YYYY>/page_<NNN>.json.gz
Usage:  .venv/bin/python src/download_hours.py
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from openaq_client import PROJECT_ROOT, OpenAQClient, load_api_key  # noqa: E402

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "openaq"
PAGE_SIZE = 1000

# sensor_id -> (location_id, first local year, last local year, last local date exclusive)
SOURCES = {
    25066: (8634, 2019, 2025, "2025-03-05"),
    1343270: (233470, 2021, 2026, "2026-03-01"),
}


def download_sensor(client: OpenAQClient, sensor_id: int, location_id: int,
                    first_year: int, last_year: int, end_exclusive: str) -> int:
    total = 0
    for year in range(first_year, last_year + 1):
        start = f"{year}-01-01T00:00:00+05:00"
        end = f"{year + 1}-01-01T00:00:00+05:00"
        if year == last_year:
            end = f"{end_exclusive}T00:00:00+05:00"
        year_dir = RAW_DIR / f"sensor={sensor_id}" / f"year={year}"
        year_dir.mkdir(parents=True, exist_ok=True)
        year_rows, page = 0, 1
        while True:
            out = year_dir / f"page_{page:03d}.json.gz"
            if out.exists():
                with gzip.open(out, "rt") as f:
                    n = len(json.load(f)["results"])
            else:
                data = client.get(
                    f"/v3/sensors/{sensor_id}/hours",
                    {"datetime_from": start, "datetime_to": end,
                     "limit": PAGE_SIZE, "page": page},
                )
                with gzip.open(out, "wt") as f:
                    json.dump(data, f)
                n = len(data["results"])
            year_rows += n
            if n < PAGE_SIZE:
                break
            page += 1
        total += year_rows
        print(f"  location {location_id} / sensor {sensor_id} / {year}: "
              f"{year_rows:,} rows in {page} page(s)")
    return total


def main() -> None:
    client = OpenAQClient(load_api_key())
    for sensor_id, (location_id, y0, y1, end_excl) in SOURCES.items():
        print(f"Downloading location {location_id} (sensor {sensor_id})")
        n = download_sensor(client, sensor_id, location_id, y0, y1, end_excl)
        print(f"  -> total {n:,} hourly rows for location {location_id}")
    print(f"Done. API calls made this run: {client.calls}")


if __name__ == "__main__":
    main()
