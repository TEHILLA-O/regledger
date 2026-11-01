"""Callable tasks shared by the Airflow DAGs and the local runner.

Large financial payloads stay in PostgreSQL. These tasks only pass dates and
receive summaries.
"""

from __future__ import annotations

import json
import os
import urllib.request


def _request(method: str, path: str, payload: dict | None = None, token: str | None = None):
    base = os.environ.get("REGLEDGER_API_URL", "http://localhost:8000").rstrip("/")
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode())


def login() -> str:
    email = os.environ.get("REGLEDGER_DAG_EMAIL", "analyst@regledger.demo")
    password = os.environ.get("REGLEDGER_DAG_PASSWORD", "DemoAnalyst#2026")
    body = _request("POST", "/api/v1/auth/login", {"email": email, "password": password})
    return body["access_token"]


def check_health() -> dict:
    return _request("GET", "/api/v1/health")


def list_sources(token: str) -> dict:
    return _request("GET", "/api/v1/sources", token=token)


def run_reconciliation(token: str, period_start: str = "2026-01-01", period_end: str = "2026-04-30") -> dict:
    return _request(
        "POST",
        "/api/v1/jobs/reconciliation",
        {"period_start": period_start, "period_end": period_end, "force": False},
        token,
    )


def run_report(token: str, report_type: str = "revenue_assurance", period_start: str = "2026-01-01", period_end: str = "2026-04-30") -> dict:
    return _request(
        "POST",
        "/api/v1/jobs/reporting",
        {"report_type": report_type, "period_start": period_start, "period_end": period_end},
        token,
    )


def run_retention() -> dict:
    email = os.environ.get("REGLEDGER_ADMIN_EMAIL", "admin@regledger.demo")
    password = os.environ.get("REGLEDGER_ADMIN_PASSWORD", "DemoAdmin#2026")
    token = _request("POST", "/api/v1/auth/login", {"email": email, "password": password})["access_token"]
    return _request("POST", "/api/v1/jobs/retention", {}, token)


def daily_pipeline(period_start: str = "2026-01-01", period_end: str = "2026-04-30") -> dict:
    """Health, source catalogue, idempotent reconciliation, then a reporting snapshot."""
    health = check_health()
    if health.get("status") != "ok":
        raise RuntimeError("RegLedger health check failed")
    token = login()
    sources = list_sources(token)
    reconciliation = run_reconciliation(token, period_start, period_end)
    report = run_report(token, "revenue_assurance", period_start, period_end)
    retention = run_retention()
    if reconciliation.get("status") != "succeeded":
        raise RuntimeError("Reconciliation did not succeed")
    if report.get("status") not in {"succeeded", "approved"}:
        raise RuntimeError("Reporting did not succeed")
    return {
        "sources": len(sources.get("items", [])),
        "reconciliation_run_id": reconciliation.get("id"),
        "report_id": report.get("id"),
        "report_status": report.get("status"),
        "retention": retention,
    }
