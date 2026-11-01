"""Daily ingestion marker.

The application remains usable without the scheduler. This DAG checks the API
and the configured sources. File arrival is handled by the ingestion centre;
this job does not re-read a changing folder.
"""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from regledger_tasks import check_health, list_sources, login

with DAG(
    dag_id="daily_financial_ingestion",
    start_date=datetime(2026, 1, 1),
    schedule="0 6 * * *",
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    tags=["regledger"],
) as dag:
    PythonOperator(task_id="health", python_callable=check_health)
    PythonOperator(task_id="sources", python_callable=lambda: list_sources(login()))
