"""Secondary dashboard. Start FastAPI first, then streamlit run streamlit_app.py."""
import os

import httpx
import pandas as pd
import streamlit as st

BASE = os.getenv("AQI_API_URL", "http://127.0.0.1:8000").rstrip("/")
st.set_page_config(page_title="AirScope Explorer", layout="wide")


def api(path, params=None):
    try:
        res = httpx.get(f"{BASE}/api/{path}", params=params, timeout=8)
        if res.status_code in (404, 409):
            return None
        res.raise_for_status()
        return res.content if path.endswith(".csv") else res.json()
    except httpx.HTTPError:
        st.error("The AirScope API is unreachable or returned an error.")
        st.stop()


st.title("AirScope Explorer")
config = api("cities")
left, middle, right = st.columns(3)
city = left.selectbox("City", config["cities"])
source = middle.selectbox("Data source", config["sources"], format_func=config["sources"].get)
days = right.selectbox("Period (days)", (7, 30, 90), index=1)
q = {"city": city, "source": source}
if source == "demo":
    st.warning("Synthetic demonstration data")
latest = api("latest", q)
forecast = api("prediction", q)
weather = api("weather", q)
a, b, c = st.columns(3)
a.metric("Latest daily AQI", latest["aqi"] if latest else "Unavailable")
b.metric("Tomorrow’s AQI prediction", forecast["aqi"] if forecast else "Unavailable")
c.metric("Daily temperature", f"{weather['values']['temperature']} °C"
         if weather and "temperature" in weather["values"] else "Unavailable")
if latest:
    st.caption(f"{latest['date']} · {latest['category']} · warehouse update {latest['updated_at']}")
history = api("history", {**q, "days": days}) or []
if history:
    rows = pd.DataFrame([{"date": row["date"], "Daily AQI": row["aqi"], **row["pollutants"]}
                         for row in history]).set_index("date")
    st.line_chart(rows["Daily AQI"])
    pollutants = [col for col in rows if col != "Daily AQI"]
    if pollutants:
        selected = st.selectbox("Pollutant (µg/m³)", pollutants)
        st.line_chart(rows[selected])
    st.download_button("Download CSV", api("export.csv", {**q, "days": days}),
                       f"{city.lower()}-{source}.csv", "text/csv")
else:
    st.info("Refresh or seed the selected city and source to see its history.")
model = api("models", q)
if model:
    st.subheader("Chronological holdout metrics")
    st.caption("Selected on validation MAE: " + model["winner"])
    st.dataframe(pd.DataFrame({name: scores["test"] for name, scores in model["scores"].items()}).T)

