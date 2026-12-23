# Can we predict tomorrow's PM2.5? (first attempt, PM2.5 history only)

**Data:** the same cleaned hourly series as `when_worst.md` (US Embassy monitor, May 2019 to Feb 2026).
Produced by `src/predict_next_day.py`; tables are `reports/tables/forecast_*.csv`.

> **Update:** weather has since been added and tested over 19 quarters. See [forecast_with_weather.md](forecast_with_weather.md).

## Short answer

**Yes, roughly, but almost entirely because tomorrow usually looks like today.**
Using only past PM2.5, tomorrow's daily average can be forecast to within about
**±10 µg/m³ on a typical day** (±17 in winter). The models we tried barely beat the
simple rule "tomorrow = today", and they're **worse than that rule on the most
dangerous days** (above 150 µg/m³). To do clearly better, we'd need weather data.

## How the test was set up

- **Forecast time:** the end of each day (23:59 Pakistan time), using only data up to then.
- **Target:** the next day's average PM2.5 (good days only, meaning at least 18 real hours).
- **Fair test:** models learned from **Jul 2019 to Jun 2023** (1,043 days) and were
  scored on **Jul 2023 to Feb 2026** (878 days, including 3 winters), which they
  never saw. Every model was scored on the same days.

| Model | What it does |
|---|---|
| Tomorrow = today | Repeats today's average (the benchmark to beat) |
| Month average | The usual level for tomorrow's month, from the training years |
| Linear model | A weighted mix of today, this evening, the last 7 days and the time of year |
| Boosted trees | A machine-learning model with the same inputs plus a few more |

## Results

![Error by model](figures/04_forecast_error_by_model.png)

Average error (MAE, in µg/m³); lower is better:

| Model | All days | Winter | Rest of year | vs "tomorrow = today" |
|---|---|---|---|---|
| Tomorrow = today | 11.0 | 17.1 | 7.4 | — |
| Month average | 18.9 | 32.6 | 11.0 | 73% worse |
| **Linear model** | **10.3** | **16.8** | **6.5** | **6% better** |
| Boosted trees | 11.6 | 19.3 | 7.1 | 6% worse |

**Does it get the air-quality band right?** The bands are ≤35, 35–75, 75–150 and >150.

| Model | Right band | Bad days (>75) caught | Very bad days (>150) caught |
|---|---|---|---|
| Tomorrow = today | 76% | 87% | **75% (36 of 48)** |
| Linear model | **79%** | 87% | 38% (18 of 48) |
| Boosted trees | 76% | 85% | 0% |

![Winter 2024-25](figures/05_forecast_winter_2024_25.png)

## What this means

1. **PM2.5 is "sticky".** Pollution builds up and clears over several days, so
   today's level is the best single clue for tomorrow (R² 0.85, meaning today
   explains about 85% of tomorrow's day-to-day variation).
2. **Every method misses sudden jumps.** The biggest misses are spikes such as 1 Jan 2025
   (actual 226, linear forecast 133) and 12 to 15 Jan 2024. Nothing in today's PM2.5
   says that tomorrow will be still and foggy. That information is in the **weather**.
3. **The models play it safe.** They forecast too low in winter (linear −7.6, boosted −10.7
   µg/m³ on average). The test winters were dirtier than the training winters, and
   models trained on milder years "pull" forecasts towards normal levels. That's why
   they catch fewer of the >150 days than simply repeating today does.
4. **Fancier isn't better here.** Boosted trees did worst of the three real models,
   because with only about 4 training winters there isn't enough data for a flexible model.

## Recommendation

- **For a usable forecast today:** "tomorrow = today", adjusted slightly by the linear
  model, is about as good as PM2.5 alone allows. **For health warnings on very bad
  days, use "tomorrow = today"**, because it catches 75% of >150 days, against 38% for the linear model.
- **To improve:** add **weather**, especially wind speed, temperature (cold nights
  trap smoke), humidity and fog, and rain. Islamabad Airport publishes real hourly
  weather observations, so that would be the next data source.

## Caveats

- One train/test split. The scores would shift somewhat with a different split.
- Only days with complete data for both today and tomorrow are scored (878 of
  about 960 test days).
- One monitor, as in Part A.
