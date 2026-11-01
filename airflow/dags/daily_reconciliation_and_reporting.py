"""Reconciliation, revenue assurance, and reporting for a fixed window."""

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from regledger_tasks import daily_pipeline

with DAG(
    dag_id="daily_reconciliation_and_reporting",
    start_date=datetime(2026, 1, 1),
    schedule="0 7 * * *",
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    tags=["regledger"],
) as dag:
    PythonOperator(
        task_id="reconcile_and_report",
        python_callable=daily_pipeline,
        op_kwargs={"period_start": "2026-01-01", "period_end": "2026-04-30"},
        execution_timeout=timedelta(minutes=30),
    )
