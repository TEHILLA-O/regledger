"""The orchestration files parse, and the task module does not import Airflow."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_dag_files_parse():
    dag_dir = ROOT / "airflow" / "dags"
    files = list(dag_dir.glob("*.py"))
    assert files
    for path in files:
        ast.parse(path.read_text(encoding="utf-8"))


def test_task_module_has_no_airflow_import():
    source = (ROOT / "airflow" / "dags" / "regledger_tasks.py").read_text(encoding="utf-8")
    assert "import airflow" not in source
    assert "def daily_pipeline" in source
