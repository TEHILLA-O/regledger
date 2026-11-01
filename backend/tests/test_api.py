"""The API returns persisted reconciliation results, not hard-coded metrics."""

from decimal import Decimal

from app.domain.money import money, percent_fee
from app.synthetic.generator import build_dataset


def _auth(client, email, password):
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _expected_revenue() -> Decimal:
    dataset = build_dataset("ignored", payment_count=1)
    total = Decimal("0")
    for item in dataset.expectations:
        if item["counts_as_revenue_exposure"]:
            total += Decimal(item["amount_at_risk"])
    return money(total, "GBP")


def test_dashboard_exposure_comes_from_the_ledger(client):
    headers = _auth(client, "analyst@regledger.demo", "DemoAnalyst#2026")
    response = client.get("/api/v1/dashboard", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["synthetic_data"] is True
    gbp = next(row for row in body["currencies"] if row["currency"] == "GBP")
    assert Decimal(gbp["potential_exposure"]) == _expected_revenue()
    assert Decimal(gbp["confirmed_loss"]) == Decimal("0")
    assert gbp["match_rate_basis"]
    assert "80.0000" in gbp["potential_exposure"] or Decimal(gbp["potential_exposure"]) == _expected_revenue()


def test_shortfall_case_explains_eighty_pounds_and_not_the_fee(client):
    headers = _auth(client, "analyst@regledger.demo", "DemoAnalyst#2026")
    response = client.get(
        "/api/v1/exceptions",
        headers=headers,
        params={"scenario_id": "SCN-SHORT", "root_cause": "unexplained_shortfall"},
    )
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert Decimal(item["amount_at_risk"]) == Decimal("80.00")
    assert item["counts_as_revenue_exposure"] is True
    assert item["counts_as_confirmed_loss"] is False
    detail = client.get(f"/api/v1/exceptions/{item['id']}", headers=headers)
    evidence = detail.json()["evidence"]
    assert Decimal(evidence["recorded_fee"]) == Decimal("200.00")
    assert Decimal(evidence["refunds"]) == Decimal("300.00")
    assert Decimal(evidence["unexplained"]) == Decimal("80.00")
    comment = client.post(
        f"/api/v1/exceptions/{item['id']}/comments",
        headers=headers,
        json={"body": "Asked the acquirer for the missing deduction narrative."},
    )
    assert comment.status_code == 200


def test_auditor_cannot_reconcile_or_import(client):
    headers = _auth(client, "auditor@regledger.demo", "DemoAuditor#2026")
    denied = client.post(
        "/api/v1/reconciliations",
        headers=headers,
        json={"period_start": "2026-01-01", "period_end": "2026-04-30"},
    )
    assert denied.status_code == 403
    overview = client.get("/api/v1/dashboard", headers=headers)
    assert overview.status_code == 200


def test_timing_case_cannot_be_written_off_as_a_loss(client):
    headers = _auth(client, "analyst@regledger.demo", "DemoAnalyst#2026")
    listing = client.get("/api/v1/exceptions", headers=headers, params={"scenario_id": "SCN-NOT-DUE", "root_cause": "not_yet_due"})
    case_id = listing.json()["items"][0]["id"]
    response = client.post(
        f"/api/v1/exceptions/{case_id}/transition",
        headers=headers,
        json={"status": "written_off", "reason": "This should be refused"},
    )
    assert response.status_code == 400


def test_write_off_is_sticky_when_reconciliation_is_repeated(client):
    headers = _auth(client, "reviewer@regledger.demo", "DemoReviewer#2026")
    analyst = _auth(client, "analyst@regledger.demo", "DemoAnalyst#2026")
    listing = client.get(
        "/api/v1/exceptions",
        headers=analyst,
        params={"scenario_id": "SCN-PARTIAL", "root_cause": "underpayment"},
    )
    case_id = listing.json()["items"][0]["id"]
    written = client.post(
        f"/api/v1/exceptions/{case_id}/transition",
        headers=headers,
        json={"status": "written_off", "reason": "Customer insolvent, recovery closed."},
    )
    assert written.status_code == 200
    assert written.json()["classification"] == "confirmed_loss"
    rerun = client.post(
        "/api/v1/reconciliations",
        headers=analyst,
        json={"period_start": "2026-01-01", "period_end": "2026-04-30", "force": True},
    )
    assert rerun.status_code == 200, rerun.text
    again = client.get("/api/v1/exceptions", headers=analyst, params={"scenario_id": "SCN-PARTIAL", "root_cause": "underpayment"})
    assert again.json()["total"] == 1
    assert again.json()["items"][0]["workflow_status"] == "written_off"
    assert again.json()["items"][0]["counts_as_confirmed_loss"] is True


def test_upload_quarantines_bad_rows_and_is_idempotent(client, tmp_path):
    headers = _auth(client, "analyst@regledger.demo", "DemoAnalyst#2026")
    profiles = client.get("/api/v1/mappings", headers=headers).json()["items"]
    profile = next(item for item in profiles if item["name"] == "Canonical payments")
    before = client.get("/api/v1/payments", headers=headers, params={"page_size": 1}).json()["total"]
    content = (
        "external_id,amount,currency,transaction_date,account_code,status\n"
        "UP-100,12.50,GBP,2026-02-11,gbp-harbour,captured\n"
        "UP-101,not-a-number,GBP,2026-02-11,gbp-harbour,captured\n"
    ).encode()
    dry = client.post(
        "/api/v1/uploads",
        headers=headers,
        files={"file": ("payments.csv", content, "text/csv")},
        data={"source_code": "payments", "dry_run": "true", "mapping_profile_id": profile["id"]},
    )
    assert dry.status_code == 200, dry.text
    assert dry.json()["accepted_count"] == 1
    assert dry.json()["rejected_count"] == 1
    assert client.get("/api/v1/payments", headers=headers, params={"page_size": 1}).json()["total"] == before
    confirmed = client.post(
        "/api/v1/uploads",
        headers=headers,
        files={"file": ("payments.csv", content, "text/csv")},
        data={"source_code": "payments", "dry_run": "false", "mapping_profile_id": profile["id"]},
    )
    assert confirmed.status_code == 200
    assert client.get("/api/v1/payments", headers=headers, params={"page_size": 1}).json()["total"] == before + 1
    replay = client.post(
        "/api/v1/uploads",
        headers=headers,
        files={"file": ("payments.csv", content, "text/csv")},
        data={"source_code": "payments", "dry_run": "false", "mapping_profile_id": profile["id"]},
    )
    assert replay.json()["id"] == confirmed.json()["id"]
    assert client.get("/api/v1/payments", headers=headers, params={"page_size": 1}).json()["total"] == before + 1
    rejected = client.get(f"/api/v1/ingestion-batches/{confirmed.json()['id']}/rejected", headers=headers)
    assert rejected.json()["items"][0]["reasons"]


def test_migration_dry_run_reports_duplicates_and_does_not_insert(client):
    headers = _auth(client, "analyst@regledger.demo", "DemoAnalyst#2026")
    before = client.get("/api/v1/payments", headers=headers, params={"page_size": 1}).json()["total"]
    response = client.post(
        "/api/v1/migrations",
        headers=headers,
        json={
            "name": "Legacy February",
            "dry_run": True,
            "field_map": {
                "legacy_ref": "external_id",
                "amt": "amount",
                "ccy": "currency",
                "paid_on": "transaction_date",
                "merchant_code": "account_code",
            },
            "rows": [
                {"legacy_ref": "LEG-1", "amt": "10.50", "ccy": "GBP", "paid_on": "2026-02-02", "merchant_code": "gbp-harbour"},
                {"legacy_ref": "LEG-1", "amt": "10.50", "ccy": "GBP", "paid_on": "2026-02-02", "merchant_code": "gbp-harbour"},
                {"legacy_ref": "LEG-2", "amt": "x", "ccy": "POUND", "paid_on": "02/02/2026", "merchant_code": "gbp-harbour"},
            ],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "dry_run"
    assert body["target_row_count"] == 0
    assert body["readiness"]["ready"] is False
    assert body["duplicate_count"] >= 1
    assert body["rejected_count"] >= 1
    assert "GBP" in body["control_totals"]
    assert client.get("/api/v1/payments", headers=headers, params={"page_size": 1}).json()["total"] == before


def test_report_control_total_matches_revenue_exposure(client):
    headers = _auth(client, "analyst@regledger.demo", "DemoAnalyst#2026")
    created = client.post(
        "/api/v1/reports",
        headers=headers,
        json={"report_type": "revenue_assurance", "period_start": "2026-01-01", "period_end": "2026-04-30"},
    )
    assert created.status_code == 200, created.text
    report = created.json()
    assert report["status"] == "succeeded"
    assert report["disclaimer"].startswith("Internal reporting template")
    assert any(item["passed"] for item in report["validation_results"])
    downloaded = client.get(f"/api/v1/reports/{report['id']}/download", headers=headers, params={"format": "csv"})
    assert downloaded.status_code == 200
    assert "amount_at_risk" in downloaded.text
    reviewer = _auth(client, "reviewer@regledger.demo", "DemoReviewer#2026")
    approved = client.post(f"/api/v1/reports/{report['id']}/approve", headers=reviewer)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_warehouse_preview_is_read_only_and_listed(client):
    headers = _auth(client, "auditor@regledger.demo", "DemoAuditor#2026")
    catalogue = client.get("/api/v1/warehouse", headers=headers)
    assert catalogue.status_code == 200
    assert catalogue.json()["sql_execution"] is False
    invoices = next(item for item in catalogue.json()["items"] if item["name"] == "invoices")
    assert invoices["row_count"] > 0
    preview = client.get("/api/v1/warehouse/invoices", headers=headers, params={"limit": 2})
    assert preview.status_code == 200
    assert len(preview.json()["rows"]) == 2
    blocked = client.get("/api/v1/warehouse/pg_catalog", headers=headers)
    assert blocked.status_code == 404


def test_repeated_reconciliation_without_force_reuses_the_run(client):
    headers = _auth(client, "analyst@regledger.demo", "DemoAnalyst#2026")
    first = client.post("/api/v1/reconciliations", headers=headers, json={"period_start": "2026-01-01", "period_end": "2026-04-30"})
    second = client.post("/api/v1/reconciliations", headers=headers, json={"period_start": "2026-01-01", "period_end": "2026-04-30"})
    assert first.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["status"] == "succeeded"


def test_fee_math_used_by_the_missing_bank_scenario():
    net = money(Decimal("153.06") - percent_fee(Decimal("153.06"), Decimal("0.02"), "GBP"), "GBP")
    assert net == Decimal("150.00")
