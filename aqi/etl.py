import logging
import math
import time as timing
import os
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from uuid import uuid4

import httpx
import pandas as pd
import sqlalchemy as sa

from . import db
from .config import CITIES, IST, POLLUTANTS, WEATHER, today
from .index import MOLECULAR_WEIGHT, gas_index_units, severity, subindex

LOG = logging.getLogger(__name__)
AIR_FIELDS = dict(zip((*POLLUTANTS, "provider_aqi"),
                      ("pm2_5", "pm10", "carbon_monoxide", "nitrogen_dioxide",
                       "sulphur_dioxide", "ozone", "us_aqi")))
WEATHER_FIELDS = dict(zip(WEATHER, ("temperature_2m", "relative_humidity_2m",
                                    "wind_speed_10m", "precipitation")))
LIMITS = {"temperature": (-80, 65), "humidity": (0, 100), "wind": (0, 350),
          "precipitation": (0, 500), "provider_aqi": (0, 10000),
          **dict.fromkeys(POLLUTANTS, (0, 50000))}
DAY = timedelta(days=1)


def meteo(get, city, start, end, source):
    lat, lon = CITIES[city]
    location = {"latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata"}
    if source == "cams":
        payload = get("https://air-quality-api.open-meteo.com/v1/air-quality", {
            **location, "hourly": ",".join(AIR_FIELDS.values()), "forecast_days": 1,
            "past_days": max(1, (today() - start).days), "domains": "cams_global"})
        yield from meteo_records(payload, AIR_FIELDS, "grid", start, end)
        return
    split = today() - timedelta(days=6)
    for host, endpoint, a, b in (
        ("archive-api", "archive", start, min(end, split - DAY)),
        ("api", "forecast", max(start, split), end),
    ):
        if a <= b:
            payload = get(f"https://{host}.open-meteo.com/v1/{endpoint}", {
                **location, "hourly": ",".join(WEATHER_FIELDS.values()),
                "start_date": a.isoformat(), "end_date": b.isoformat()})
            yield from meteo_records(payload, WEATHER_FIELDS, "weather-grid", a, b)


def meteo_records(payload, fields, station, start, end):
    hourly = payload["hourly"]
    units = payload["hourly_units"]
    for i, stamp in enumerate(hourly["time"]):
        if start.isoformat() <= stamp[:10] <= end.isoformat():
            for variable, field in fields.items():
                yield station, variable, stamp, hourly[field][i], units[field], False


def openaq(get, city, start, end, report):
    key = os.getenv("OPENAQ_API_KEY")
    if not key:
        raise ValueError("Set OPENAQ_API_KEY to ingest OpenAQ station data.")
    lat, lon = CITIES[city]
    host = "https://api.openaq.org/v3"
    headers = {"X-API-Key": key}

    def pages(path, query, limit=500):
        for page in range(1, 21):
            payload = get(host + path, {**query, "limit": limit, "page": page}, headers)
            items = payload["results"]
            yield from items
            if len(items) < limit or str(payload.get("meta", {}).get("found", "")).isdigit() and page * limit >= int(payload["meta"]["found"]):
                return
        raise ValueError(f"OpenAQ pagination limit reached for {path}; narrow the date range.")

    stations = list(pages("/locations", {"coordinates": f"{lat},{lon}", "radius": 20000}, 100))
    if not stations:
        raise ValueError("No OpenAQ locations in the configured 20 km radius.")
    report["locations_found"] = len(stations)
    station_limit = max(1, min(int(os.getenv("OPENAQ_MAX_STATIONS", "3")), 10))

    def priority(station):
        timestamp = station.get("datetimeLast") or {}
        return timestamp.get("utc", "")

    stations = sorted(stations, key=priority, reverse=True)[:station_limit]
    report["stations_selected"] = {str(station["id"]): station["name"] for station in stations}
    date_query = {
        "datetime_from": datetime.combine(start - DAY, time.min, IST).astimezone(timezone.utc).isoformat(),
        "datetime_to": datetime.combine(end + DAY, time.min, IST).astimezone(timezone.utc).isoformat(),
    }
    for station in stations:
        for sensor in station["sensors"]:
            parameter = sensor["parameter"]
            name = parameter["name"].lower()
            if name not in POLLUTANTS:
                continue
            for row in pages(f"/sensors/{sensor['id']}/hours", date_query):
                stamp = (((row.get("period") or {}).get("datetimeFrom") or {}).get("utc"))
                yield str(station["id"]), name, stamp, row.get("value"), parameter["units"], (
                    (row.get("flagInfo") or {}).get("hasFlags", False))


