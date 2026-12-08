FROM python:3.12-slim-bookworm AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    PIP_NO_CACHE_DIR=1 AQI_DATA_DIR=/app/data
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* && useradd --uid 10001 --create-home aqi \
    && mkdir -p /app/data && chown aqi:aqi /app/data
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY aqi aqi
COPY web web
COPY docs/REPORT.md docs/
COPY docs/results/bengaluru-cams.csv docs/results/bengaluru-run.json docs/results/
COPY sql sql
USER aqi
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "aqi.api:app", "--host", "0.0.0.0", "--port", "8000"]

FROM app AS tracking
USER root
COPY requirements-tracking.txt ./
RUN pip install -r requirements-tracking.txt
USER aqi

FROM app AS reporting
USER root
COPY requirements-streamlit.txt ./
RUN pip install -r requirements-streamlit.txt
COPY streamlit_app.py ./
USER aqi
CMD ["streamlit", "run", "streamlit_app.py", "--server.address=0.0.0.0", "--server.headless=true"]

FROM apache/airflow:slim-2.11.0-python3.12 AS scheduler
ENV PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 AIRFLOW_HOME=/opt/airflow/state AQI_DATA_DIR=/opt/airflow/state/data \
    AIRFLOW__CORE__DAGS_FOLDER=/opt/airflow/dags
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
USER airflow
WORKDIR /opt/airflow
COPY --chown=airflow:0 requirements.txt requirements-tracking.txt ./
RUN mkdir -p /opt/airflow/state/data && python -m venv /opt/airflow/aqi-venv \
    && /opt/airflow/aqi-venv/bin/pip install --no-cache-dir -r requirements.txt -r requirements-tracking.txt
COPY --chown=airflow:0 aqi aqi
COPY --chown=airflow:0 dags dags
CMD ["standalone"]

FROM app AS runtime

