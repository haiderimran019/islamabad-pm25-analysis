# Does weather help predict tomorrow's PM2.5?

The [first attempt](next_day_forecast.md) used PM2.5 history only and ended with a guess: to do clearly
better, you'd need weather. This tests the guess. Code: `src/backtest_weather.py`.

## Short answer

**Yes, if you use a forecast of tomorrow's weather. Today's weather alone adds little.**

- Adding a day-ahead weather forecast cuts the error of the PM2.5-only model by a further **5.7%**
  (95% interval 0.8 to 10.5), and by 8.0% in winter (0.6 to 14.3).
- Adding only the weather already observed at the airport cuts it by 2.0%, and that interval includes
  zero (−0.5 to 4.3). In winter it is 4.3% (0.7 to 7.9).
- Against "tomorrow = today", the best usable model has **17.4%** less error (11.6 to 23.0).

![What each source adds](figures/06_weather_gain.png)

## How it was tested

Every quarter from July 2021, each model is refitted on all earlier days and forecasts the next quarter.
That gives 1,292 forecasts across five winters, instead of the single split used before.

Three things keep the test fair:

1. **Tomorrow's real weather is never used as if it were known.** The model marked "ceiling" does use
   it, only to show how much perfect weather information could add.
2. **The forecast must have been published in time.** GFS runs take 4 to 5 hours to come out. The value
   for 23:00 tomorrow comes from a run that isn't out by midnight, so that hour is dropped.
3. **Errors on nearby days are related**, so intervals resample 14-day blocks instead of single days.

## Winter and wind

![Winter wind](figures/07_winter_wind.png)

Winter days are split into four equal groups by average wind speed. Mean PM2.5 falls from 102 to 77 µg/m³
from the calmest group to the windiest, and days above 150 fall from 13.2% to 2.9%. This is an
association: windy days also differ in other ways, such as rain and passing weather fronts.

## Warning about very bad days

There were 55 days above 150 µg/m³ in the backtest.

| Rule | Caught | False alarms | Precision |
|---|---|---|---|
| Today is above 150 | 40 (73%) | 16 | 71% |
| Forecast is above 150 | 24 (44%) | 6 | 80% |
| Alert model, threshold picked on past data | 44 (80%) | 40 | 52% |

The alert model catches four more days and raises 24 more false alarms. Whether that is better depends
on what a missed day costs. The simple rule is still a reasonable choice.

## What this doesn't show

- The weather-forecast model is scored on 622 days in two winters, because earlier GFS wind forecasts
  aren't archived. Its interval is wide.
- With perfect weather the error only falls 20.9%. Most of what's left isn't explained by daily
  temperature, humidity, wind and rain at the airport.
- Over all 19 folds, boosted trees were no better than "tomorrow = today" with confidence (4.3%, −8.7 to
  14.3). They did well only in the later folds, once they had more winters to learn from.
