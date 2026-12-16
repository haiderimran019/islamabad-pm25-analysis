# Islamabad PM2.5: when is the air worst, and can we predict it?

An end-to-end analysis of seven years of hourly PM2.5 readings from Islamabad's only
reference-grade air-quality monitor (the US Embassy monitor, via [OpenAQ](https://openaq.org)).
It covers data discovery, cleaning, a seasonal and daily analysis, and a next-day forecast,
and ends in a 5-page report.

📄 **Report:** [`reports/Islamabad_PM25_Report.pdf`](reports/Islamabad_PM25_Report.pdf)

---

## Key findings

| Question | Answer |
|---|---|
| Worst months | **December (109 µg/m³)** and **January (105)**, about 4× August (26) |
| Worst hours | **7 pm** all year; in winter also **8 am** |
| Day of week | No meaningful effect (every weekday within ±2 µg/m³) |
| How often unsafe | **97%** of days exceed the WHO 24-h guideline (15 µg/m³); 62% exceed 35 |
| Very bad days (>150) | 60 days, **all in Nov–Jan**; the worst was 15 Jan 2024 (256 µg/m³) |
| Next-day forecast | Typical error **±10 µg/m³** (±17 in winter), only ~6% better than "tomorrow = today" |
| Spike days | Missed by every PM2.5-only model, so **weather data** is the next step |

Data: **49,856 hourly readings** and **2,037 complete days**, 23 May 2019 to 16 Feb 2026.

---

## Repository layout

```
.
├── src/
│   ├── openaq_client.py         # minimal OpenAQ v3 client (key from .env, retries, key never logged)
│   ├── download_hours.py        # step 1: download hourly PM2.5 pages (resumable)
│   ├── build_hourly.py          # step 2: clean, de-duplicate, time-correct, merge, flag
│   ├── analysis_when_worst.py   # step 3: month / hour / weekday / year analysis + charts
│   ├── predict_next_day.py      # step 4: next-day forecast models + evaluation
│   └── make_report_pdf.py       # step 5: 5-page PDF report (HTML/CSS -> headless Chrome)
├── data/
│   ├── raw/                     # API responses as received (git-ignored, re-downloadable)
│   └── processed/               # pm25_8634_hourly.parquet + good-day counts
├── reports/
│   ├── Islamabad_PM25_Report.pdf
│   ├── when_worst.md            # Part A write-up
│   ├── next_day_forecast.md     # Part B write-up
│   ├── figures/                 # PNG charts
│   └── tables/                  # CSV results
├── docs/
│   ├── stations_islamabad.md    # all 41 PM2.5 locations within 25 km
│   ├── download_plan.md         # download design (format, row counts, time zones)
│   └── data_issues.md           # data problems found and how they were handled
├── requirements.txt
└── .env                         # OPENAQ_API_KEY=... (git-ignored, create yourself)
```

---

## Quick start

**Requirements:** Python 3.12, plus Google Chrome (only needed for the PDF step).

```bash
python3.12 -m venv .venv
```
```bash
.venv/bin/pip install -r requirements.txt
```

**Re-run the analysis from the included processed data (no API key needed):**

```bash
.venv/bin/python src/analysis_when_worst.py
```
```bash
.venv/bin/python src/predict_next_day.py
```
```bash
.venv/bin/python src/make_report_pdf.py
```

**Rebuild everything from scratch (needs a free OpenAQ API key):**

1. Create an account at [explore.openaq.org](https://explore.openaq.org/register) and copy your API key.
2. Create a `.env` file in the project root containing `OPENAQ_API_KEY=your-key`.
3. Run the pipeline:

```bash
.venv/bin/python src/download_hours.py
```
```bash
.venv/bin/python src/build_hourly.py
```

The download makes about 81 API calls (roughly 2 minutes). Every script prints row counts
and date ranges after each step.

---

## Data

| | |
|---|---|
| Source | OpenAQ v3 API, `/v3/sensors/{id}/hours` |
| Main station | **8634**, "US Diplomatic Post: Islamabad" (StateAir), PM2.5 sensor `25066`, May 2019 – Mar 2025 |
| Gap-fill / extension | **233470**, "Islamabad" (AirNow), PM2.5 sensor `1343270`, Aug 2021 – Feb 2026 |
| Instrument | Government reference monitor (OpenAQ `isMonitor = true`) |
| Resolution | Hourly, µg/m³ |
| Time zone | Stored as UTC; analysed in `Asia/Karachi` (UTC+5, no DST since 2009) |

8634 and 233470 are two data feeds of **the same physical monitor**: on overlapping hours
the values match exactly (outside one known error period, below). Only real sensor
measurements are used; no modelled or satellite data.

### Processed table: `data/processed/pm25_8634_hourly.parquet`

| Column | Meaning |
|---|---|
| `hour_start_utc`, `hour_start_local` | Start of the hour (UTC and Asia/Karachi) |
| `value_ugm3` | Chosen PM2.5 value (8634 first, else 233470) |
| `source` | `8634` or `233470`: which feed the value came from |
| `location_id`, `sensor_id` | OpenAQ IDs for that source |
| `flag` | `ok`, `missing`, `negative`, `impossible` (>1000), `stuck` (same value ≥6 h), `dup_conflict`, `time_corrected_-5h` |
| `value_8634`, `value_233470` | Both raw values, kept for auditing |

54,695 rows; nothing is ever deleted, and problem values are flagged instead.

---

## Method

### Cleaning (`build_hourly.py`)

1. **De-duplicate** on `(sensor, hour_start_utc)`. Identical repeats are merged; conflicting ones are flagged.
2. **Time correction:** from 2023-07-13 17:00 to 2023-11-02 17:00 (local), 8634 timestamps are
   5 hours late. Evidence: shifted by −5 h, 8634 matches 233470 on 2,119 of 2,122 hours
   (r = 0.999), and its daily cycle only looks normal after the shift. Corrected in code; the raw
   files stay untouched. Details: [`docs/data_issues.md`](docs/data_issues.md).
3. **Merge:** 8634 is preferred; 233470 fills empty hours and extends the series after 8634 ends.
   After correction the feeds agree on 15,959 of 15,963 shared hours.
4. **Flag** missing, negative, impossible and stuck values.

### Definitions

- **Real hour:** a value that is present and not flagged negative or impossible.
- **Good day:** a local day with **at least 18 real hours**. OpenAQ's own daily `observedCount`
  is *not* used, because it counts empty hours as observed.
- **Monthly average:** the mean of daily means for each year-month with ≥ 15 good days, then
  averaged across years with equal weight, so better-covered years don't dominate.
- **Weekday effect:** each day's mean minus its own year-month mean, which removes seasonality.

### Forecasting (`predict_next_day.py`)

- **Task:** at 23:59 local time on day D, predict the daily mean of D+1.
- **Split:** train on targets up to 2023-06-30 (1,043 pairs); test on 2023-07-01 to 2026-02-16
  (878 pairs, 3 winters). Time-ordered, with no shuffling and no future data in the features.
- **Features:** today's mean, yesterday's mean, 3-day and 7-day means, evening (18–24 h) and late
  (21–24 h) means, today's max, the day-to-day change, and the day of year (sin/cos).
- **Models:**

| Model | Test MAE | Winter MAE | Skill vs persistence | >150 days caught |
|---|---|---|---|---|
| Persistence (tomorrow = today) | 11.0 | 17.1 | — | **75%** |
| Monthly climatology | 18.9 | 32.6 | −73% | 0% |
| Ridge regression (log scale) | **10.3** | **16.8** | **+6%** | 38% |
| Gradient-boosted trees | 11.6 | 19.3 | −6% | 0% |

The regression is slightly more accurate on average but under-forecasts extremes (bias −7.6
µg/m³ in winter), so persistence is better for warning about very bad days.

---

## Limitations

- One monitor (the Diplomatic Enclave); other parts of Islamabad and Rawalpindi may differ.
- Coverage gaps: Nov 2021, Jan 2022 and Feb 2023 have fewer than 15 good days.
- January 2024, the worst month on record, comes from the AirNow feed only.
- A single train/test split; the forecasts use PM2.5 history only, with no weather data.
- The results describe *when* PM2.5 is high, not *why*.

## Next steps

- Add hourly weather observations (wind, temperature, humidity and fog, rain) from Islamabad Airport.
- Calibrate a live low-cost sensor (OpenAQ location 6135304, F-7/3; correlation 0.93 with the
  reference monitor, reading about 21% low) for current conditions.
- Rolling-origin evaluation across winters.

---

## Data source and credit

Air-quality data: **OpenAQ** ([openaq.org](https://openaq.org)), originally from the
**U.S. Department of State AirNow/StateAir** program. Please cite OpenAQ and the original
provider when reusing the data.
