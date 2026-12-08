# AirScope project report

## Abstract

AirScope automates pollution and weather ingestion, validates and standardizes hourly data, computes a multi-pollutant daily AQI, and compares three estimators for a tomorrow forecast. The web dashboard and Streamlit use one FastAPI service, and Tableau can read the same analytics through CSV or PostgreSQL. The pipeline can operate with SQLite for a laptop demonstration or PostgreSQL and Airflow for scheduled operation.

## 1. Reference repository review

The implementation was based on inspection of commit `ebab57437e1233dbe1fcf5d3e38d1d55121ef683` of Deepak Chouhan's reference repository. The review covered its Python ingestion and transformations, deployment manifests, dependencies, SQL definitions, DAGs, API, forecasting, and monitoring. [Reference source at the reviewed commit](https://github.com/DeepakChouhan18/air-quality-aqi-pipeline/tree/ebab57437e1233dbe1fcf5d3e38d1d55121ef683)

| Reference area | Findings from the source | AirScope implementation |
| --- | --- | --- |
| Ingestion | `openaq_api.py` discovers local stations and reads each latest payload. `backfill_history.py` brings in separate Open-Meteo time series for ML. `weather_api.py` requests recent hourly meteorology. | A single auditable ingestion command per city/source. OpenAQ pulls the historical hourly sensor endpoint and retains source coverage. Weather uses an archive/recent split. |
| Warehouse | `schemas.sql` creates four warehouse schemas and staging lineage/reject tables. `tables.sql` defines stations, air quality, and weather. `analytics.sql` defines daily AQI, station summaries, and pollutant summaries. `ml_schema.sql` adds features, predictions, and monitoring tables. | Same layered warehouse concept, with raw JSON, staged batches, a composite hourly key, daily analytics, serving model and immutable forecast records. SQLite maps the same tables to prefixed names. |
| AQI transformation | `create_analytics.py` averages PM2.5 by UTC date, interpolates an older PM2.5 table, and returns a decimal index. | 2024 thresholds, six possible pollutant indices, local-date buckets, concentration truncation, integer index, station maxima, and coverage metadata. |
| Scheduling | The reference has individual Airflow ETL tasks and a separate ML DAG with retraining branches. | A daily, sequential DAG runs a single task on laptops, reports failures by source and city, and calls the same refresh and maintenance code exposed by the CLI. |
| Forecasting | Reference code compares regression and classification models, uses row shifts for lag and next-row targets, and supports persistence baselines and MLflow promotion. | Regression only, with calendar reindexing, embargo, explicit availability cutoff, independent holdout, and automatic registry version creation when tracking is enabled. |
| Serving and deployment | The reference includes FastAPI inference, Streamlit, Tableau exports, Compose for PostgreSQL/MLflow/API/Streamlit, and distinct ETL and ML dependency lists. Its pinned stack includes Airflow 2.9.3, pandas 2.1.4, MLflow 2.13.2, XGBoost 2.0.3, and scikit-learn 1.4.2. | A read-only query API with HTML dashboard, on-demand CSV, optional Streamlit and MLflow profiles, and an Airflow image that isolates the application dependencies in their own virtual environment. |

## 2. Experiment objective and protocol

The target was the AirScope daily AQI for Bengaluru based on CAMS gridded estimates obtained from Open-Meteo. The source is a real atmospheric model product. Station measurements are a separate data source with a different spatial footprint.

The dataset covered **7 September–5 December 2026**. Ingestion accepted 15,120 hourly CAMS values (including provider AQI) and 8,640 hourly weather values. All 90 days produced daily AQI. After enforcing the lag-2 prerequisite, 88 target dates were usable. The chronological protocol used the oldest dates for training, a later validation block for model selection, and 16 holdout dates from **20 November–5 December 2026**. See the JSON record for exact block dates, counts, and registry ID.

## 3. Historical patterns

| Month in sample | Days | Mean AQI | Range |
| --- | ---: | ---: | ---: |
| September | 24 | 66.17 | 39–108 |
| October | 31 | 84.03 | 49–140 |
| November | 30 | 91.63 | 30–161 |
| December | 5 | 59.20 | 46–78 |

