PY = uv run

.PHONY: setup all warehouse analysis forecast replay dashboard test live download report
setup:                ## install the locked dependencies
	uv sync
all: warehouse analysis forecast replay dashboard test   ## everything that needs no network and no key
warehouse:            ## DuckDB star schema + data tests
	$(PY) src/build_warehouse.py
analysis:             ## when is it worst?
	$(PY) src/analysis_when_worst.py
forecast: warehouse   ## first attempt, rolling backtest with weather, charts
	$(PY) src/predict_next_day.py
	$(PY) src/backtest_weather.py
	$(PY) src/plot_backtest.py
replay: warehouse     ## score the live model on every day since the monitor stopped
	$(PY) src/live.py replay
dashboard: warehouse  ## site/: the page, forecast.json and track_record.csv
	$(PY) src/build_dashboard.py
test:
	$(PY) pytest -q
live: warehouse       ## load new sensor files, issue tomorrow's forecast, rebuild the page (network, no key)
	$(PY) src/live.py update
	$(PY) src/build_dashboard.py
download:             ## re-download raw data (OpenAQ needs a key in .env, weather does not)
	$(PY) src/download_hours.py
	$(PY) src/build_hourly.py
	$(PY) src/download_weather.py
report:               ## the PDF report (needs Google Chrome)
	$(PY) src/make_report_pdf.py
