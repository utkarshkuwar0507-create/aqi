"""Run the daily update once per enabled source for each configured city."""
import logging
import os

from . import db
from .config import CITIES
from .etl import refresh
from .ml import maintain


def main():
    logging.basicConfig(level=logging.INFO)
    db.init()
    cities = dict.fromkeys(city.strip() for city in os.getenv("AQI_CITIES", "Bengaluru").split(","))
    if not cities.keys() <= CITIES.keys():
        raise ValueError(f"AQI_CITIES must contain names from {', '.join(CITIES)}.")
    sources = ["cams", "openaq"] if os.getenv("OPENAQ_API_KEY") else ["cams"]
    errors = []
    for city in cities:
        for source in sources:
            try:
                existing = any(row["aqi"] is not None for row in db.series(city, source))
                days = 7 if existing else (90 if source == "cams" else 14)
                refresh(city, source, days)
                maintain(city, source, os.getenv("AQI_TRACK") == "1")
            except Exception:
                logging.exception("Scheduled processing failed for %s/%s", city, source)
                errors.append(f"{city}/{source}")
    if errors:
        raise RuntimeError("Scheduled processing failed for " + ", ".join(errors))


if __name__ == "__main__":
    main()