def normalize(variable, value, unit):
    if value is None:
        raise ValueError("missing_value")
    if isinstance(value, bool):
        raise ValueError("invalid_value")
    value = float(value)
    unit = unit.lower().replace("µ", "u").replace("μ", "u").replace("³", "3").replace(" ", "")
    if variable in POLLUTANTS:
        if unit == "mg/m3":
            value *= 1000
        elif unit in ("ppm", "ppb") and variable in MOLECULAR_WEIGHT:
            value *= MOLECULAR_WEIGHT[variable] / 24.45 * (1000 if unit == "ppm" else 1)
        elif unit != "ug/m3":
            raise ValueError("unsupported_unit")
    else:
        allowed = {"temperature": {"°c", "c"}, "humidity": {"%"}, "wind": {"km/h"},
                   "precipitation": {"mm"}, "provider_aqi": {"usaqi", "aqi"}}
        if unit not in allowed[variable]:
            raise ValueError("unsupported_unit")
    low, high = LIMITS[variable]
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError("out_of_range")
    return value


def validate(records, city, source, run_id, start, end, report):
    reasons = Counter()
    unique = {}
    for station, variable, stamp, value, unit, flagged in records:
        report["received"] += 1
        try:
            if flagged:
                raise ValueError("source_flag")
            if not stamp:
                raise ValueError("missing_timestamp")
            try:
                dt = datetime.fromisoformat(stamp)
            except ValueError as exc:
                raise ValueError("invalid_timestamp") from exc
            dt = dt.astimezone(IST) if dt.tzinfo else dt.replace(tzinfo=IST)
            if not start <= dt.date() <= end:
                reasons["outside_window"] += 1
                continue
            stamp = dt.replace(tzinfo=None, minute=0, second=0, microsecond=0).isoformat(timespec="minutes")
            value = normalize(variable, value, unit)
            key = (station, variable, stamp)
            if key in unique:
                reasons["duplicate_hour"] += 1
                continue
            unique[key] = dict(city=city, source=source, station=station, variable=variable,
                               stamp=stamp, value=value, run_id=run_id)
        except (ValueError, TypeError, AttributeError) as exc:
            reason = str(exc)
            reasons[reason if reason in {"missing_value", "source_flag", "missing_timestamp",
                                        "invalid_timestamp", "out_of_range", "unsupported_unit",
                                        "invalid_value"} else "invalid_value"] += 1
    report.update(valid=len(unique), exclusions=dict(reasons))
    return list(unique.values())


def aggregate(cx, city, source, start, end, updated):
    q = sa.select(db.hourly).where(db.hourly.c.city == city,
                                  db.hourly.c.source.in_((source,) if source == "demo" else (source, "weather")),
                                  db.hourly.c.stamp >= (start - DAY).isoformat(),
                                  db.hourly.c.stamp < (end + DAY).isoformat())
    rows = cx.execute(q).mappings().all()
    if not rows:
        return []
    frame = pd.DataFrame(rows)
    frame["stamp"] = pd.to_datetime(frame["stamp"])
    frame["day"] = frame.stamp.dt.date
    inside = frame[frame.day.between(start, end)]
    output = {}

    def item(day):
        return output.setdefault(day, {"city": city, "source": source, "pollutants": {},
                                       "weather": {}, "subindices": {}, "coverage": {}})

    for (station, variable), data in frame.groupby(["station", "variable"]):
        if variable not in POLLUTANTS:
            continue
        s = data.set_index("stamp").value.sort_index().resample("h").asfreq()
        prior8 = s.rolling(8, min_periods=6).mean()
        days = pd.Series(s.index.date, index=s.index)
        for day, group in s.groupby(days):
            if not start <= day <= end or group.count() < 18:
                continue
            result = item(day)
            result["coverage"][variable] = result["coverage"].get(variable, 0) + 1
            peak = group.max()
            average = group.mean()
            eight_hour = prior8.reindex(group.index).max()
            reference = (eight_hour if variable in ("co", "o3") else peak
                         if variable in ("no2", "so2") else average)
            index = subindex(variable, gas_index_units(variable, reference))
            if variable == "o3":
                extra = subindex("o3_1h", gas_index_units("o3", peak))
                index = max((v for v in (index, extra) if v is not None), default=None)
            if variable == "so2" and index is not None and index >= 200:
                index = subindex("so2_24h", gas_index_units("so2", average)) or 200
            if index is not None:
                result["subindices"][variable] = max(index, result["subindices"].get(variable, 0))

    for (day, variable), data in inside.groupby(["day", "variable"]):
        if variable in POLLUTANTS:
            item(day)["pollutants"][variable] = round(float(data.value.mean()), 2)
        elif variable in WEATHER and data.stamp.nunique() >= 18:
            if variable != "precipitation" or data.stamp.nunique() == 24:
                value = data.value.sum() if variable == "precipitation" else data.value.mean()
                item(day)["weather"][variable] = round(float(value), 2)
        elif variable == "provider_aqi":
            item(day)["provider_aqi_max"] = round(float(data.value.max()), 1)
    result = []
    for day, payload in output.items():
        main = max(payload["subindices"], key=payload["subindices"].get, default=None)
        index = payload["subindices"].get(main)
        payload["dominant_pollutant"] = main
        if index is not None:
            payload.update(severity(index))
        result.append(dict(city=city, source=source, day=day, aqi=index, updated=updated, payload=payload))
    return result


