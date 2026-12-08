"""Deterministic synthetic hourly inputs for offline demonstrations."""
from datetime import datetime, time, timedelta
from math import cos, sin
from random import Random

from .config import CITIES, today

BASE = {"pm25": (34, "ug/m3"), "pm10": (65, "ug/m3"), "co": (410, "ug/m3"),
        "no2": (39, "ug/m3"), "so2": (11, "ug/m3"), "o3": (51, "ug/m3"),
        "temperature": (25, "°C"), "humidity": (68, "%"), "wind": (9, "km/h"),
        "precipitation": (0.1, "mm")}


def rows(city, days):
    rng = Random(4000 + list(CITIES).index(city))
    end = today()
    for d in range(days, 0, -1):
        day = end - timedelta(days=d)
        signal = .7 + .35 * sin(day.toordinal() / 6) + .25 * cos(day.toordinal() / 15)
        for h in range(24):
            stamp = datetime.combine(day, time(h)).isoformat()
            for variable, (base, unit) in BASE.items():
                value = base * max(.05, 1 + (.4 if variable == "temperature" else 1) * (
                    signal - .65 + .18 * sin(h / 3) + rng.uniform(-.15, .15)))
                if variable == "humidity":
                    value = min(100, value)
                yield "demo-grid", variable, stamp, value, unit, False

