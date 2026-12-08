import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
IST = ZoneInfo("Asia/Kolkata")
CITIES = {
    "Bengaluru": (12.9716, 77.5946),
    "Delhi": (28.6139, 77.2090),
    "Mumbai": (19.0760, 72.8777),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Kolkata": (22.5726, 88.3639),
}
POLLUTANTS = ("pm25", "pm10", "co", "no2", "so2", "o3")
WEATHER = ("temperature", "humidity", "wind", "precipitation")
SOURCES = {"cams": "Open-Meteo / CAMS model estimates", "openaq": "OpenAQ station observations",
           "demo": "Synthetic demonstration data"}
DATA = Path(os.getenv("AQI_DATA_DIR") or ROOT / "data").resolve()


def today():
    return datetime.now(IST).date()

