"""Reproduce the academic comparison from the included CAMS and weather data."""
import csv
import json
from pathlib import Path

from threadpoolctl import threadpool_limits

from aqi.config import POLLUTANTS, WEATHER
from aqi.ml import fit_models

SNAPSHOT = Path(__file__).resolve().parents[1] / "docs" / "results" / "bengaluru-cams.csv"


def values(row, columns):
    return {column: float(row[column]) for column in columns if row[column]}


def main():
    with SNAPSHOT.open(newline="", encoding="utf-8-sig") as stream:
        history = [
            {"date": row["date"], "aqi": int(row["aqi"]) if row["aqi"] else None,
             "pollutants": values(row, POLLUTANTS), "weather": values(row, WEATHER)}
            for row in csv.DictReader(stream) if row["source"] == "cams" and row["city"] == "Bengaluru"
        ]
    with threadpool_limits(limits=1):
        _, result, _ = fit_models(history, "Bengaluru", "cams")
    print(json.dumps({key: result[key] for key in ("city", "source", "winner", "splits", "scores")}, indent=2))


if __name__ == "__main__":
    main()

