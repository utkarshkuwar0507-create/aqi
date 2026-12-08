"""Daily AQI sub-indices from 40 CFR Part 58 Appendix G, Table 2 (2024 revision)."""
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

AQ = [(0, 50), (51, 100), (101, 150), (151, 200), (201, 300), (301, 500)]
BANDS = {
    "pm25": [(0, 9), (9.1, 35.4), (35.5, 55.4), (55.5, 125.4), (125.5, 225.4), (225.5, 325.4)],
    "pm10": [(0, 54), (55, 154), (155, 254), (255, 354), (355, 424), (425, 604)],
    "co": [(0, 4.4), (4.5, 9.4), (9.5, 12.4), (12.5, 15.4), (15.5, 30.4), (30.5, 50.4)],
    "no2": [(0, 53), (54, 100), (101, 360), (361, 649), (650, 1249), (1250, 2049)],
    "o3": [(0, .054), (.055, .070), (.071, .085), (.086, .105), (.106, .200)],
    "o3_1h": [None, None, (.125, .164), (.165, .204), (.205, .404), (.405, .604)],
    "so2": [(0, 35), (36, 75), (76, 185), (186, 304)],
    "so2_24h": [None, None, None, None, (305, 604), (605, 1004)],
}
MOLECULAR_WEIGHT = {"co": 28.01, "no2": 46.01, "so2": 64.07, "o3": 48.00}
PRECISION = {"pm25": ".1", "co": ".1", "o3": ".001", "o3_1h": ".001"}
LEVELS = [
    (50, "Good", "#35bb83", "Outdoor activity is generally fine."),
    (100, "Moderate", "#dfb83d", "Unusually sensitive people can reduce prolonged outdoor exertion if symptoms develop."),
    (150, "Unhealthy for Sensitive Groups", "#ec913d", "Sensitive groups should reduce prolonged or heavy outdoor exertion."),
    (200, "Unhealthy", "#ef6468", "Reduce prolonged outdoor exertion. Sensitive groups should avoid it."),
    (300, "Very Unhealthy", "#b981ef", "Avoid prolonged outdoor exertion. Sensitive groups should avoid outdoor physical activity."),
    (float("inf"), "Hazardous", "#b35a79", "Avoid outdoor physical activity and check local advisories."),
]


def severity(aqi):
    for limit, label, color, advice in LEVELS:
        if aqi <= limit:
            return {"category": label, "color": color, "advice": advice}


def subindex(name, concentration):
    if concentration is None:
        return None
    value = Decimal(str(concentration)).quantize(Decimal(PRECISION.get(name, "1")), rounding=ROUND_DOWN)
    bands = [(Decimal(str(pair[0])), Decimal(str(pair[1])), *score)
             for pair, score in zip(BANDS[name], AQ) if pair is not None]
    for low, high, start, end in bands:
        if low <= value <= high or (end == 500 and value > high):
            result = start + (end - start) * (value - low) / (high - low)
            return int(result.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if name == "o3" and value > Decimal(".200"):
        return 301
    if name == "so2" and value > 304:
        return 200
    return None


def gas_index_units(name, mass):
    if name not in MOLECULAR_WEIGHT:
        return mass
    ppm = mass * 24.45 / (1000 * MOLECULAR_WEIGHT[name])
    return ppm if name in ("co", "o3") else ppm * 1000

