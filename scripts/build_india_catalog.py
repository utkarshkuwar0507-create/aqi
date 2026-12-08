"""Build the browser catalog from GeoNames cities500 and geoBoundaries ADM1."""
import json
from math import hypot
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "india-sources"
OUT = ROOT / "web" / "india"
UTS = {"01", "05", "07", "12", "14", "22", "41", "52"}
NAMES = {
    "Andaman & Nicobar": "Andaman and Nicobar Islands",
    "Andaman and Nicobar": "Andaman and Nicobar Islands",
    "Jammu & Kashmir": "Jammu and Kashmir",
    "Bangalore": "Bengaluru",
    "Port Blair": "Sri Vijaya Puram",
}
LEGACY_CODES = {"32": "52", "27": "52"}


def simplify(points, tolerance=.018):
    """Preserve midpoints with a perpendicular error above the tolerance."""
    start, end = points[0], points[-1]
    dx, dy = end[0] - start[0], end[1] - start[1]
    distance = hypot(dx, dy)
    if len(points) <= 2:
        return points
    errors = [
        abs(dx * (p[1] - start[1]) - dy * (p[0] - start[0])) / distance
        if distance else hypot(p[0] - start[0], p[1] - start[1])
        for p in points[1:-1]
    ]
    index = max(range(len(errors)), key=errors.__getitem__)
    if errors[index] <= tolerance:
        return [start, end]
    split = index + 1
    return simplify(points[:split + 1], tolerance)[:-1] + simplify(points[split:], tolerance)


def boundaries(path, codes):
    for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
        name = feature["properties"]["shapeName"]
        geometry = feature["geometry"]
        polygons = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            polygons = [polygons]
        rings = []
        for polygon in polygons:
            for ring in polygon:
                points = simplify(ring)
                ring = points if len(points) >= 4 else ring if len(ring) <= 8 else []
                if ring:
                    rings.append([[round(lon, 3), round(lat, 3)] for lon, lat in ring])
        yield (codes[NAMES.get(name, name)], rings)


def main():
    states = {}
    for row in (SOURCE / "admin1CodesASCII.txt").read_text(encoding="utf-8").splitlines():
        ident, name, _, geoname_id = row.split("\t")
        if ident.startswith("IN."):
            code = ident[3:]
            states[code] = [NAMES.get(name, name), code in UTS, geoname_id]
    cities = []
    with ZipFile(SOURCE / "cities500.zip") as archive, archive.open("cities500.txt") as source:
        for line in source:
            fields = line.decode("utf-8").strip("\r\n").split("\t")
            if fields[8] != "IN":
                continue
            ident, name, ascii_name = fields[:3]
            code = LEGACY_CODES.get(fields[10], fields[10])
            if code not in states:
                continue
            display = NAMES.get(name, name)
            alias = "Bangalore" if display == "Bengaluru" else "Port Blair" if display == "Sri Vijaya Puram" else ascii_name
            cities.append([ident, display, code, round(float(fields[4]), 4), round(float(fields[5]), 4),
                           int(fields[14]), alias if alias != display else ""])
    cities.sort(key=lambda row: (-row[5], row[1]))
    codes = {region[0]: code for code, region in states.items()}
    shapes = dict(boundaries(SOURCE / "india-boundaries.geojson", codes))
    assert len(states) == len(shapes) == 36
    assert set(row[2] for row in cities) == set(states)
    OUT.mkdir(parents=True, exist_ok=True)
    for file, value in {"catalog.json": {"regions": states, "cities": cities}, "map.json": shapes}.items():
        (OUT / file).write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(cities):,} locations in {len(states)} regions")


if __name__ == "__main__":
    main()
