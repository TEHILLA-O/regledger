"""Internal reporting templates.

These are preparation outputs. They are not certified submissions to any regulator.
Every total is computed from the stored financial rows and written onto the run
so a later reader can reproduce it.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.money import ZERO, money
from app.models.financial import Chargeback, FinancialAccount, Invoice, Payment, Refund, Settlement
from app.models.operations import ReportingRun, TradeRecord
from app.models.reconciliation import ReconciliationException, ReconciliationRun
from app.services.audit_service import record_audit
from app.services.dashboard_service import dashboard, revenue_summary

DISCLAIMER = (
    "Internal reporting template for RegLedger. This is a regulatory-preparation output, "
    "not a certified submission to any regulator. Totals are currency-specific."
)
TEMPLATES = {
    "transaction_volume": "1.0",
    "settlement_reconciliation": "1.0",
    "outstanding_balances": "1.0",
    "financial_exceptions": "1.0",
    "payment_activity": "1.0",
    "revenue_assurance": "1.0",
    "trade_settlement_exposure": "1.0",
    "uk_payment_services_activity": "1.0",
}


def generate_report(
    session: Session,
    *,
    organisation_id: str,
    actor_id: str | None,
    report_type: str,
    period_start: date,
    period_end: date,
    export_dir: str,
    request_id: str | None = None,
) -> ReportingRun:
    if report_type not in TEMPLATES:
        raise ValueError(f"Unknown report type {report_type}")
    if period_end < period_start:
        raise ValueError("Invalid period")
    validation = []
    if period_end < period_start:
        validation.append({"check": "period", "passed": False, "message": "Period end is before period start"})
    body, totals = _build(session, organisation_id, report_type, period_start, period_end)
    if not body["rows"] and report_type != "trade_settlement_exposure":
        validation.append({"check": "rows", "passed": False, "message": "No rows were available for this period"})
    else:
        validation.append({"check": "rows", "passed": True, "message": f"{len(body['rows'])} rows"})
    validation.append(_control_check(body, totals))
    run_ids = [
        row.id
        for row in session.scalars(
            select(ReconciliationRun).where(ReconciliationRun.organisation_id == organisation_id, ReconciliationRun.status == "succeeded")
        ).all()
    ]
    batch_ids = sorted({row.batch_id for row in session.scalars(select(Payment).where(Payment.organisation_id == organisation_id)).all() if row.batch_id})
    report = ReportingRun(
        organisation_id=organisation_id,
        report_type=report_type,
        template_version=TEMPLATES[report_type],
        period_start=period_start,
        period_end=period_end,
        data_cutoff=datetime.now(timezone.utc),
        status="running",
        source_batch_ids=batch_ids,
        reconciliation_run_ids=run_ids[:20],
        control_totals=totals,
        validation_results=validation,
        disclaimer=DISCLAIMER,
        requested_by=actor_id,
    )
    session.add(report)
    session.flush()
    folder = Path(export_dir) / report.id
    folder.mkdir(parents=True, exist_ok=True)
    csv_path = folder / f"{report_type}.csv"
    xlsx_path = folder / f"{report_type}.xlsx"
    pdf_path = folder / f"{report_type}.pdf"
    _write_csv(csv_path, body)
    _write_xlsx(xlsx_path, body, totals, report)
    _write_pdf(pdf_path, body, totals, report)
    failed = [item for item in validation if not item["passed"]]
    report.status = "failed_validation" if failed else "succeeded"
    report.output_paths = {"csv": str(csv_path), "xlsx": str(xlsx_path), "pdf": str(pdf_path)}
    report.finished_at = datetime.now(timezone.utc)
    record_audit(
        session,
        organisation_id=organisation_id,
        actor_id=actor_id,
        action="report.generated",
        entity_type="reporting_run",
        entity_id=report.id,
        summary={"report_type": report_type, "template_version": report.template_version, "control_totals": totals, "status": report.status},
        request_id=request_id,
    )
    session.commit()
    session.refresh(report)
    return report


def approve_report(session: Session, report: ReportingRun, actor_id: str, request_id: str | None = None) -> ReportingRun:
    if report.status != "succeeded":
        raise ValueError("Only a validated report can be approved")
    report.approved_by = actor_id
    report.approved_at = datetime.now(timezone.utc)
    report.status = "approved"
    record_audit(
        session,
        organisation_id=report.organisation_id,
        actor_id=actor_id,
        action="report.approved",
        entity_type="reporting_run",
        entity_id=report.id,
        summary={"status": "approved"},
        request_id=request_id,
    )
    session.commit()
    session.refresh(report)
    return report


def _build(session, organisation_id, report_type, period_start, period_end):
    if report_type in {"transaction_volume", "payment_activity"}:
        payments = session.scalars(
            select(Payment).where(
                Payment.organisation_id == organisation_id,
                Payment.transaction_date >= period_start,
                Payment.transaction_date <= period_end,
            )
        ).all()
        rows = [
            {
                "external_id": row.external_id,
                "currency": row.currency,
                "amount": format(row.amount, "f"),
                "transaction_date": row.transaction_date.isoformat(),
                "status": row.status,
                "account_id": row.account_id,
            }
            for row in payments
        ]
        totals = _currency_totals((row.currency, row.amount) for row in payments if row.status == "captured")
        return {"title": report_type.replace("_", " ").title(), "columns": list(rows[0].keys()) if rows else [], "rows": rows}, totals
    if report_type == "settlement_reconciliation":
        settlements = session.scalars(
            select(Settlement).where(
                Settlement.organisation_id == organisation_id,
                Settlement.settlement_date >= period_start,
                Settlement.settlement_date <= period_end,
            )
        ).all()
        rows = [
            {
                "external_id": row.external_id,
                "currency": row.currency,
                "gross_amount": format(row.gross_amount, "f"),
                "fee_amount": format(row.fee_amount, "f"),
                "refund_amount": format(row.refund_amount, "f"),
                "chargeback_amount": format(row.chargeback_amount, "f"),
                "net_amount": format(row.net_amount, "f"),
                "settlement_date": row.settlement_date.isoformat(),
                "payout_reference": row.payout_reference,
            }
            for row in settlements
        ]
        totals = _currency_totals((row.currency, row.net_amount) for row in settlements)
        totals_gross = _currency_totals((row.currency, row.gross_amount) for row in settlements)
        totals["gross"] = totals_gross
        return {"title": "Settlement reconciliation", "columns": list(rows[0].keys()) if rows else [], "rows": rows}, totals
    if report_type == "outstanding_balances":
        invoices = session.scalars(
            select(Invoice).where(
                Invoice.organisation_id == organisation_id,
                Invoice.issue_date >= period_start,
                Invoice.issue_date <= period_end,
                Invoice.status.in_(("issued", "partially_paid")),
            )
        ).all()
        rows = [
            {
                "external_id": row.external_id,
                "currency": row.currency,
                "amount": format(row.amount, "f"),
                "due_date": row.due_date.isoformat(),
                "status": row.status,
            }
            for row in invoices
        ]
        return {"title": "Outstanding balances", "columns": list(rows[0].keys()) if rows else [], "rows": rows}, _currency_totals((row.currency, row.amount) for row in invoices)
    if report_type in {"financial_exceptions", "revenue_assurance"}:
        cases = session.scalars(
            select(ReconciliationException).where(ReconciliationException.organisation_id == organisation_id, ReconciliationException.is_current.is_(True))
        ).all()
        rows = [
            {
                "case_key": row.case_key,
                "currency": row.currency,
                "classification": row.classification,
                "root_cause": row.root_cause,
                "workflow_status": row.workflow_status,
                "expected_amount": format(row.expected_amount, "f"),
                "actual_amount": format(row.actual_amount, "f"),
                "difference": format(row.difference, "f"),
                "amount_at_risk": format(row.amount_at_risk, "f"),
                "counts_as_revenue_exposure": row.counts_as_revenue_exposure,
            }
            for row in cases
        ]
        exposure = _currency_totals(
            (row.currency, row.amount_at_risk)
            for row in cases
            if row.counts_as_revenue_exposure and row.workflow_status in {"open", "under_investigation"}
        )
        return {"title": report_type.replace("_", " ").title(), "columns": list(rows[0].keys()) if rows else [], "rows": rows}, exposure
    if report_type == "uk_payment_services_activity":
        return _uk_payment_services_activity(session, organisation_id, period_start, period_end)
    trades = session.scalars(select(TradeRecord).where(TradeRecord.organisation_id == organisation_id)).all()
    rows = [
        {
            "external_id": row.external_id,
            "currency": row.currency,
            "notional": format(row.notional, "f"),
            "status": row.status,
            "trade_date": row.trade_date.isoformat(),
            "settlement_date": row.settlement_date.isoformat(),
        }
        for row in trades
        if period_start <= row.trade_date <= period_end
    ]
    open_notional = _currency_totals((row.currency, row.notional) for row in trades if row.status in {"failed", "delayed"} and period_start <= row.trade_date <= period_end)
    return {"title": "Trade settlement exposure", "columns": list(rows[0].keys()) if rows else [], "rows": rows}, open_notional


def _uk_payment_services_activity(session, organisation_id, period_start, period_end):
    """Preparation layout for payment count and value by currency.

    The columns follow the public categories used in UK payment-statistics
    publications: number of payments, value of payments, refunds, and
    chargebacks. This is not a Bank of England or Payment Systems Regulator return.
    """
    payments = session.scalars(
        select(Payment).where(
            Payment.organisation_id == organisation_id,
            Payment.transaction_date >= period_start,
            Payment.transaction_date <= period_end,
            Payment.status == "captured",
        )
    ).all()
    account_ids = session.scalars(select(FinancialAccount.id).where(FinancialAccount.organisation_id == organisation_id)).all()
    refunds = session.scalars(select(Refund).where(Refund.account_id.in_(account_ids))).all() if account_ids else []
    chargebacks = session.scalars(select(Chargeback).where(Chargeback.account_id.in_(account_ids))).all() if account_ids else []
    by_currency: dict[str, dict] = {}
    for row in payments:
        bucket = by_currency.setdefault(row.currency, {"count": 0, "amount": ZERO, "refunds": ZERO, "chargebacks": ZERO})
        bucket["count"] += 1
        bucket["amount"] += row.amount
    for row in refunds:
        if row.refund_date < period_start or row.refund_date > period_end:
            continue
        bucket = by_currency.setdefault(row.currency, {"count": 0, "amount": ZERO, "refunds": ZERO, "chargebacks": ZERO})
        bucket["refunds"] += row.amount
    for row in chargebacks:
        if row.chargeback_date < period_start or row.chargeback_date > period_end:
            continue
        bucket = by_currency.setdefault(row.currency, {"count": 0, "amount": ZERO, "refunds": ZERO, "chargebacks": ZERO})
        bucket["chargebacks"] += row.amount
    rows = [
        {
            "currency": currency,
            "payment_count": values["count"],
            "amount": format(money(values["amount"], currency), "f"),
            "refund_value": format(money(values["refunds"], currency), "f"),
            "chargeback_value": format(money(values["chargebacks"], currency), "f"),
            "specification": "UK payment statistics preparation v1.0",
        }
        for currency, values in sorted(by_currency.items())
    ]
    totals = {row["currency"]: row["amount"] for row in rows}
    return {
        "title": "UK payment services activity (preparation, not a certified return)",
        "columns": list(rows[0].keys()) if rows else [],
        "rows": rows,
    }, totals


def _currency_totals(pairs) -> dict:
    totals: dict[str, Decimal] = {}
    for currency, amount in pairs:
        totals[currency] = totals.get(currency, ZERO) + amount
    return {currency: format(money(amount, currency), "f") for currency, amount in sorted(totals.items())}


def _control_check(body, totals) -> dict:
    # Re-sum the exported amount-like column and compare with the stored control total.
    amount_column = next(
        (name for name in ("amount", "net_amount", "amount_at_risk", "notional") if body["rows"] and name in body["rows"][0]),
        None,
    )
    if amount_column is None:
        return {"check": "control_total", "passed": True, "message": "No amount column to cross-foot"}
    if amount_column == "amount_at_risk":
        relevant = [row for row in body["rows"] if row.get("counts_as_revenue_exposure") and row["workflow_status"] in {"open", "under_investigation"}]
    elif amount_column == "notional":
        relevant = [row for row in body["rows"] if row["status"] in {"failed", "delayed"}]
    elif amount_column == "amount" and body["rows"] and "status" in body["rows"][0] and "due_date" not in body["rows"][0]:
        relevant = [row for row in body["rows"] if row.get("status") == "captured"]
    else:
        relevant = body["rows"]
    recomputed: dict[str, Decimal] = {}
    for row in relevant:
        currency = row["currency"]
        recomputed[currency] = recomputed.get(currency, ZERO) + Decimal(row[amount_column])
    rendered = {currency: format(money(amount, currency), "f") for currency, amount in recomputed.items()}
    comparable = {key: value for key, value in totals.items() if key != "gross"}
    passed = rendered == comparable
    return {
        "check": "control_total",
        "passed": passed,
        "message": "Exported rows cross-foot to the control totals" if passed else f"Control break {rendered} vs {comparable}",
    }


def _write_csv(path: Path, body: dict) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=body["columns"] or ["empty"])
        writer.writeheader()
        for row in body["rows"]:
            writer.writerow(row)


def _write_xlsx(path: Path, body: dict, totals: dict, report: ReportingRun) -> None:
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary.append(["RegLedger internal report"])
    summary.append(["Disclaimer", report.disclaimer])
    summary.append(["Type", report.report_type])
    summary.append(["Template", report.template_version])
    summary.append(["Period", f"{report.period_start.isoformat()} to {report.period_end.isoformat()}"])
    summary.append(["Data cutoff", report.data_cutoff.isoformat()])
    summary.append([])
    summary.append(["Control currency", "Amount"])
    for key, value in totals.items():
        if key == "gross":
            for currency, amount in value.items():
                summary.append([f"gross {currency}", amount])
        else:
            summary.append([key, value])
    detail = workbook.create_sheet("Detail")
    if body["columns"]:
        detail.append(body["columns"])
        for row in body["rows"]:
            detail.append([row.get(column) for column in body["columns"]])
    workbook.save(path)


def _write_pdf(path: Path, body: dict, totals: dict, report: ReportingRun) -> None:
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(str(path), pagesize=A4, title=body["title"])
    story = [
        Paragraph(body["title"], styles["Title"]),
        Paragraph(report.disclaimer, styles["Italic"]),
        Spacer(1, 8),
        Paragraph(
            f"Period {report.period_start.isoformat()} to {report.period_end.isoformat()}. "
            f"Template {report.template_version}. Cutoff {report.data_cutoff.isoformat()}.",
            styles["Normal"],
        ),
        Spacer(1, 8),
        Paragraph("Control totals", styles["Heading2"]),
    ]
    total_rows = [["Currency or measure", "Amount"]]
    for key, value in totals.items():
        if isinstance(value, dict):
            for currency, amount in value.items():
                total_rows.append([f"{key} {currency}", str(amount)])
        else:
            total_rows.append([str(key), str(value)])
    story.append(Table(total_rows, hAlign="LEFT"))
    story.append(Spacer(1, 8))
    story.append(Paragraph(f"Detail rows: {len(body['rows'])}. Full detail is in the CSV and XLSX exports.", styles["Normal"]))
    document.build(story)


def reporting_context(session: Session, organisation_id: str, period_start: date, period_end: date) -> dict:
    """Small helper so the UI can show the same headline the export will use."""
    return {
        "dashboard": dashboard(session, organisation_id, period_start, period_end),
        "revenue": revenue_summary(session, organisation_id),
        "templates": [{"report_type": key, "template_version": value, "disclaimer": DISCLAIMER} for key, value in TEMPLATES.items()],
    }
