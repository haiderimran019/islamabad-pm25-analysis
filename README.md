# Islamabad PM2.5

A daily forecast of tomorrow's air quality in Islamabad, for anyone who lives there, with a public record of how
wrong each forecast was. PM2.5 is fine dust and smoke, small enough to breathe deep into the lungs.

**[See the latest forecast](https://haiderimran019.github.io/islamabad-pm25-analysis/)**

![The page: a forecast of 78 µg/m³ for 25 December, what it means against the WHO guideline, and the cleanest hours of a usual December day](docs/screenshot.png)

## What you can do

- See tomorrow's PM2.5 with a likely range, and how it compares with the World Health Organization (WHO) guideline.
- Find the hours that are usually cleanest and worst this month.
- Check past forecasts against what the sensors measured.
- Explore every day since 2019.
- Use the [open data feed](docs/data_feed.md): `forecast.json` and `track_record.csv`, no key needed.

## What I found

- **Winter is worst.** December averages 109 µg/m³, about four times August (26).
- **97% of days** are above the WHO daily guideline of 15 µg/m³.
- **A weather forecast helps.** It cuts the error by **17%** against "tomorrow = today" (95% interval 12% to 23%).
- **It held up on new data.** Over 290 later days, with readings five days old, the average miss was 12.4 µg/m³,
  against 14.9 for the usual level of the month.

More: [when the air is worst](reports/when_worst.md), [forecasting with weather](reports/forecast_with_weather.md),
[5-page PDF](reports/Islamabad_PM25_Report.pdf).

## How it works

```mermaid
flowchart LR
  A[5 low-cost sensors] --> B[Calibrate to the<br>US Embassy monitor]
  B --> D[Forecast tomorrow]
  C[Weather forecast] --> D
  D --> E[Page, data feed<br>and track record]
```

The model learned from nearly seven years of hourly readings, kept in a small database (DuckDB) with automatic data
checks. The embassy monitor stopped in February 2026, so calibrated low-cost sensors now stand in for it. GitHub
Actions runs the job every evening, and after each code change. [Full method](docs/method.md).

## Run it

You need [uv](https://docs.astral.sh/uv/), a Python installer. The data is included.

```bash
uv sync
make all     # rebuild everything and run the tests
make live    # fetch new readings, forecast tomorrow, rebuild the page
```

Then open `site/index.html`.

## Limits

- Sensor readings arrive about four days late, so the forecast works from old data.
- No reference monitor is left to check the sensors against.
- It estimates the air at the embassy monitor's site. Other areas may differ.
- This is a student project, not an official warning.

## Licence

Code: [MIT](LICENSE). Data: [OpenAQ](https://openaq.org), [Open-Meteo](https://open-meteo.com/) and the
[Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/), under their own terms.
