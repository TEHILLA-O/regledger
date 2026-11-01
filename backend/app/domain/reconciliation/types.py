"""Shared reconciliation value objects.

Match outcome and investigation workflow are separate. A record can be
`partially_matched` and still sit in workflow status `open`.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any


DEFAULT_ACTIVE_RULES = frozenset(
    {
        "trusted_reference",
        "explicit_allocation",
        "exact_amount_unique",
        "settlement_components",
        "trusted_payout_reference",
        "unique_bank_amount",
        "balance_equation",
    }
)


@dataclass(frozen=True)
class Policy:
    absolute_tolerance: Decimal = Decimal("0.01")
    weak_match_window_days: int = 5
    bank_match_window_days: int = 4
    bank_timing_window_days: int = 10
    rounding: str = "HALF_EVEN"
    as_of: date = date(2026, 4, 15)
    enable_weak_amount_match: bool = True
    enable_unique_bank_amount_match: bool = True
    active_rules: frozenset[str] = field(default_factory=lambda: DEFAULT_ACTIVE_RULES)
    severity_weights: dict[str, Decimal] = field(
        default_factory=lambda: {
            "high": Decimal("3"),
            "medium": Decimal("2"),
            "low": Decimal("1"),
        }
    )


@dataclass(frozen=True)
class InvoiceView:
    id: str
    external_id: str
    account_id: str
    currency: str
    amount: Decimal
    issue_date: date
    due_date: date
    grace_days: int
    status: str
    scenario_id: str | None = None


@dataclass(frozen=True)
class PaymentView:
    id: str
    external_id: str
    account_id: str
    currency: str
    amount: Decimal
    transaction_date: date
    invoice_reference: str | None
    status: str
    scenario_id: str | None = None


@dataclass(frozen=True)
class AllocationView:
    id: str
    payment_id: str
    invoice_id: str
    amount: Decimal
    currency: str
    source: str


@dataclass(frozen=True)
class SettlementView:
    id: str
    external_id: str
    account_id: str
    currency: str
    gross_amount: Decimal
    fee_amount: Decimal
    refund_amount: Decimal
    chargeback_amount: Decimal
    adjustment_amount: Decimal
    net_amount: Decimal
    settlement_date: date
    payout_reference: str
    status: str
    scenario_id: str | None = None


@dataclass(frozen=True)
class SettlementLineView:
    settlement_id: str
    payment_id: str | None
    component_type: str
    amount: Decimal
    currency: str


@dataclass(frozen=True)
class RefundView:
    id: str
    payment_id: str | None
    account_id: str
    currency: str
    amount: Decimal
    refund_date: date
    scenario_id: str | None = None


@dataclass(frozen=True)
class ChargebackView:
    id: str
    payment_id: str | None
    account_id: str
    currency: str
    amount: Decimal
    chargeback_date: date
    reason_code: str
    scenario_id: str | None = None


@dataclass(frozen=True)
class BankTxnView:
    id: str
    external_id: str
    account_id: str
    currency: str
    direction: str
    amount: Decimal
    value_date: date
    reference: str
    posting_status: str
    scenario_id: str | None = None


@dataclass(frozen=True)
class BalanceView:
    id: str
    account_id: str
    currency: str
    statement_date: date
    opening_balance: Decimal
    closing_balance: Decimal
    sequence_number: int
    scenario_id: str | None = None


@dataclass(frozen=True)
class FeeContractView:
    account_id: str
    currency: str
    rate: Decimal
    effective_from: date
    effective_to: date | None = None


@dataclass(frozen=True)
class AccountLink:
    merchant_account_id: str
    bank_account_id: str
    currency: str
    settlement_delay_days: int


@dataclass(frozen=True)
class Member:
    entity_type: str
    entity_id: str
    side: str
    amount: Decimal
    currency: str


@dataclass
class Match:
    stage: str
    outcome: str
    match_type: str
    rule_code: str
    confidence: str
    auto_finalised: bool
    currency: str
    expected_amount: Decimal
    actual_amount: Decimal
    difference: Decimal
    members: list[Member]
    evidence: dict[str, Any]
    explanation: str
    scenario_id: str | None = None


@dataclass
class ExceptionCase:
    case_key: str
    stage: str
    classification: str
    root_cause: str
    exposure_family: str
    counts_as_revenue_exposure: bool
    counts_as_confirmed_loss: bool
    workflow_status: str
    currency: str
    expected_amount: Decimal
    actual_amount: Decimal
    difference: Decimal
    amount_at_risk: Decimal
    severity: str
    priority_score: Decimal
    age_days: int
    explanation: str
    evidence: dict[str, Any]
    scenario_id: str | None = None
    requires_review: bool = False
    match_index: int | None = None


@dataclass
class EngineResult:
    matches: list[Match]
    cases: list[ExceptionCase]
    proposed_allocations: list[AllocationView]
