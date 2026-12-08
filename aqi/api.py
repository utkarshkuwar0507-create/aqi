import csv
import io
import logging
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import db, ml
from .__main__ import CSV_COLUMNS, csv_rows
from .config import CITIES, ROOT, SOURCES, today

City = Literal["Bengaluru", "Delhi", "Mumbai", "Hyderabad", "Chennai", "Kolkata"]
Source = Literal["cams", "openaq", "demo"]
Days = Annotated[int, Query(ge=1, le=730)]
WEB = ROOT / "web"


@asynccontextmanager
async def lifespan(_):
    db.init()
    yield


app = FastAPI(title="AirScope AQI", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.exception_handler(sa.exc.SQLAlchemyError)
async def database_error(request: Request, exc: sa.exc.SQLAlchemyError):
    logging.getLogger(__name__).error("Database request failed: %s (%s)", request.url.path,
                                      type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "Warehouse unavailable."})


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(WEB / "index.html")


@app.get("/study/{asset}", include_in_schema=False)
def study_asset(asset: Literal["bengaluru-cams.csv", "bengaluru-run.json", "REPORT.md"]):
    docs = ROOT / "docs"
    return FileResponse((docs if asset == "REPORT.md" else docs / "results") / asset)


@app.get("/api/cities")
def cities():
    return {"cities": list(CITIES), "sources": SOURCES, "local_date": str(today())}


@app.get("/api/latest")
def latest(city: City = "Bengaluru", source: Source = "cams"):
    row = next((r for r in reversed(db.series(city, source)) if r["aqi"] is not None), None)
    if not row:
        raise HTTPException(404, "No complete daily AQI. Ingest this city and source first.")
    return row


@app.get("/api/history")
def history(city: City = "Bengaluru", source: Source = "cams", days: Days = 30):
    return db.series(city, source, start=today() - timedelta(days=days), end=today() - timedelta(days=1))


@app.get("/api/weather")
def weather(city: City = "Bengaluru", source: Source = "cams"):
    row = next((r for r in reversed(db.series(city, source)) if r["weather"]), None)
    if not row:
        raise HTTPException(404, "No stored daily weather for this city and source.")
    return {"city": city, "date": row["date"], "updated_at": row["updated_at"],
            "values": row["weather"], "source": "Synthetic demonstration data" if source == "demo"
            else "Open-Meteo weather archive / forecast model"}


@app.get("/api/prediction")
def prediction(city: City = "Bengaluru", source: Source = "cams"):
    try:
        return ml.predict(city, source)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/models")
def model_performance(city: City = "Bengaluru", source: Source = "cams"):
    row = ml.model_row(city, source)
    if not row:
        raise HTTPException(404, "No model comparison yet. Train this city and source first.")
    return row.report


@app.get("/api/health")
def health():
    with db.engine.connect() as cx:
        cx.execute(sa.select(1))
    return {"status": "ok", "warehouse": db.engine.dialect.name}


@app.get("/api/pipeline")
def pipeline(city: City = "Bengaluru", source: Source = "cams"):
    with db.engine.connect() as cx:
        run = cx.execute(sa.select(db.runs).where(db.runs.c.city == city, db.runs.c.source == source)
                         .order_by(db.runs.c.started.desc()).limit(1)).mappings().first()
        mon = cx.execute(sa.select(db.monitoring).where(db.monitoring.c.city == city,
                         db.monitoring.c.source == source)
                         .order_by(db.monitoring.c.checked.desc()).limit(1)).mappings().first()
    if run:
        run = dict(run)
        report = dict(run["report"])
        for field in ("error", "weather_error"):
            if field in report:
                report[field] = "See pipeline logs for provider or processing details."
        run["report"] = report
    return {"latest_run": run, "monitoring": dict(mon) if mon else None}


@app.get("/api/export.csv", response_class=Response)
def export(city: City = "Bengaluru", source: Source = "cams", days: Days = 30):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    writer.writerows(csv_rows(history(city, source, days)))
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{city.lower()}-{source}-{days}d.csv"'})

