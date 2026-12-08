"""Pipeline, training, monitoring, and exports. Run python -m aqi --help."""
import argparse
import csv
import json
import logging
import os
from pathlib import Path

from . import db
from .config import CITIES, POLLUTANTS, SOURCES, WEATHER


def csv_rows(history):
    for row in history:
        yield {**{key: row.get(key) for key in ("city", "source", "date", "aqi", "category",
                                               "dominant_pollutant", "provider_aqi_max", "updated_at")},
               **{p: row["pollutants"].get(p) for p in POLLUTANTS},
               **{w: row["weather"].get(w) for w in WEATHER}}


CSV_COLUMNS = ("city", "source", "date", "aqi", "category", "dominant_pollutant",
               "provider_aqi_max", "updated_at", *POLLUTANTS, *WEATHER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "refresh", "train", "maintain", "demo", "export"))
    parser.add_argument("--city", choices=[*CITIES, "all"], default="Bengaluru")
    parser.add_argument("--source", choices=SOURCES, default="cams")
    parser.add_argument("--days", type=int, choices=range(1, 93), metavar="1..92", default=90)
    parser.add_argument("--track", action="store_true", help="Log to MLflow and register the winning model.")
    parser.add_argument("--out", type=Path, default=Path("tableau_exports"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db.init()
    if args.action == "init":
        return 0
    cities = list(CITIES) if args.city == "all" else [args.city]
    track = args.track or os.getenv("AQI_TRACK") == "1"
    failed = False
    for city in cities:
        try:
            result = run(args, city, track)
            print(json.dumps(result, ensure_ascii=True, default=str))
        except Exception:
            logging.exception("%s failed for %s", args.action, city)
            failed = True
    return int(failed)


def run(args, city, track):
    if args.action == "export":
        args.out.mkdir(parents=True, exist_ok=True)
        path = args.out / f"{city.lower()}-{args.source}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(csv_rows(db.series(city, args.source)))
        return {"export": str(path)}
    if args.action == "demo":
        from .demo import rows
        from .etl import refresh
        from .ml import maintain
        refresh(city, "demo", args.days, supplied=rows(city, args.days))
        return maintain(city, "demo", track)
    if args.action == "refresh":
        if args.source == "demo":
            raise ValueError("Use the demo command for synthetic inputs.")
        from .etl import refresh
        return refresh(city, args.source, args.days)
    from .ml import maintain, train
    return (train if args.action == "train" else maintain)(city, args.source, track)


if __name__ == "__main__":
    raise SystemExit(main())

