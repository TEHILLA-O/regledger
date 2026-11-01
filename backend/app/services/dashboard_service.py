"""Dashboard and revenue figures computed from persisted rows.

Totals stay in Decimal and are never combined across currencies. A converted
figure is only returned when an exchange rate is on file, and it carries the
rate, source, and date with it.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.money import ZERO, money
from app.models.financial import ExchangeRate, Invoice, Payment, Settlement
from app.models.reconciliation import ReconciliationException, ReconciliationMatch, ReconciliationRun


def latest_run(session: Session, organisation_id: str) -> ReconciliationRun | None:
    return session.scalar(
        select(ReconciliationRun)
        .where(ReconciliationRun.organisation_id == organisation_id, ReconciliationRun.status == "succeeded")
        .order_by(ReconciliationRun.finished_at.desc())
    )


def dashboard(session: Session, organisation_id: str, period_start: date, period_end: date) -> dict:
    payments = session.scalars(
        select(Payment).where(
            Payment.organisation_id == organisation_id,
            Payment.transaction_date >= period_start,
            Payment.transaction_date <= period_end,
            Payment.status == "captured",
        )
    ).all()
    invoices = session.scalars(
        select(Invoice).where(
            Invoice.organisation_id == organisation_id,
            Invoice.issue_date >= period_start,
            Invoice.issue_date <= period_end,
            Invoice.status != "cancelled",
        )
    ).all()
    run = latest_run(session, organisation_id)
    matches = []
    if run is not None:
        matches = session.scalars(
            select(ReconciliationMatch).where(
                ReconciliationMatch.run_id == run.id,
                ReconciliationMatch.stage == "invoice_payment",
            )
        ).all()
    cases = session.scalars(
        select(ReconciliationException).where(
            ReconciliationException.organisation_id == organisation_id,
            ReconciliationException.is_current.is_(True),
        )
    ).all()
    currencies = sorted({row.currency for row in payments} | {row.currency for row in invoices} | {row.currency for row in cases})
    by_currency = []
    for currency in currencies:
        volume = _sum(row.amount for row in payments if row.currency == currency)
        invoice_value = _sum(row.amount for row in invoices if row.currency == currency)
        reconciled = _sum(
            row.actual_amount
            for row in matches
            if row.currency == currency and row.outcome in {"matched", "partially_matched"}
        )
        invoice_expected = _sum(row.expected_amount for row in matches if row.currency == currency)
        open_invoice = _sum(
            row.difference
            for row in matches
            if row.currency == currency and row.difference is not None and row.difference > ZERO and row.outcome != "matched"
        )
        potential = _sum(
            row.amount_at_risk
            for row in cases
            if row.currency == currency and row.counts_as_revenue_exposure and row.workflow_status in {"open", "under_investigation"}
        )
        confirmed = _sum(
            row.amount_at_risk
            for row in cases
            if row.currency == currency and row.counts_as_confirmed_loss and row.workflow_status == "written_off"
        )
        denominator = invoice_expected if invoice_expected > ZERO else invoice_value
        match_rate = None if denominator == ZERO else (reconciled / denominator).quantize(Decimal("0.0001"))
        by_currency.append(
            {
                "currency": currency,
                "payment_volume": volume,
                "invoice_value": invoice_value,
                "reconciled_value": reconciled,
                "unreconciled_value": open_invoice,
                "potential_exposure": potential,
                "confirmed_loss": confirmed,
                "match_rate": match_rate,
                "match_rate_numerator": reconciled,
                "match_rate_denominator": denominator,
                "match_rate_basis": "Allocated invoice amount divided by invoice amounts in the latest reconciliation run",
            }
        )
    weeks = defaultdict(lambda: defaultdict(lambda: ZERO))
    for row in payments:
        label = row.transaction_date.isocalendar()
        key = f"{label.year}-W{label.week:02d}"
        weeks[key][row.currency] += row.amount
    trend = [
        {"week": week, "currency": currency, "payment_volume": money(amount, currency)}
        for week, currencies_in_week in sorted(weeks.items())
        for currency, amount in sorted(currencies_in_week.items())
    ]
    open_cases = [row for row in cases if row.workflow_status in {"open", "under_investigation"}]
    return {
        "period_start": period_start,
        "period_end": period_end,
        "business_date": run.period_end if run else period_end,
        "reconciliation_run_id": None if run is None else run.id,
        "reconciliation_finished_at": None if run is None else run.finished_at,
        "synthetic_data": True,
        "currencies": by_currency,
        "open_exceptions": len(open_cases),
        "exceptions_requiring_review": sum(1 for row in open_cases if row.requires_review),
        "trend": trend,
        "note": "Currency totals are not added together. Confirmed loss is only populated when a case is written off.",
    }


def revenue_summary(session: Session, organisation_id: str) -> dict:
    cases = session.scalars(
        select(ReconciliationException).where(
            ReconciliationException.organisation_id == organisation_id,
            ReconciliationException.is_current.is_(True),
        )
    ).all()
    settlements = session.scalars(select(Settlement).where(Settlement.organisation_id == organisation_id)).all()
    by_cause = defaultdict(lambda: defaultdict(lambda: ZERO))
    by_class = defaultdict(lambda: defaultdict(lambda: ZERO))
    ageing = defaultdict(lambda: defaultdict(lambda: ZERO))
    for row in cases:
        if row.counts_as_revenue_exposure and row.workflow_status in {"open", "under_investigation"}:
            by_cause[row.root_cause][row.currency] += row.amount_at_risk
            bucket = _age_bucket(row.age_days)
            ageing[bucket][row.currency] += row.amount_at_risk
        if row.workflow_status in {"open", "under_investigation", "written_off"}:
            amount = row.amount_at_risk if row.amount_at_risk > ZERO else abs(row.difference)
            by_class[row.classification][row.currency] += amount
    return {
        "by_root_cause": _nested(by_cause),
        "by_classification": _nested(by_class),
        "ageing": _nested(ageing),
        "open_cases": sum(1 for row in cases if row.workflow_status in {"open", "under_investigation"}),
        "written_off": sum(1 for row in cases if row.workflow_status == "written_off"),
        "confirmed_loss": _nested_single(cases, lambda row: row.workflow_status == "written_off" and row.counts_as_confirmed_loss),
        "closed_exposure": _nested_single(cases, lambda row: row.workflow_status == "resolved" and row.amount_at_risk > ZERO),
        "settlement_count": len(settlements),
        "explanation": (
            "Potential exposure includes missing collections, missing settlements, unexplained "
            "shortfalls, excess fees, and missing bank credits. Fees, refunds, chargebacks, "
            "timing gaps, and duplicate-charge reviews are shown separately and are not added to that total."
        ),
    }


def _nested_single(cases, predicate) -> list[dict]:
    grouped = defaultdict(lambda: ZERO)
    for row in cases:
        if predicate(row):
            grouped[row.currency] += row.amount_at_risk
    return [{"key": "amount", "currency": currency, "amount": money(amount, currency)} for currency, amount in sorted(grouped.items())]


def _age_bucket(age: int) -> str:
    if age <= 7:
        return "0-7 days"
    if age <= 30:
        return "8-30 days"
    if age <= 60:
        return "31-60 days"
    return "61+ days"


def _sum(values) -> Decimal:
    total = ZERO
    currency = None
    for value in values:
        total += value
        currency = currency
    if currency is None:
        return total.quantize(Decimal("0.0001")) if total != ZERO else Decimal("0.0000")
    return total.quantize(Decimal("0.0001"))


def _nested(groups) -> list[dict]:
    rows = []
    for key, currencies in sorted(groups.items()):
        for currency, amount in sorted(currencies.items()):
            rows.append({"key": key, "currency": currency, "amount": money(amount, currency)})
    return rows


def indicative_conversion(session: Session, amount: Decimal, currency: str, quote: str = "GBP") -> dict | None:
    if currency == quote:
        return {"amount": amount, "rate": Decimal("1"), "source": "identity", "rate_date": None, "rounding_rule": "HALF_EVEN"}
    rate = session.scalar(
        select(ExchangeRate)
        .where(ExchangeRate.base_currency == currency, ExchangeRate.quote_currency == quote)
        .order_by(ExchangeRate.rate_date.desc())
    )
    if rate is None:
        return None
    converted = money(amount * rate.rate, quote, rate.rounding_rule)
    return {
        "amount": converted,
        "rate": rate.rate,
        "source": rate.source,
        "rate_date": rate.rate_date,
        "rounding_rule": rate.rounding_rule,
    }
