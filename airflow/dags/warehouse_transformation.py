"""Warehouse transformation.

dbt is invoked as a subprocess so model rows stay in PostgreSQL and are not
pulled through XCom. The task records the process return code.
"""

from datetime import datetime, timedelta
import os
import subprocess

from airflow import DAG
from airflow.operators.python import PythonOperator


def run_dbt():
    project = os.environ.get("REGLEDGER_DBT_DIR", "/opt/airflow/dbt")
    completed = subprocess.run(["dbt", "build", "--project-dir", project, "--profiles-dir", project], check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"dbt build failed with {completed.returncode}")
    return {"returncode": completed.returncode}


with DAG(
    dag_id="warehouse_transformation",
    start_date=datetime(2026, 1, 1),
    schedule="30 6 * * *",
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=10)},
    tags=["regledger"],
) as dag:
    PythonOperator(task_id="dbt_build", python_callable=run_dbt, execution_timeout=timedelta(minutes=30))
