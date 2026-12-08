# Architecture and data flow

```mermaid
flowchart LR
    A[OpenAQ hourly station data] --> E[Python ETL]
    B[Open-Meteo CAMS hourly estimates] --> E
    C[Open-Meteo archive and recent weather] --> E
    S[Airflow 06:30 IST or Python CLI] --> E
    E --> R[Raw provider responses]
    R --> V[Staging validation and audit]
    V --> H[Core hourly warehouse]
    H --> D[Analytics daily AQI]
    D --> M[Calendar-aligned features]
    M --> T[Ridge, Random Forest, XGBoost]
    T --> K[Warehouse champion]
    T --> L[MLflow metrics and registry]
    K --> F[Tomorrow forecast]
    D --> O[Drift and realized MAE]
    F --> O
    O --> T
    F --> P[FastAPI]
    D --> P
    P --> U[HTML dashboard and Streamlit]
    D --> Q[CSV and Tableau]
```

```mermaid
sequenceDiagram
    participant A as Airflow or CLI
    participant P as Providers
    participant D as Warehouse
    participant M as ML pipeline
    participant W as Dashboard
    A->>D: Record run start
    A->>P: Request hourly air and weather
    P-->>A: Return source payloads
    A->>D: Save raw payloads and validated batches
    A->>D: Upsert hourly rows and rebuild daily summaries
    A->>M: Monitor, train as needed, issue tomorrow forecast
    M->>D: Save model, monitoring, and forecast events
    W->>D: Read via FastAPI with selected city and source
```

## Warehouse

| Layer / table | Grain and fields |
| --- | --- |
| `raw.responses` | One successful provider response per request and run. JSON retains request URL and original response. API keys travel in headers and are excluded. |
| `staging.pipeline_runs` | Run ID, city, source, start and end UTC timestamps, outcome, source counts, missing/invalid/duplicate reasons, and coverage. |
| `staging.validated` | Validated rows in batches of 1,000, with the run ID. |
| `core.hourly` | One number per city, source, station, variable, and local hour. Includes source-run provenance. |
| `analytics.daily_aqi` | One city/source/day with nullable composite AQI, sub-indices, pollutant means, weather, dominant pollutant, counts of qualifying stations, and warehouse write timestamp. |
| `analytics.models` | Serving champion per city/source. Serialized estimator and reference feature window plus human-readable report. The trusted local warehouse is the artifact source for prediction. |
| `analytics.forecasts` | First forecast per city/source/target date/model version, with issue timestamp. |
| `analytics.monitoring` | Timestamped drift and residual checks and maintenance outcomes per city/source. |

Source keys are `openaq`, `cams`, and `demo`. Real meteorology is stored under `weather` in the core layer. The daily CAMS and OpenAQ histories remain separate even when their weather overlaps. Source-tagged upserts make retrying a date window idempotent at the hourly and daily record level. Each ingestion attempt retains its own audit history. Staging/core/analytics writes are committed together with the run outcome. An interrupted process can leave a `running` audit event until another run supersedes it. SQLite uses local lock files and PostgreSQL uses advisory locks for concurrent jobs targeting the same city and source.

## AQI methodology

US EPA Appendix G Table 2 defines the concentration bands and linear interpolation. AirScope truncates the concentration to the pollutant's required precision, finds its breakpoint pair, interpolates, and rounds half up. The composite is the maximum available sub-index across pollutants and selected stations. Values beyond 500 extrapolate along the last hazardous segment where defined. Sources and health labels follow the EPA scale used in this project. [40 CFR Part 58 Appendix G](https://www.govinfo.gov/content/pkg/CFR-2024-title40-vol6/xhtml/CFR-2024-title40-vol6-part58.html) · [AirNow technical assistance](https://www.airnow.gov/publications/air-quality-index/technical-assistance-document-for-reporting-the-daily-aqi/)

| Pollutant | Input for sub-index | Truncation |
| --- | --- | --- |
| PM2.5 | Daily mean | 0.1 µg/m³ |
| PM10 | Daily mean | 1 µg/m³ |
| CO | Highest trailing 8-hour mean assigned to the hour it ends | 0.1 ppm |
| NO₂ | Daily maximum hourly average | 1 ppb |
| SO₂ | Maximum hourly average through AQI 200. At high concentrations use the daily mean or the EPA AQI 200 rule. | 1 ppb |
| O₃ | Higher eligible value from maximum trailing 8-hour mean and peak 1-hour reading. The extreme 8-hour band contributes up to the 301 endpoint. | 0.001 ppm |

The dashboard shows a **daily academic estimate** for completed Asia/Kolkata days. It uses the EPA breakpoint method and trailing 8-hour windows throughout the local day. The project uses its own coverage rule of at least 18 valid hourly records per station/pollutant and six readings per 8-hour window. It bins OpenAQ interval starts to the local hour, approximating the local clock-hour alignment for UTC observations, and uses a fixed 24.45 L/mol conversion for gases at 25 °C and 1 atm. Monitor siting, regulatory completeness, and the EPA's 17 ozone windows anchored to 07:00 require a regulatory-grade implementation. Compare CAMS estimates and OpenAQ observations with their source and monitor coverage in mind. Open-Meteo's own hourly AQI is retained as `provider_aqi_max` for context. Its aggregation may differ from this project's daily index. [Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api) · [OpenAQ measurements](https://docs.openaq.org/resources/measurements)

## Time and validation

Hourly pollutant masses in the core layer are µg/m³. Daily chart values are descriptive means across available hourly station records. Weather is mean °C, mean relative humidity (%), mean wind speed (km/h), and total precipitation (mm). The rainfall total requires all 24 hours. November/December and other provider window transitions are handled by using the archive up to seven days ago and recent weather from the Forecast API. Blank and invalid measurements are excluded, with no substitute entered into the warehouse. Raw acquisition and staging counts preserve traceability. Partial coverage can yield a daily index based on fewer than six sub-indices. [Open-Meteo historical weather](https://open-meteo.com/en/docs/historical-weather-api)

## ML and monitoring

Target date `D` is tomorrow relative to the issue date. The newest complete observation used is `D−2`, which is yesterday relative to issuance. Features include AQI lags 2/3/7, rolling 3/7/14-day means through `D−2`, lagged pollutant and weather values, and annual sine/cosine terms. A calendar-day index prevents gaps from shifting labels. Day `D` supplies the label, never a feature. Imputers and the Ridge scaler fit within each training window.

The oldest ~65% trains candidates, the next ~17% selects by MAE, and the newest ~18% evaluates the winner, other candidates, and a persistence baseline. There is a calendar-day embargo between fit and evaluation blocks. Candidates are refit through the embargo before evaluation. Model selection never reads the holdout metrics. The fitted models remain fixed during the holdout, while forecast features roll forward as previous observations become available.

The monitor compares the training reference with up to 30 later usable rows via the two-sample KS test, flags KS ≥ 0.30 and p < 0.01, and matches logged forecasts to later daily actuals. With at least seven matched forecasts, it flags a live MAE higher than both 10 and 1.5× the model's holdout MAE. At least seven new targets and seven days since training are required for drift-triggered or error-triggered retraining, with a 30-day age trigger as well. On first use, maintenance trains when coverage supports it. The monitor runs sequentially per source. Early deployments often have zero matched forecasts.

