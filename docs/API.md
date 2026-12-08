# API reference

FastAPI serves the application at `http://127.0.0.1:8000`. Interactive OpenAPI documentation is at `/docs`. The machine-readable contract is at `/openapi.json`. All endpoints are read-only HTTP GETs.

| Route | Query | Response |
| --- | --- | --- |
| `/api/cities` | — | Cities, source labels, and the current local date in IST |
| `/api/latest` | city, source | Latest non-null daily AQI plus severity, coverage, concentrations and timestamps |
| `/api/history` | city, source, days | Daily rows in ascending date order, including any incomplete row with null AQI |
| `/api/weather` | city, source | Latest date containing daily weather, provider, units described below |
| `/api/prediction` | city, source | Tomorrow's AQI, target date, input cutoff date, selected model/version, category, and stored issue time when published |
| `/api/models` | city, source | Comparison metrics and chronological windows, validation winner, model ID, and optional registry version |
| `/api/health` | — | Warehouse reachability and engine type |
| `/api/pipeline` | city, source | Latest ingestion run, data quality counts, and latest monitoring result |
| `/api/export.csv` | city, source, days | Downloadable history of the selected window, including blanks for unavailable values |

`city` defaults to `Bengaluru`. Use the exact city labels supplied by `/api/cities`. `source` is `cams` (default), `openaq`, or `demo`. `days` defaults to 30 and accepts integers 1 through 730. Daily dates are local calendar dates in Asia/Kolkata. Warehouse timestamps are ISO 8601 UTC. Pollutant values are µg/m³, weather values are °C, %, km/h, and mm. A coverage entry gives the number of station/pollutant series meeting the hour requirement.

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/health"
Invoke-RestMethod "http://127.0.0.1:8000/api/latest?city=Bengaluru&source=cams"
Invoke-RestMethod "http://127.0.0.1:8000/api/prediction?city=Bengaluru&source=cams"
Invoke-RestMethod "http://127.0.0.1:8000/api/pipeline?city=Bengaluru&source=cams"
curl.exe -fS "http://127.0.0.1:8000/api/export.csv?city=Bengaluru&source=cams&days=30" -o bengaluru.csv
```

- `404` means the requested source has no suitable data or model. History returns an empty array if the selected period has no rows.
- `409` means prediction prerequisites are missing. The error message explains which input or model is required.
- `422` identifies invalid city, source, or date-window values.
- `503` indicates an unavailable warehouse. Provider failures appear as pipeline status and sanitized error messages.

