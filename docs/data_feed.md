# Open data feed

The daily job publishes two small files next to the page. They need no key, and any website can read them.

| File | What it holds |
|---|---|
| [forecast.json](https://haiderimran019.github.io/islamabad-pm25-analysis/forecast.json) | The newest forecast, the newest sensor estimate, and notes on units, method, licence and sources |
| [track_record.csv](https://haiderimran019.github.io/islamabad-pm25-analysis/track_record.csv) | Every forecast ever issued, with its result |

```python
import pandas as pd
pd.read_csv("https://haiderimran019.github.io/islamabad-pm25-analysis/track_record.csv")
```

All PM2.5 values are in µg/m³ and are the mean of one day in Islamabad (UTC+5). Days are `YYYY-MM-DD`.

## Fields of a forecast

These are in `track_record.csv`, and under `forecast` in `forecast.json`.

| Field | Meaning |
|---|---|
| `issued_at_utc` | When the forecast was written, in UTC. Always before `target_day` begins in Islamabad |
| `target_day` | The day being forecast |
| `last_data_day` | The newest day with sensor readings when it was issued |
| `gap_days` | Age of the data: days from `last_data_day` to `target_day`. Usually 5, never more than 7 |
| `forecast` | The forecast |
| `lo80`, `hi80` | The 80% interval. The real value should fall inside about 8 times in 10 |
| `same_as_last_reading` | A simple rule to beat: the value on `last_data_day` |
| `month_average` | Another simple rule: the average for that month, 2019 to 2026 |

`track_record.csv` adds the result. These are empty until the sensor files arrive, about four days later.

| Field | Meaning |
|---|---|
| `sensor_estimate` | What the calibrated sensors measured. This is not a reference monitor |
| `error` | `forecast` minus `sensor_estimate` |
| `inside_interval` | `True` if the estimate fell between `lo80` and `hi80` |

## Other fields in forecast.json

| Field | Meaning |
|---|---|
| `schema_version` | Now 1. It goes up if a field is renamed, removed or changes meaning. New fields can appear without a change |
| `generated_at_utc` | When the file was written |
| `forecast` | The newest forecast, or `null` if none has been issued yet |
| `latest_sensor_estimate` | The newest complete day: `day`, its estimate `pm25`, and how many `sensors` it is based on |
| `place`, `pollutant`, `unit`, `statistic` | What is being forecast, and where |
| `method`, `limits` | How it is made, and what it can't tell you |
| `license`, `sources`, `links` | Terms, credits and related pages |

## Before you use it

- **Check `target_day`.** If the job fails, the last forecast stays in the file and gets old.
- A forecast is never edited. A result can change if OpenAQ corrects a sensor file.
- The code is MIT. The readings and weather belong to their providers and keep their terms, so credit
  [OpenAQ](https://openaq.org), [Open-Meteo](https://open-meteo.com/) (CC BY 4.0) and the
  [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/).
- This is a student project, not an official air quality warning.
