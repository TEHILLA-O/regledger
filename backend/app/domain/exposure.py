"""Exposure classification helpers.

Confirmed loss is never assigned here. A missing amount is potential exposure
until a person, applying a documented rule, writes it off or confirms it.
"""

from datetime import date
from decimal import Decimal

from app.domain.money import ZERO, money, to_decimal
from app.domain.reconciliation.types import ExceptionCase, Policy


def severity_for(amount: Decimal) -> str:
    absolute = abs(amount)
    if absolute >= Decimal("1000"):
        return "high"
    if absolute >= Decimal("100"):
        return "medium"
    return "low"


def priority_score(amount: Decimal, severity: str, age_days: int, policy: Policy) -> Decimal:
    weight = policy.severity_weights.get(severity, Decimal("1"))
    # Age increases priority smoothly. A 30-day item ranks twice a new item of the same size.
    aged = Decimal(1) + (Decimal(max(age_days, 0)) / Decimal(30))
    return (abs(to_decimal(amount)) * weight * aged).quantize(Decimal("0.01"))


def build_case(
    *,
    case_key: str,
    stage: str,
    classification: str,
    root_cause: str,
    exposure_family: str,
    currency: str,
    expected_amount: Decimal,
    actual_amount: Decimal,
    difference: Decimal,
    amount_at_risk: Decimal,
    as_of: date,
    business_date: date,
    explanation: str,
    evidence: dict,
    policy: Policy,
    scenario_id: str | None = None,
    requires_review: bool = False,
    counts_as_revenue_exposure: bool | None = None,
    match_index: int | None = None,
) -> ExceptionCase:
    risk = money(amount_at_risk, currency, policy.rounding)
    if counts_as_revenue_exposure is None:
        counts_as_revenue_exposure = classification == "potential_exposure" and exposure_family in {
            "revenue_shortfall",
            "excess_deduction",
        }
    # Timing gaps, fees, refunds, and duplicate-charge reviews stay out of the
    # revenue-at-risk total even when they are large enough to investigate.
    stored_flag = bool(counts_as_revenue_exposure and risk > ZERO)
    stored_risk = risk if stored_flag else money(ZERO, currency, policy.rounding)
    age = max((as_of - business_date).days, 0)
    rank_basis = risk if risk > ZERO else abs(money(difference, currency, policy.rounding))
    level = severity_for(rank_basis)
    return ExceptionCase(
        case_key=case_key,
        stage=stage,
        classification=classification,
        root_cause=root_cause,
        exposure_family=exposure_family,
        counts_as_revenue_exposure=stored_flag,
        counts_as_confirmed_loss=False,
        workflow_status="open",
        currency=currency,
        expected_amount=money(expected_amount, currency, policy.rounding),
        actual_amount=money(actual_amount, currency, policy.rounding),
        difference=money(difference, currency, policy.rounding),
        amount_at_risk=stored_risk,
        severity=level,
        priority_score=priority_score(rank_basis, level, age, policy),
        age_days=age,
        explanation=explanation,
        evidence=evidence,
        scenario_id=scenario_id,
        requires_review=requires_review,
        match_index=match_index,
    )