The highest daily AQI was 161 on 21 November, when ozone supplied the highest sub-index. Across the 90 days, 60 were Moderate, 19 Unhealthy for Sensitive Groups, 9 Good, and 2 Unhealthy. Daily AQI correlated with daily mean PM2.5 (Pearson r = 0.96), as expected for an index that often uses its PM2.5 component. Humidity (r = −0.65) and wind speed (r = −0.38) were negatively associated with AQI in this sample. These are descriptive associations across a short period, with unequal coverage in September and December.

## 4. Model results

| Estimator | Validation MAE | Test MAE | Test RMSE | Test R² |
| --- | ---: | ---: | ---: | ---: |
| Ridge Regression | 25.26 | 36.70 | 43.17 | −0.131 |
| Random Forest | 28.51 | 35.53 | 41.21 | −0.031 |
| XGBoost | 29.08 | 43.21 | 48.24 | −0.412 |
| Persistence (AQI two days earlier) | 23.73 | 33.06 | 43.55 | −0.151 |

Ridge had the lowest validation MAE among the three learned models and was registered as `aqi-bengaluru-cams` version 1. Persistence had the lowest MAE on both blocks. Every learned model had negative holdout R², so this experiment provides limited evidence for operational forecast skill. The documented model is appropriate for a demonstration of forecasting method, diagnostics, and lineage. The monitoring run had no newly matured forecasts when the snapshot was recorded.

On 5 December the latest computed daily AQI was **68 (Moderate)**, driven by PM2.5. The model issued **118** for 7 December when run on 6 December, with 5 December as its input cutoff. The run occurred before the forecast's verification date.

Run `python -m scripts.reproduce_study` to retrain and print metrics from the included CSV without live HTTP calls.

[Machine-readable run, metrics, attribution, and timestamps](results/bengaluru-run.json) · [Bengaluru daily analysis CSV for Tableau](results/bengaluru-cams.csv)

## 5. Verification

| Area | Verification |
| --- | --- |
| Native Windows | Python 3.12 and the pinned app, MLflow, and Streamlit dependencies installed in an isolated environment. |
| Real providers | Live CAMS and both Open-Meteo weather endpoints returned data for Bengaluru and Delhi. |
| PostgreSQL | PostgreSQL 16.15 applied the warehouse DDL. The actual Bengaluru data went through PostgreSQL, training, MLflow registration, and API prediction. All 16 integration and unit checks passed against PostgreSQL and SQLite. Tableau Custom SQL returned daily metrics from PostgreSQL. |
| MLflow | Local SQLite-based tracking registered the winning real-data model. Integration tests exercise the registry when the tracking requirements are installed. |
| Browser | Streamlit AppTest exercised the real FastAPI data, metrics, and city selection. Chrome exercised API rendering, usable pollutant/range controls, keyboard date exploration, theme persistence, CSV download, alternate city/error states, and 390 px mobile layout. |
| OpenAQ | Request and hourly response parsing were tested against the documented shape. A live OpenAQ run requires an API key. |
| Airflow, Docker Desktop, and Tableau | All Compose profiles passed configuration validation. Linux dependencies resolved successfully. Deployment and Tableau connection paths are supplied. Docker Desktop and Tableau were unavailable on the verification host. The workflow includes a Linux image build, Airflow DAG import, and Compose smoke check. |

## 6. Viva discussion

- **Why select on validation MAE?** To choose among the candidate models before looking at the final period. The baseline measures whether the intervention provides value.
- **Why is the first lag two calendar days?** The forecast is issued today for tomorrow and can safely use yesterday's completed local day. Day-aligned indexing preserves this relationship when upstream data are missing.
- **Why keep the sources separate?** An individual surface sensor and a CAMS model cell represent different spatial scales and have different error characteristics. Silently blending them would change the target.
- **Why track completeness and dominant pollutants?** An AQI computed from one pollutant may miss an episode driven by a different pollutant. Coverage exposes the evidence behind the headline number.
- **What would strengthen the study?** Extend the historical sample across seasons, evaluate rolling forecast origins, keep an archived issuance-time weather and air-quality feed, and measure performance separately on station-derived targets.

[Data flow and methodology](ARCHITECTURE.md) · [API contract](API.md) · [Installation and commands](../README.md)

