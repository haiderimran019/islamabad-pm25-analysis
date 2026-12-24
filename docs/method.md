# Method and data

The detail behind the [README](../README.md). Results in full: [when the air is worst](../reports/when_worst.md),
[the first forecast](../reports/next_day_forecast.md) and [forecasting with weather](../reports/forecast_with_weather.md).

## How it fits together

```mermaid
flowchart LR
  A[OpenAQ API<br>PM2.5, two feeds] --> C[build_hourly.py<br>dedupe, fix clock, flag]
  B[Airport METAR<br>half-hourly] --> D[download_weather.py<br>range checks, hourly]
  G[GFS forecasts<br>made a day earlier] --> D
  C --> W[(DuckDB<br>staging, core, mart)]
  D --> W
  W --> T{8 SQL data tests}
  T --> F[Rolling backtest]
  T --> P[Season and hour analysis]
  F --> S[Dashboard and reports]
  P --> S
```

| Folder | What is in it |
|---|---|
| `sql/` | Staging, star schema, marts with point-in-time features, and one test query per rule |
| `src/` | Download, cleaning, analysis, forecasting, charts, dashboard, data feed and PDF |
| `tests/` | Unit tests, including checks that no forecast can see the future |
| `data/` | Processed Parquet files and the seed for the live job. Raw API responses are not in git |
| `reports/` | Write-ups, figures, result tables, PDF |
| `docs/` | This page, the [data feed](data_feed.md), the [station survey](stations_islamabad.md), the [download plan](download_plan.md) and [data problems found](data_issues.md) |

`site/` (the built page and feed), `state/` (your own live data) and `data/warehouse.duckdb` are made by the
commands and are not in git.

## The daily forecast (`live.py`)

The monitor went silent in February 2026. Five low-cost sensors, each calibrated against it while both were
running, now carry the forecast. GitHub Actions runs the job every evening at 18:17 Islamabad time, and also after
every code change. GitHub can start scheduled jobs late or skip them, so there is a second try at 20:47. The first
forecast issued for a day is the one that counts.

```mermaid
flowchart LR
  S[OpenAQ public archive<br>5 low-cost sensors] --> U[Load new files<br>re-read the last 7 days]
  U --> K[Calibrate to the<br>reference monitor]
  W[GFS weather forecast<br>for tomorrow] --> F
  K --> F[Forecast tomorrow<br>with an 80% interval]
  F --> L[(live branch<br>readings + forecast log)]
  L --> P[Page and<br>data feed]
```

| Problem | What the pipeline does |
|---|---|
| Files arrive late or change | Re-reads the last 7 days and replaces them. Running it twice changes nothing |
| Low-cost sensors read low | One calibration line per sensor, fitted on 33 to 230 shared days. The median of at least two sensors is used |
| The archive runs about 4 days behind | The model is fitted for the exact gap between the newest reading and tomorrow |
| Data gets too old | Past 7 days it refuses to forecast and the job fails |
| Track records can be tidied up later | Each forecast is written once, before the day, and never edited |

**Does it work on days it never saw?** The model is trained on the reference monitor only, then replayed on the
290 days since. Error is the mean absolute error (the average miss) in µg/m³, with 95% intervals for the gain:

| Newest reading | Model | Month average | Same as last reading | Gain over the better one |
|---|---|---|---|---|
| 1 day before | **7.9** | 14.9 | 8.9 | 11% (4 to 17) |
| 3 days before | **11.2** | 14.9 | 14.0 | 20% (14 to 27) |
| 5 days before (usual) | **12.4** | 14.9 | 16.1 | 16% (4 to 26) |
| 7 days before | **12.7** | 14.9 | 18.1 | 14% (1 to 24) |

Two cautions. On winter days alone (61 so far) the gain at five days is 18%, but its interval includes zero. And
the "actual" values here are calibrated sensors, not the reference monitor. On weeks left out of the fit they missed
it by 15 µg/m³ on average, on days averaging 101.

