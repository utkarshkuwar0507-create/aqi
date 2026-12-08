# AirScope · Air Quality Index Analysis and Prediction

AirScope collects hourly air quality and weather, builds a daily US EPA AQI series, trains three forecasting models, and serves the results through FastAPI, an HTML dashboard, and Streamlit. Bengaluru is the default. Delhi, Mumbai, Hyderabad, Chennai, and Kolkata use the same workflow.

[Architecture and methods](docs/ARCHITECTURE.md) · [API reference](docs/API.md) · [Project report and measured results](docs/REPORT.md) · [PostgreSQL schema](sql/schema.sql)

## Edit the prediction site

| File | Edit here |
| --- | --- |
| [web/index.html](web/index.html) | Page copy, sections, navigation, and filter choices |
| [web/observatory.css](web/observatory.css) | Screen layouts, map styling, charts, and theme colors |
| [web/styles.css](web/styles.css) | Base typography, themes, and controls |
| [web/dashboard.js](web/dashboard.js) | Charts, data filters, forecast display, and CSV download |
| [web/india.js](web/india.js) | India location library, live CAMS requests, and geography rendering |
| [web/world.js](web/world.js) | Interactive world map and country and capital search |
| [aqi/ml.py](aqi/ml.py) | Feature engineering, model training, and prediction |

Open the FastAPI address below after editing. Use **Bengaluru study** or `/?source=study` to preview the bundled 90-day study without an ingestion run. **AirScope CAMS**, **OpenAQ stations**, and **Synthetic demo** query FastAPI for the original six model cities.

Run `node scripts/build_dashboard.mjs` to regenerate the static site in `sites/airscope-aqi/dist`. The hosted dashboard and location library use Open-Meteo's CAMS global estimates. The dashboard shows current US AQI and the maximum hourly US AQI forecast for the following IST date. These gridded estimates can be shared by nearby places. They are distinct from station readings and the AirScope-trained forecasts. Run FastAPI with a recently refreshed warehouse and trained model to calculate new AirScope predictions.

### Location catalogs

