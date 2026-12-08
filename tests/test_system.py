import csv
import importlib.util
import io
import subprocess
import sys
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from aqi import db, ml
from aqi.api import app
from aqi.config import today
from aqi.demo import rows
from aqi.etl import openaq, refresh, validate
from aqi.index import severity, subindex


@pytest.mark.parametrize(("name", "concentration", "expected"), [
    ("pm25", 9.09, 50), ("pm25", 9.10, 51), ("pm25", 325.4, 500),
    ("pm25", 350, 549), ("pm10", 154.99, 100), ("co", 12.49, 150),
    ("o3", .07853333, 126), ("o3_1h", .104, None),
    ("so2", 305, 200), ("so2_24h", 305, 201), ("no2", 100, 100),
])
def test_epa_breakpoints(name, concentration, expected):
    assert subindex(name, concentration) == expected
    assert severity(600)["category"] == "Hazardous"


def test_validation():
    day = today() - timedelta(days=1)
    stamp = str(day) + "T00:00"
    report = {"received": 0}
    good = ("7", "co", stamp, 1, "mg/m³", False)
    samples = [good, good, ("7", "co", stamp, None, "ppm", False),
               ("7", "pm25", stamp, -1, "µg/m³", False),
               ("7", "no2", stamp, 10, "ppb", True)]
    out = validate(samples, "Delhi", "openaq", "test", day, day, report)
    assert out[0]["value"] == 1000
    assert report["exclusions"] == {"duplicate_hour": 1, "missing_value": 1,
                                    "out_of_range": 1, "source_flag": 1}


def test_openaq_contract(monkeypatch):
    monkeypatch.setenv("OPENAQ_API_KEY", "test-only")
    day = today() - timedelta(days=1)
    calls = []

    def get(url, query, headers):
        assert headers == {"X-API-Key": "test-only"}
        calls.append(url)
        if url.endswith("/locations"):
            assert query["radius"] == 20000
            return {"results": [{"id": 7, "name": "Test station", "sensors": [
                {"id": 33, "parameter": {"name": "pm25", "units": "µg/m³"}}
            ]}]}
        assert url.endswith("/sensors/33/hours")
        assert "datetime_from" in query and "datetime_to" in query
        return {"results": [{"value": 31, "period": {"datetimeFrom": {"utc": str(day) + "T10:30:00Z"}},
                             "flagInfo": {"hasFlags": False}}]}

    report = {}
    records = list(openaq(get, "Bengaluru", day, day, report))
    assert records == [("7", "pm25", str(day) + "T10:30:00Z", 31, "µg/m³", False)]
    assert report["locations_found"] == 1 and len(calls) == 2


def test_lags_use_calendar_and_ignore_recent_or_future_values():
    history = [
        {"date": f"2026-01-{day:02}", "aqi": day, "pollutants": {}, "weather": {}}
        for day in (1, 2, 4, 5, 6, 7)
    ]
    x, _ = ml.features(history)
    assert np.isnan(x.loc["2026-01-05","aqi_lag2"])
    assert x.loc["2026-01-06","aqi_lag2"] == 4
    history[-1]["aqi"] = 900
    altered, _ = ml.features(history)
    pd.testing.assert_frame_equal(altered, x)


def test_pipeline_api_ml_and_idempotence(state_dir):
    city = "Hyderabad"
    db.init()
    result = refresh(city, "demo", 63, supplied=rows(city, 63))
    assert result["status"] == "success" and result["report"]["aqi_days"] == 63
    refreshed = refresh(city, "demo", 2, supplied=rows(city, 2))
    assert refreshed["report"]["aqi_days"] == 2
    assert len(db.series(city, "demo")) == 63
    tracking = bool(importlib.util.find_spec("mlflow.sklearn")) if importlib.util.find_spec("mlflow") else False
    if tracking:
        subprocess.run([sys.executable, "-m", "aqi", "maintain", "--city", city,
                        "--source", "demo", "--track"], check=True)
    else:
        assert ml.maintain(city, "demo")["action"] == "trained"
    with TestClient(app) as http:
        query = {"city": city, "source": "demo"}
        assert http.get("/").status_code == 200
        assert http.get("/static/dashboard.js").status_code == 200
        assert http.get("/api/health").json()["status"] == "ok"
        assert len(http.get("/api/history", params={**query, "days": 7}).json()) == 7
        row = http.get("/api/latest", params=query).json()
        assert row["source"] == "demo" and len(row["subindices"]) == 6
        assert http.get("/api/weather", params=query).json()["values"]["humidity"] > 0
        forecast = http.get("/api/prediction", params=query).json()
        assert forecast["date"] == str(today() + timedelta(days=1))
        assert forecast["input_through"] == str(today() - timedelta(days=1))
        model = http.get("/api/models", params=query).json()
        assert set(model["scores"]) == {"Ridge Regression", "Random Forest", "XGBoost", "Persistence"}
        assert model["splits"]["validation"]["start"] > model["splits"]["train"]["end"]
        assert model["splits"]["test"]["start"] > model["splits"]["refit"]["end"]
        if tracking:
            assert model["registry"]["version"]
        assert http.get("/api/pipeline", params=query).json()["latest_run"]["status"] == "success"
        csv_response = http.get("/api/export.csv", params={**query, "days": 7})
        assert "attachment" in csv_response.headers["content-disposition"]
        assert len(list(csv.DictReader(io.StringIO(csv_response.text)))) == 7
        assert http.get("/api/history", params={"city": "wrong"}).status_code == 422
        assert http.get("/api/history", params={"days": "731"}).status_code == 422
        assert http.get("/api/latest", params={"city": city, "source": "cams"}).status_code == 404
        assert http.get("/api/prediction", params={"city": city, "source": "cams"}).status_code == 409
    ml.maintain(city, "demo")
    with db.engine.connect() as cx:
        count = cx.scalar(sa.select(sa.func.count()).select_from(db.forecasts)
                          .where(db.forecasts.c.city == city, db.forecasts.c.source == "demo"))
    assert count == 1



def test_monitoring_retrains_on_realized_error_and_drift(state_dir, monkeypatch):
    from aqi import demo, etl

    city, source = "Kolkata", "demo"
    current = today()
    past = current - timedelta(days=30)
    db.init()
    with monkeypatch.context() as shifted:
        for module in (demo, etl, ml):
            shifted.setattr(module, "today", lambda: past)
        shifted.setattr(db, "now", lambda: f"{past.isoformat()}T08:00:00+00:00")
        refresh(city, source, 63, supplied=rows(city, 63))
        old = ml.train(city, source)

    # Simulate new labeled days coming in after the earlier, frozen model.
    refresh(city, source, 30, supplied=rows(city, 30))
    with db.engine.begin() as cx:
        cx.execute(sa.update(db.daily).where(
            db.daily.c.city == city, db.daily.c.source == source, db.daily.c.day >= past
        ).values(aqi=db.daily.c.aqi + 200))
        db.upsert(cx, db.forecasts, [
            dict(city=city, source=source, day=current - timedelta(days=offset),
                 value=0, model_id=old["id"], issued=db.now())
            for offset in range(2, 9)
        ])
    check = ml.maintain(city, source)
    assert check["drift_detected"] and check["degraded"]
    assert check["matched_forecasts"] == 7 and check["live_mae"] > 200
    assert check["action"] == "retrained" and check["model_id"] != old["id"]
    assert ml.predict(city, source)["issued_at"] is not None
