"""One daily, single-task run with sequential city/source processing."""
from airflow import DAG
from airflow.operators.bash import BashOperator
from pendulum import datetime, duration

with DAG(
    dag_id="air_quality_daily",
    start_date=datetime(2025, 1, 1, tz="Asia/Kolkata"),
    schedule="30 6 * * *",
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": duration(minutes=10)},
    tags=["aqi", "etl", "ml"],
):
    BashOperator(
        task_id="refresh_monitor_forecast",
        bash_command="/opt/airflow/aqi-venv/bin/python -m aqi.scheduled",
        cwd="/opt/airflow",
        execution_timeout=duration(hours=2),
    )