def refresh(city, source, days, supplied=None):
    end = today() - DAY
    start = end - timedelta(days=days - 1)
    report = {"start": str(start), "end": str(end), "received": 0, "requests": 0}
    run = dict(id=uuid4().hex, city=city, source=source, started=db.now(), ended=None,
               status="running", report=report)
    raw_responses = []

    def finish(status, cx):
        run.update(status=status, ended=db.now())
        db.upsert(cx, db.runs, [run])
        db.upsert(cx, db.raw, [dict(run_id=run["id"], request_no=i, source=entry["source"],
                                    payload=entry) for i, entry in enumerate(raw_responses)])
    with db.writer(city, source):
        with db.engine.begin() as cx:
            db.upsert(cx, db.runs, [run])
        try:
            with httpx.Client(timeout=httpx.Timeout(45, connect=15), transport=httpx.HTTPTransport(retries=2)) as client:
                def get(url, params, headers=None):
                    for attempt in range(3):
                        response = client.get(url, params=params, headers=headers)
                        if response.status_code not in (429, 500, 502, 503, 504) or attempt == 2:
                            break
                        delay = response.headers.get("Retry-After", "")
                        timing.sleep(min(30, int(delay)) if delay.isdigit() else 2 ** attempt)
                    response.raise_for_status()
                    payload = response.json()
                    raw_responses.append({"source": url.split("/")[2], "url": str(response.url),
                                          "data": payload})
                    report["requests"] += 1
                    return payload

                records = (supplied if supplied is not None else
                           openaq(get, city, start, end, report) if source == "openaq" else
                           meteo(get, city, start, end, source))
                air = validate(records, city, source, run["id"], start, end, report)
                if not air:
                    raise ValueError("No valid air-quality records in the requested window.")
                if supplied is None:
                    try:
                        report["weather"] = {"received": 0}
                        weather = validate(meteo(get, city, start, end, "weather"), city,
                                           "weather", run["id"], start, end, report["weather"])
                        if not weather:
                            report["weather_error"] = "No valid weather records in the requested window."
                    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
                        report["weather_error"] = str(exc)
                        weather = []
                else:
                    weather = [dict(row, source="weather") for row in air if row["variable"] in WEATHER] if source != "demo" else []
            with db.engine.begin() as cx:
                records = air + weather
                db.upsert(cx, db.validated, [dict(run_id=run["id"], batch=i // 1000,
                                                  payload=records[i:i + 1000])
                                            for i in range(0, len(records), 1000)])
                db.upsert(cx, db.hourly, records)
                computed = aggregate(cx, city, source, start, end, db.now())
                db.upsert(cx, db.daily, computed)
                report["aqi_days"] = sum(row["aqi"] is not None for row in computed)
                report["daily_rows"] = len(computed)
                finish("partial" if report.get("weather_error") or not report["aqi_days"] else "success", cx)
        except Exception as exc:
            report["error"] = f"{type(exc).__name__}: {exc}"
            with db.engine.begin() as cx:
                finish("failed", cx)
            raise
    LOG.info("%s %s %s %s", run["id"], city, source, report)
    return run

