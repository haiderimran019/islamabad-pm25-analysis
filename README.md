# Islamabad PM2.5: when is the air worst, and can we predict it?

[![CI](https://github.com/haiderimran019/islamabad-pm25-analysis/actions/workflows/ci.yml/badge.svg)](https://github.com/haiderimran019/islamabad-pm25-analysis/actions/workflows/ci.yml)

**A pipeline that issues a PM2.5 forecast for Islamabad every evening and keeps a public record of how
wrong it was.** It was built on seven years of hourly readings from the city's only reference-grade monitor
(the US Embassy monitor, via [OpenAQ](https://openaq.org)), joined with airport weather and archived
weather forecasts in a tested DuckDB warehouse.

That monitor went silent in February 2026. Five low-cost sensors, each calibrated against it while both were
running, now carry the forecast. No API key or server is needed: GitHub Actions runs it once a day.

**[See tomorrow's forecast](https://haiderimran019.github.io/islamabad-pm25-analysis/)** · [Forecast with weather](reports/forecast_with_weather.md) · [5-page report (PDF)](reports/Islamabad_PM25_Report.pdf)

![Error reduction by model: PM2.5 history only 11.6%, plus airport weather 13.8%, plus a weather forecast for tomorrow 17.4%, ceiling 20.9%](reports/figures/06_weather_gain.png)

---

## Key findings

| Question | Answer |
|---|---|
| Worst months | **December (109 µg/m³)** and **January (105)**, about 4× August (26) |
| Worst hours | **7 pm** all year; in winter also **8 am** |
| Day of week | No meaningful effect (every weekday within ±2 µg/m³) |
| How often unsafe | **97%** of days exceed the WHO 24-h guideline (15 µg/m³); 62% exceed 35 |
| Very bad days (>150) | 60 days, **all in Nov–Jan**; the worst was 15 Jan 2024 (256 µg/m³) |
| Next-day forecast | **17% less error** than "tomorrow = today" with a weather forecast (95% interval 12–23%), against 12% from PM2.5 history alone |
| Does it hold on new data? | On **290 days after the monitor stopped**, the forecast had 11% less error than "tomorrow = today" (4–17%). With readings five days old, as they usually are, it beat the monthly average by 17% (4–26%) |
| Wind | On the calmest quarter of winter days PM2.5 averages 102 µg/m³ and 13% of days pass 150. On the windiest quarter it's 77 and 3% |
| Warning about >150 days | An alert model catches 44 of 55, against 40 for "same as today", but raises 40 false alarms instead of 16 |

Data: **49,856 hourly readings** and **2,037 complete days**, 23 May 2019 to 16 Feb 2026.

---

## How it fits together

```mermaid
flowchart LR
  A[OpenAQ API<br>PM2.5, two feeds] --> C[build_hourly.py<br>dedupe, fix clock, flag]
  B[Airport METAR<br>half-hourly] --> D[download_weather.py<br>range checks, hourly]
  G[GFS forecasts<br>made a day earlier] --> D
  C --> W[(DuckDB<br>staging → core → mart)]
  D --> W
  W --> T{8 SQL data tests}
  T --> F[Rolling backtest]
  T --> P[Season and hour analysis]
  F --> S[Dashboard and reports]
  P --> S
```

```
sql/        01 staging, 02 star schema, 03 marts and point-in-time features, tests/ (one query per rule)
src/        ingestion, cleaning, analysis, forecasting, charts, dashboard and PDF
tests/      unit tests, including checks that no forecast can see the future
data/       processed Parquet files (raw API responses are git-ignored)
reports/    write-ups, figures, result tables, PDF
site/       dashboard template and the built page
docs/       station survey, download plan, data problems found
```

---

## The daily forecast

```mermaid
flowchart LR
  S[OpenAQ public archive<br>5 low-cost sensors] --> U[Load new files<br>re-read the last 7 days]
  U --> K[Calibrate to the<br>reference monitor]
  W[GFS weather forecast<br>for tomorrow] --> F
  K --> F[Forecast tomorrow<br>with an 80% interval]
  F --> L[(live branch<br>readings + forecast log)]
  L --> P[Dashboard with<br>track record]
```

| Problem | What the pipeline does |
|---|---|
| Files arrive late or change | Re-reads the last 7 days and replaces them. Running it twice changes nothing |
| Low-cost sensors read low | One calibration line per sensor, fitted on 33 to 230 shared days. The median of at least two sensors is used |
| The archive runs about 4 days behind | The model is fitted for the exact gap between the newest reading and tomorrow |
| Data gets too old | Past 7 days it refuses to forecast and the job fails |
| Track records can be tidied up later | Each forecast is written once, before the day, and never edited |

**Does it work on days it never saw?** The model is trained on the reference monitor only, then replayed on the
290 days since. Error is mean absolute error in µg/m³:

| Newest reading | Model | Month average | Same as last reading | Gain over the better one |
|---|---|---|---|---|
| 1 day before | **7.9** | 14.9 | 8.9 | 11% (4 to 17) |
| 3 days before | **11.2** | 14.9 | 14.0 | 20% (14 to 27) |
| 5 days before (usual) | **12.4** | 14.9 | 16.1 | 17% (4 to 26) |
| 7 days before | **12.7** | 14.9 | 18.1 | 14% (1 to 24) |

Two cautions. On winter days alone (61 so far) the gain at five days is 18%, but its interval includes zero. And the
"actual" values here are calibrated sensors, not the reference monitor: on weeks left out of the fit they
missed it by 15 µg/m³ on average, on days averaging 101.

Code: [`src/live.py`](src/live.py) · [workflow](.github/workflows/daily.yml) · [scores](reports/tables/live_replay_scores.csv)

---

## Run it

You need [uv](https://docs.astral.sh/uv/). The processed data is included, so no API key is needed.

```bash
uv sync
```
```bash
make all
```
```bash
make live
```

`make live` loads the newest readings and prints a forecast for tomorrow.

`make all` builds the warehouse, runs the data tests, re-runs both forecasts, redraws the charts and
the dashboard, and finishes with the unit tests. CI rebuilds the warehouse, runs both sets of tests and
re-runs the backtest on every pull request.

To rebuild from raw data, put a free [OpenAQ key](https://explore.openaq.org/register) in `.env` as
`OPENAQ_API_KEY=your-key` and run `make download` first. The weather sources need no key. The PDF
report is separate: `uv run src/make_report_pdf.py` (needs Google Chrome).

---

## Data

| | |
|---|---|
| Source | OpenAQ v3 API, `/v3/sensors/{id}/hours` |
| Main station | **8634**, "US Diplomatic Post: Islamabad" (StateAir), PM2.5 sensor `25066`, May 2019 – Mar 2025 |
| Gap-fill / extension | **233470**, "Islamabad" (AirNow), PM2.5 sensor `1343270`, Aug 2021 – Feb 2026 |
| Weather, observed | Islamabad International Airport (OPIS) METAR reports from the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/), about 27 km from the monitor |
| Weather, forecast | GFS values predicted one day ahead, archived by [Open-Meteo](https://open-meteo.com/en/docs/previous-runs-api), usable from 2024 |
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

### Forecasting with weather (`backtest_weather.py`)

- **Rolling origin:** 19 quarterly folds from Jul 2021 to Feb 2026. Each model is refitted on everything
  before the quarter, then scored on the quarter: 1,292 forecasts across five winters.
- **No peeking:** GFS values come from runs published before the 23:59 issue time, and their bias is
  corrected using earlier days only. The "ceiling" uses tomorrow's real weather, so it is labelled as a
  ceiling and never counted as a forecast.
- **Uncertainty:** 95% intervals from a 14-day block bootstrap. The 80% prediction interval covered
  80.1% of 1,101 days.

| Model (same 622 days, Apr 2024 – Feb 2026) | MAE | Less error than "tomorrow = today" |
|---|---|---|
| Tomorrow = today | 10.51 | — |
| Ridge, PM2.5 history | 9.29 | 11.6% (5.7 to 17.3) |
| Ridge + airport weather | 9.06 | 13.8% (8.2 to 19.2) |
| Boosted trees + airport weather | 8.89 | 15.4% (10.0 to 20.3) |
| **Ridge + weather forecast** | **8.68** | **17.4% (11.6 to 23.0)** |
| *Ceiling: tomorrow's real weather* | *8.32* | *20.9% (16.0 to 25.7)* |

Full results and what they don't show: [`reports/forecast_with_weather.md`](reports/forecast_with_weather.md).

### First attempt: PM2.5 only, one split (`predict_next_day.py`)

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

- The live forecast rests on low-cost sensors. If they drift, there is no longer a reference monitor to catch it.
- One monitor (the Diplomatic Enclave); other parts of Islamabad and Rawalpindi may differ.
- Coverage gaps: Nov 2021, Jan 2022 and Feb 2023 have fewer than 15 good days.
- January 2024, the worst month on record, comes from the AirNow feed only.
- The weather-forecast model could only be scored from April 2024, because older GFS wind forecasts aren't archived.
- Airport weather is measured about 27 km from the monitor.
- Wind and PM2.5 move together, but this is an association, not proof of cause.

## Next steps

- Use the OpenAQ API, which needs a key, to get readings up to the day before. The replay puts the error at 10.1 then, against 12.4 now.
- Test ECMWF forecasts and mixing height, which may explain winter build-ups better than surface wind.

---

## Data source and credit

Air-quality data: **OpenAQ** ([openaq.org](https://openaq.org)), originally from the
**U.S. Department of State AirNow/StateAir** program. Weather: Iowa Environmental Mesonet
(airport METAR) and Open-Meteo (NOAA GFS). Please cite OpenAQ and the original
provider when reusing the data.

## License

Code: [MIT](LICENSE). The data belongs to its providers and keeps their terms.