The library includes 28 states, 8 union territories, and 7,330 settlements in the India extract of [GeoNames cities500](https://download.geonames.org/export/dump/) (CC BY 4.0). Searches without a catalog match also query [Open-Meteo geocoding](https://open-meteo.com/en/docs/geocoding-api). The region overview shows the AQI of the most populous catalog place for each state or territory. The city table requests readings for the current page and shows unavailable values explicitly. The map uses simplified boundaries from [DataMeet via geoBoundaries](https://www.geoboundaries.org/api/current/gbOpen/IND/ADM1/) (CC BY 2.5 India).

To regenerate the catalog, put `cities500.zip`, `admin1CodesASCII.txt`, and the simplified India ADM1 GeoJSON (named `india-boundaries.geojson`) in `data/india-sources`, then run `python scripts/build_india_catalog.py`. The editable outputs are in `web/india`.

Both India maps color each state or union territory by the current CAMS US AQI of its most populous cataloged city. Hover over an area to see the region, city, AQI category, and timestamp. Areas without a current reading appear neutral. Click a region to open its city readings, or use the state selector with the keyboard. Select a city to return to the dashboard with its live forecast.

The world directory lists the 194 United Nations members and observer states outside India. World map colors represent the live CAMS US AQI of each country’s most populous cataloged city. Capital markers use their own coordinates and AQI. Select a country to see both estimates on and below the map. To regenerate the catalog, put GeoNames `countryInfo.txt` and the [Natural Earth 1:110m country GeoJSON](https://www.naturalearthdata.com/downloads/110m-cultural-vectors/110m-admin-0-countries/) (named `world.geojson`) in `data/india-sources` alongside `cities500.zip`, then run `python scripts/build_world_catalog.py`.

## Windows 11 quick start

Use PowerShell from the extracted project folder. Install **Python 3.12 x64** and the Microsoft Visual C++ x64 Redistributable if an XGBoost or NumPy import reports a missing DLL. The commands use the virtual environment's Python directly, so PowerShell script activation is optional.

```powershell
py -3.12 -m venv .venv
Copy-Item .env.example .env
$aqiPython = ".\.venv\Scripts\python.exe"
& $aqiPython -m pip install -r requirements.txt -r requirements-tracking.txt
& $aqiPython -m aqi refresh --city Bengaluru --days 90
& $aqiPython -m aqi maintain --city Bengaluru --track
& $aqiPython -m uvicorn aqi.api:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. The last command keeps serving in that terminal. For the smallest native install, use only `requirements.txt` and omit `--track`. The initial refresh calls Open-Meteo for CAMS air-quality estimates and model-based weather, and SQLite stores the warehouse locally under `data/`. Find interactive API documentation at `/docs`.

Use a second PowerShell tab for additional commands from the same project folder.

| Task | Command after setting `$aqiPython` |
| --- | --- |
| Populate every city with enough history for training | `& $aqiPython -m aqi refresh --city all --days 90` |
| Train and record tomorrow's forecast for each city | `& $aqiPython -m aqi maintain --city all` |
| Refresh Bengaluru's most recent week | `& $aqiPython -m aqi refresh --days 7` |
| Install MLflow | `& $aqiPython -m pip install -r requirements-tracking.txt` |
| Train and register the winning model in MLflow | `& $aqiPython -m aqi maintain --track` |
| Force a fresh comparison and registration | `& $aqiPython -m aqi train --track` |
| Reproduce the report from included Bengaluru data | `& $aqiPython -m scripts.reproduce_study` |
| Export for Tableau | `& $aqiPython -m aqi export --city all --out tableau_exports` |
| Run tests | `& $aqiPython -m pip install -r requirements-dev.txt` followed by `& $aqiPython -m pytest -q` |

The default MLflow run and registry database is `data/mlflow.sqlite3`. Start the local UI with the command below and visit **http://127.0.0.1:5000**. The registry uses the name `aqi-<city>-<source>`. To use an existing tracking server, set `MLFLOW_TRACKING_URI` in `.env` before training.

```powershell
& .\.venv\Scripts\mlflow.exe ui --backend-store-uri sqlite:///data/mlflow.sqlite3 --host 127.0.0.1
```

### Offline demonstration

After dependency installation, run the synthetic ETL and all three candidates without Internet access. The same API and charts work offline. Typeface assets fall back to system fonts if blocked.

```powershell
& $aqiPython -m aqi demo --city all --days 63
& $aqiPython -m uvicorn aqi.api:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/?source=demo**. Synthetic rows, metrics, and predictions are labeled and stored under their own source key.

### Observed station data

Create an OpenAQ v3 API key, add it to `.env` as `OPENAQ_API_KEY`, then run the commands below. Begin with a small backfill to assess local coverage. Increase the number of days up to 92 or let the daily pipeline accumulate measurements. Public key registration is available from [OpenAQ Explorer](https://explore.openaq.org/).

```powershell
& $aqiPython -m aqi refresh --city Bengaluru --source openaq --days 14
& $aqiPython -m aqi maintain --city Bengaluru --source openaq
```

Select **OpenAQ stations** in the dashboard. The default searches within 20 km and processes up to three recently reporting stations. Training requires at least 55 usable target days for each city and source. A sparse period can still provide historical pollutant charts. Forecasts require yesterday's daily AQI. Weather may be available for days with incomplete pollutant data.

## Docker Desktop and PostgreSQL

Use Docker Desktop with Linux containers and its WSL 2 backend. Launch it before running Compose. The default services are PostgreSQL and FastAPI. The other services use profiles so they can run independently as needed.

```powershell
Copy-Item .env.example .env
docker compose up -d --build --wait postgres api
docker compose exec api python -m aqi refresh --days 90
docker compose exec api python -m aqi maintain
docker compose logs --tail 30 api
```

For a whole-city setup, append `--city all` to the refresh and maintain commands. For a demo add `docker compose exec api python -m aqi demo --days 63` and use the demo URL. Use `docker compose down` to stop containers while retaining stored data. The bootstrap SQL runs on an empty database volume, and the app also initializes missing tables at startup.

For a mixed setup, run PostgreSQL only with `docker compose up -d postgres`. Set `DATABASE_URL` in `.env` and use the native Python commands. Percent-encode special characters if you put a database password inside a URL. For containers, Compose passes credentials as individual variables.

### Airflow schedule

```powershell
docker compose --profile scheduler up -d --build airflow
docker compose logs airflow
docker compose exec airflow airflow dags trigger air_quality_daily
```

Airflow runs the latest seven days at **06:30 IST** each day. A first CAMS run backfills 90 days and a first OpenAQ run backfills 14. Edit `AQI_CITIES` in `.env` as a comma-separated list to change the scheduled cities. The worker uses PostgreSQL for the warehouse and a separate SQLite database for its Airflow metadata. When the scheduler runs, it can refresh, retrain when indicated, and log a forecast automatically. Open the Airflow UI at **http://127.0.0.1:8080**. Standalone mode prints local login details during startup.

### MLflow in Docker

Set `MLFLOW_DOCKER_URI=http://mlflow:5000` in `.env`. Set `AQI_TRACK=1` to enable tracking in scheduled runs and recreate the Airflow container if it was already running.

```powershell
docker compose --profile tracking up -d --build mlflow
docker compose --profile tracking run --rm trainer maintain --track
```

Open **http://127.0.0.1:5000** and locate the registered model. The serving model remains available from the warehouse while MLflow is stopped. If training starts before the tracking server answers, wait for startup and rerun the command. A scheduled job with `AQI_TRACK=1` and an empty `MLFLOW_DOCKER_URI` uses the scheduler's local MLflow SQLite store instead.

### Streamlit

```powershell
docker compose --profile visualization up -d --build streamlit
```

Open **http://127.0.0.1:8501**. For native Python, install `requirements-streamlit.txt`, start FastAPI, and run `& $aqiPython -m streamlit run streamlit_app.py`.

### Tableau

Use the dashboard CSV button to export one city, source, and date window, or use the CLI export for entire histories. With Docker, copy a generated export to Windows.

```powershell
docker compose exec api python -m aqi export --out /app/data/tableau
docker compose cp api:/app/data/tableau ./tableau_exports
```

Open a CSV in Tableau Public via **Text File**. Use `date` as a continuous date, filter `city` and `source`, and split worksheets into AQI trend, six pollutant trends, and weather scatterplots. Drop `aqi` on Rows and `date` on Columns for a line trend. Drop `temperature` on Columns and `aqi` on Rows and add `date` to Detail for a weather relationship view. Leave blank values as null. PostgreSQL users can instead connect Tableau Desktop to `analytics.daily_aqi` and expand the JSON using the [Tableau export query](sql/tableau.sql).

## Troubleshooting and resource use

- Port busy. Use `--port 8001` for native FastAPI and set `AQI_API_URL=http://127.0.0.1:8001` when launching Streamlit. Change the host side of a Compose port mapping for Docker conflicts.
- Data missing. Check `/api/pipeline`, pipeline console logs, the city/source selector, and the latest complete date. During upstream outages, the dashboard continues serving its last stored data.
- Sparse observations. Start with CAMS for faster setup, examine OpenAQ coverage, and backfill or accumulate more station data.
- Low memory. Run native SQLite, or bring up `postgres api` only. Start scheduler, Streamlit, and MLflow as needed. Models train one city and one candidate at a time using a single CPU thread. Linux installs the CPU-only XGBoost wheel.
- Build automation. GitHub Actions tests on Windows and Linux, tests PostgreSQL, checks the scheduler DAG in its image, and smoke-tests Compose. Version tags such as `v1.0.0` build and publish the API image to the repository's GHCR namespace.

## Project files

| Path | Content |
| --- | --- |
| `aqi/` | Provider integrations, AQI, warehouse, ML, operations, and API |
| `web/` | HTML, CSS, and JavaScript dashboard |
| `dags/` | Daily Airflow DAG |
| `sql/` | PostgreSQL DDL and Tableau query |
| `tests/` | AQI, ETL validation, source contracts, leakage, and integration checks |
| `docs/` | API reference, diagrams, academic report, and real-data run artifacts |
| `streamlit_app.py` | Secondary interactive dashboard |

