PY = .venv/bin/python

.PHONY: setup all warehouse analysis forecast dashboard test download
setup:            ## create the virtual environment
	python3.12 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
all: warehouse analysis forecast dashboard test   ## everything that needs no API key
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
	$(PY) -m pytest -q tests
download:         ## re-download raw data (OpenAQ needs a key in .env, weather does not)
	$(PY) src/download_hours.py
	$(PY) src/build_hourly.py
	$(PY) src/download_weather.py