Scores: [live_replay_scores.csv](../reports/tables/live_replay_scores.csv) and
[live_calibration.csv](../reports/tables/live_calibration.csv).

## What the forecast means (`guidance.py`)

- **Levels:** the WHO 24-hour guideline for PM2.5 is 15 µg/m³. Its interim targets are 75, 50, 37.5 and 25
  ([WHO, 2021](https://www.who.int/publications/i/item/9789240034228)).
- **Advice:** WHO says people should adapt the timing and location of physical activity to reduce exposure, whenever
  possible ([WHO questions and answers](https://www.who.int/news-room/questions-and-answers/item/air-pollution-personal-interventions-and-risk-communication)).
  The page adds no other health claims.
- **Hours:** the average of every real hourly reading in that calendar month, 2019 to 2026. "Cleanest" and "worst"
  are the 3-hour stretches with the lowest and highest average. The daytime one ends by 8 pm. This is a usual day, not
  an hourly forecast, and the hours carry a [timing uncertainty of about an hour](data_issues.md).

## Data

| | |
|---|---|
| Source | OpenAQ v3 API, `/v3/sensors/{id}/hours` |
| Main station | **8634**, "US Diplomatic Post: Islamabad" (StateAir), PM2.5 sensor `25066`, May 2019 to Mar 2025 |
| Gap-fill and extension | **233470**, "Islamabad" (AirNow), PM2.5 sensor `1343270`, Aug 2021 to Feb 2026 |
| Weather, observed | Islamabad International Airport (OPIS) METAR reports from the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/), about 33 km from the monitor |
| Weather, forecast | GFS values predicted one day ahead, archived by [Open-Meteo](https://open-meteo.com/en/docs/previous-runs-api), usable from 2024 |
| Instrument | Government reference monitor (OpenAQ `isMonitor = true`) |
| Size | 49,856 real hourly readings and 2,037 complete days, 23 May 2019 to 16 Feb 2026 |
| Time zone | Stored as UTC, analysed in `Asia/Karachi` (UTC+5, no daylight saving since 2009) |

8634 and 233470 are two data feeds of **the same physical monitor**. On overlapping hours the values match exactly,
outside one known error period (below). The analysis uses real sensor measurements only.

### Processed table: `data/processed/pm25_8634_hourly.parquet`

| Column | Meaning |
|---|---|
| `hour_start_utc`, `hour_start_local` | Start of the hour (UTC and Asia/Karachi) |
| `value_ugm3` | Chosen PM2.5 value (8634 first, else 233470) |
| `source` | `8634` or `233470`: which feed the value came from |
| `location_id`, `sensor_id` | OpenAQ IDs for that source |
| `flag` | `ok`, `missing`, `negative`, `impossible` (>1000), `stuck` (same value for 6 hours or more), `dup_conflict`, `time_corrected_-5h` |
| `value_8634`, `value_233470` | Both raw values, kept for auditing |

54,695 rows. Nothing is deleted: problem values are flagged instead.

### Cleaning (`build_hourly.py`)

1. **De-duplicate** on `(sensor, hour_start_utc)`. Identical repeats are merged. Conflicting ones are flagged.
2. **Correct the clock.** From 2023-07-13 17:00 to 2023-11-02 17:00 (local), 8634 timestamps are 5 hours late.
   Shifted by 5 hours, 8634 matches 233470 on 2,119 of 2,122 hours (r = 0.999), and its daily cycle only looks
   normal after the shift. Corrected in code, with the raw files untouched. Details: [data_issues.md](data_issues.md).
3. **Merge.** 8634 is preferred. 233470 fills empty hours and extends the series after 8634 ends. After correction
   the feeds agree on 15,959 of 15,963 shared hours.
4. **Flag** missing, negative, impossible and stuck values.

### Definitions

- **Real hour:** a value that is present and not flagged negative or impossible.
- **Good day:** a local day with **at least 18 real hours**. OpenAQ's own daily `observedCount` is not used, because
  it counts empty hours as observed.
- **Monthly average:** the mean of daily means for each year-month with at least 15 good days, then averaged across
  years with equal weight, so better-covered years don't dominate.
- **Weekday effect:** each day's mean minus its own year-month mean, which removes the season.

## Testing the forecast with weather (`backtest_weather.py`)

- **Rolling origin:** 19 quarterly folds from Jul 2021 to Feb 2026. Each model is refitted on everything before the
  quarter, then scored on the quarter: 1,292 forecasts across five winters.
- **No peeking:** GFS values come from runs published before the 23:59 issue time, and their bias is corrected using
  earlier days only. The "ceiling" uses tomorrow's real weather, so it is never counted as a forecast.
- **Uncertainty:** 95% intervals from a 14-day block bootstrap. The 80% prediction interval covered 80.1% of 1,101 days.

| Model (same 622 days, Apr 2024 to Feb 2026) | Average miss | Less error than "tomorrow = today" |
|---|---|---|
| Tomorrow = today | 10.51 | baseline |
| Ridge, PM2.5 history | 9.29 | 11.6% (5.7 to 17.3) |
| Ridge + airport weather | 9.06 | 13.8% (8.2 to 19.2) |
| Boosted trees + airport weather | 8.89 | 15.4% (10.0 to 20.3) |
| **Ridge + weather forecast** | **8.68** | **17.4% (11.6 to 23.0)** |
| *Ceiling: tomorrow's real weather* | *8.32* | *20.9% (16.0 to 25.7)* |

An alert model for days above 150 µg/m³ catches 44 of 55, against 40 for "same as today", but raises 40 false alarms
instead of 16. On the calmest quarter of winter days PM2.5 averages 102 µg/m³ and 13% of days pass 150. On the windiest
quarter it's 77 and 3%.

### The first attempt: PM2.5 only, one split (`predict_next_day.py`)

- **Task:** at 23:59 local time on day D, predict the daily mean of D+1.
- **Split:** train on targets up to 2023-06-30 (1,043 pairs), test on 2023-07-01 to 2026-02-16 (878 pairs, 3 winters).
  In time order, with no shuffling and no future data in the features.
- **Features:** today's mean, yesterday's mean, 3-day and 7-day means, evening (18 to 24 h) and late (21 to 24 h)
  means, today's max, the day-to-day change, and the day of year.

| Model | Average miss | In winter | Against "tomorrow = today" | Days above 150 caught |
|---|---|---|---|---|
| Tomorrow = today | 11.0 | 17.1 | baseline | **75%** |
| Monthly average | 18.9 | 32.6 | 73% worse | 0% |
| Ridge regression (log scale) | **10.3** | **16.8** | **6% better** | 38% |
| Gradient-boosted trees | 11.6 | 19.3 | 6% worse | 0% |

The regression is slightly more accurate on average but under-forecasts extremes (bias −7.6 µg/m³ in winter), so
"tomorrow = today" is better for warning about very bad days.

## Limits

- The live forecast rests on low-cost sensors. If they drift, there is no longer a reference monitor to catch it.
- One monitor, in the Diplomatic Enclave. Other parts of Islamabad and Rawalpindi may differ.
- Nov 2021, Jan 2022 and Feb 2023 have fewer than 15 good days.
- January 2024, the worst month on record, comes from the AirNow feed only.
- The weather-forecast model could only be scored from April 2024, because older GFS wind forecasts aren't archived.
- Airport weather is measured about 33 km from the monitor.
- Wind and PM2.5 move together, but this is an association, not proof of cause.

## Next steps

- Use the OpenAQ API, which needs a key, to get readings up to two days before the forecast day. The replay puts the error at
  10.1 then, against 12.4 now.
- Test ECMWF forecasts and mixing height, which may explain winter build-ups better than surface wind.

## Rebuild from raw data

Put a free [OpenAQ key](https://explore.openaq.org/register) in `.env` as `OPENAQ_API_KEY=your-key` and run
`make download`. The weather sources need no key. The PDF report is separate: `make report` (needs Google Chrome).
