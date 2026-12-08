-- Tableau Desktop Custom SQL for the daily view.
SELECT
    city, source, day AS date, aqi,
    payload ->> 'category' AS category,
    payload ->> 'dominant_pollutant' AS dominant_pollutant,
    (payload -> 'pollutants' ->> 'pm25')::numeric AS pm25,
    (payload -> 'pollutants' ->> 'pm10')::numeric AS pm10,
    (payload -> 'pollutants' ->> 'co')::numeric AS co,
    (payload -> 'pollutants' ->> 'no2')::numeric AS no2,
    (payload -> 'pollutants' ->> 'so2')::numeric AS so2,
    (payload -> 'pollutants' ->> 'o3')::numeric AS o3,
    (payload -> 'weather' ->> 'temperature')::numeric AS temperature,
    (payload -> 'weather' ->> 'humidity')::numeric AS humidity,
    (payload -> 'weather' ->> 'wind')::numeric AS wind,
    (payload -> 'weather' ->> 'precipitation')::numeric AS precipitation,
    updated::timestamptz AS updated_at
FROM analytics.daily_aqi;

