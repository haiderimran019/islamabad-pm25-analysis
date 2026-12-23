PY = uv run

.PHONY: setup live replay all warehouse analysis forecast dashboard test download
setup:            ## install the locked dependencies
	uv sync
all: warehouse analysis forecast replay dashboard test   ## everything that needs no API key
warehouse:        ## DuckDB star schema + data tests
	$(PY) src/build_warehouse.py
analysis:         ## when is it worst?
	$(PY) src/analysis_when_worst.py
forecast: warehouse   ## Part B single split, Part C rolling backtest with weather, charts
	$(PY) src/predict_next_day.py
	$(PY) src/backtest_weather.py
	$(PY) src/plot_backtest.py
dashboard:        ## site/index.html
	$(PY) src/build_dashboard.py
test:
	$(PY) pytest -q
download:         ## re-download raw data (OpenAQ needs a key in .env, weather does not)
	$(PY) src/download_hours.py
	$(PY) src/build_hourly.py
	$(PY) src/download_weather.py
live:             ## load new sensor files and issue tomorrow's forecast (no key needed)
	$(PY) src/live.py update
replay:           ## score the live model on every day since the monitor stopped
	$(PY) src/live.py replay
