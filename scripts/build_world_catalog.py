"""Build world capitals and outlines from GeoNames and Natural Earth."""
import json
import unicodedata
from zipfile import ZipFile

from build_india_catalog import ROOT, SOURCE

COUNTRIES = """
DZ AO BJ BW BF BI CV CM CF TD KM CG CD DJ EG GQ ER SZ ET GA GM GH GN GW CI KE LS LR LY MG MW ML MR MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW
AF AM AZ BH BD BT BN KH CN CY GE IN ID IR IQ IL JP JO KZ KW KG LA LB MY MV MN MM NP KP OM PK PS PH QA SA SG KR LK SY TJ TH TL TR TM AE UZ VN YE
AL AD AT BY BE BA BG HR CZ DK EE FI FR DE GR HU IS IE IT LV LI LT LU MT MD MC ME NL MK NO PL PT RO RU SM RS SK SI ES SE CH UA GB VA
AG AR BS BB BZ BO BR CA CL CO CR CU DM DO EC SV GD GT GY HT HN JM MX NI PA PY PE KN LC VC SR TT US UY VE
AU FJ KI MH FM NR NZ PW PG WS SB TO TV VU
""".split()
COUNTRY_NAMES = {"PS": "Palestine", "VA": "Vatican City", "TR": "Türkiye"}
CAPITALS = {
    "BO": [("Sucre", -19.033, -65.262), ("La Paz", -16.500, -68.150)],
    "LK": [("Sri Jayawardenepura Kotte", 6.895, 79.903), ("Colombo", 6.932, 79.848)],
    "NR": [("Yaren (seat of government)", -.547, 166.921)],
    "PS": [("East Jerusalem (claimed)", 31.782, 35.229), ("Ramallah (administrative seat)", 31.904, 35.203)],
    "SZ": [("Mbabane", -26.317, 31.133), ("Lobamba", -26.467, 31.200)],
    "VA": [("Vatican City", 41.903, 12.453)],
    "ZA": [("Pretoria", -25.744, 28.188), ("Cape Town", -33.926, 18.423), ("Bloemfontein", -29.121, 26.214)],
}


def key(value):
    return "".join(char.lower() for char in unicodedata.normalize("NFD", value) if char.isalnum())


def main():
    assert len(set(COUNTRIES)) == len(COUNTRIES) == 195
    countries = {}
    for row in (SOURCE / "countryInfo.txt").read_text(encoding="utf-8").splitlines():
        if row.startswith("#") or not row:
            continue
        code, _, _, _, name, capital, *_ = row.split("\t")
        if code in COUNTRIES:
            countries[code] = [COUNTRY_NAMES.get(code, name), capital]
    assert len(countries) == 195 and all(row[1] for row in countries.values())

    coords = {}
    largest = {}
    with ZipFile(SOURCE / "cities500.zip") as archive, archive.open("cities500.txt") as source:
        for line in source:
            fields = line.decode("utf-8").split("\t")
            code = fields[8]
            if code not in countries:
                continue
            name = key(countries[code][1])
            lat, lon = round(float(fields[4]), 3), round(float(fields[5]), 3)
            population = int(fields[14])
            if code not in largest or population > largest[code][0]:
                largest[code] = [population, fields[1], lat, lon]
            exact = name in (key(fields[1]), key(fields[2]))
            seat = fields[7] == "PPLC"
            if exact or seat:
                score = 2 * exact + seat
                if score > coords.get(code, [0])[0]:
                    coords[code] = [score, lat, lon]

    features = json.loads((SOURCE / "world.geojson").read_text(encoding="utf-8"))["features"]
    polygons = []
    for feature in features:
        code = feature["properties"]["ISO_A2_EH"]
        if code == "AQ":
            continue
        geometry = feature["geometry"]
        groups = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        rings = [[[round(lon, 2), round(lat, 2)] for lon, lat in ring] for polygon in groups for ring in polygon]
        polygons.append([code, rings])
    directory = []
    for code, (name, capital) in sorted(countries.items(), key=lambda item: key(item[1][0])):
        capitals = CAPITALS[code] if code in CAPITALS else [[capital, *coords[code][1:]]]
        main_city = largest[code][1:] if code in largest else capitals[0]
        directory.append([code, name, capitals, main_city])
    data = {"countries": directory, "shapes": polygons}
    (ROOT / "web" / "india" / "world.json").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"{len(directory)} countries, {sum(len(row[2]) for row in directory)} capital markers")


if __name__ == "__main__":
    main()
