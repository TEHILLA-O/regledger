"""Load a snapshot, run the engine, and persist a reconciliation.

A run is marked succeeded only after matches and cases have been written.
Repeating the same snapshot returns the existing run unless force is set.
Engine-created allocations are replaced; explicit and manual allocations stay.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.domain.reconciliation.engine import reconcile_all
from app.domain.reconciliation.inputs import ReconInputs
from app.domain.reconciliation.types import DEFAULT_ACTIVE_RULES
from app.domain.reconciliation.types import (
    AccountLink,
    AllocationView,
    BalanceView,
    BankTxnView,
    ChargebackView,
    ExceptionCase,
    FeeContractView,
    InvoiceView,
    Match,
    PaymentView,
    Policy,
    RefundView,
    SettlementLineView,
    SettlementView,
)
from app.models.financial import (
    BankBalanceSnapshot,
    BankTransaction,
    Chargeback,
    FeeContract,
    FinancialAccount,
    Invoice,
    Payment,
    PaymentAllocation,
    Refund,
    Settlement,
    SettlementLine,
)
from app.models.mixins import new_id
from app.models.operations import AppSetting
from app.models.reconciliation import (
    ReconciliationRule,
    ExceptionEvidence,
    ExceptionStatusHistory,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchMember,
    ReconciliationRun,
)
from app.services.audit_service import record_audit

HUMAN_STATUSES = {"under_investigation", "resolved", "written_off"}


def _chunked_ids(ids: list[str], size: int = 500):
    for start in range(0, len(ids), size):
        yield ids[start:start + size]


def _scalars_in(session: Session, model, column, ids: list[str]):
    rows = []
    for chunk in _chunked_ids(ids):
        rows.extend(session.scalars(select(model).where(column.in_(chunk))).all())
    return rows


RULE_CATALOGUE = (
    ("trusted_reference", "Trusted external reference", "invoice_payment", 10),
    ("explicit_allocation", "Explicit allocation", "invoice_payment", 20),
    ("exact_amount_unique", "Unique amount and date", "invoice_payment", 40),
    ("settlement_components", "Settlement component bridge", "payment_settlement", 10),
    ("trusted_payout_reference", "Payout reference", "settlement_bank", 10),
    ("unique_bank_amount", "Unique bank amount and date", "settlement_bank", 40),
    ("balance_equation", "Statement balance equation", "bank_balance", 10),
)


def ensure_rule_catalogue(session: Session, organisation_id: str) -> None:
    existing = set(
        session.scalars(select(ReconciliationRule.code).where(ReconciliationRule.organisation_id == organisation_id)).all()
    )
    for code, name, stage, priority in RULE_CATALOGUE:
        if code in existing:
            continue
        session.add(
            ReconciliationRule(
                organisation_id=organisation_id,
                code=code,
                name=name,
                stage=stage,
                priority=priority,
                parameters={},
                is_active=True,
            )
        )
    session.flush()


def load_policy(session: Session, organisation_id: str, as_of: date) -> Policy:
    ensure_rule_catalogue(session, organisation_id)
    setting = session.scalar(
        select(AppSetting).where(AppSetting.organisation_id == organisation_id, AppSetting.key == "tolerance")
    )
    value = setting.value if setting else {}
    rules = session.scalars(select(ReconciliationRule).where(ReconciliationRule.organisation_id == organisation_id)).all()
    known = {row.code: row.is_active for row in rules}
    active = frozenset(code for code in DEFAULT_ACTIVE_RULES if known.get(code, True))
    return Policy(
        absolute_tolerance=Decimal(str(value.get("absolute_tolerance", "0.01"))),
        weak_match_window_days=int(value.get("weak_match_window_days", 5)),
        bank_match_window_days=int(value.get("bank_match_window_days", 4)),
        bank_timing_window_days=int(value.get("bank_timing_window_days", 10)),
        rounding=str(value.get("rounding", "HALF_EVEN")),
        as_of=as_of,
        enable_weak_amount_match=bool(value.get("enable_weak_amount_match", True)) and "exact_amount_unique" in active,
        enable_unique_bank_amount_match=bool(value.get("enable_unique_bank_amount_match", True)) and "unique_bank_amount" in active,
        active_rules=active,
    )


def load_inputs(session: Session, organisation_id: str, period_start: date, period_end: date, policy: Policy) -> ReconInputs:
    invoices = session.scalars(
        select(Invoice).where(
            Invoice.organisation_id == organisation_id,
            Invoice.issue_date >= period_start,
            Invoice.issue_date <= period_end,
        )
    ).all()
    payments = session.scalars(
        select(Payment).where(
            Payment.organisation_id == organisation_id,
            Payment.transaction_date >= period_start,
            Payment.transaction_date <= period_end,
        )
    ).all()
    payment_ids = [row.id for row in payments]
    allocations = []
    if payment_ids:
        for chunk in _chunked_ids(payment_ids):
            allocations.extend(
                session.scalars(
                    select(PaymentAllocation).where(
                        PaymentAllocation.payment_id.in_(chunk),
                        PaymentAllocation.allocation_source.in_(("explicit", "manual")),
                    )
                ).all()
            )
    settlements = session.scalars(
        select(Settlement).where(
            Settlement.organisation_id == organisation_id,
            Settlement.settlement_date >= period_start,
            Settlement.settlement_date <= period_end,
        )
    ).all()
    settlement_ids = [row.id for row in settlements]
    lines = _scalars_in(session, SettlementLine, SettlementLine.settlement_id, settlement_ids)
    refunds = _scalars_in(session, Refund, Refund.payment_id, payment_ids)
    chargebacks = _scalars_in(session, Chargeback, Chargeback.payment_id, payment_ids)
    bank_rows = session.scalars(
        select(BankTransaction).where(
            BankTransaction.organisation_id == organisation_id,
            BankTransaction.value_date >= period_start,
            BankTransaction.value_date <= period_end,
        )
    ).all()
    accounts = session.scalars(select(FinancialAccount).where(FinancialAccount.organisation_id == organisation_id)).all()
    account_ids = [row.id for row in accounts]
    balances = []
    contracts = []
    for chunk in _chunked_ids(account_ids):
        balances.extend(
            session.scalars(
                select(BankBalanceSnapshot).where(
                    BankBalanceSnapshot.account_id.in_(chunk),
                    BankBalanceSnapshot.statement_date >= period_start,
                    BankBalanceSnapshot.statement_date <= period_end,
                )
            ).all()
        )
        contracts.extend(session.scalars(select(FeeContract).where(FeeContract.account_id.in_(chunk))).all())
    links = [
        AccountLink(row.id, row.settles_to_account_id, row.currency, row.settlement_delay_days)
        for row in accounts
        if row.settles_to_account_id
    ]
    return ReconInputs(
        invoices=[
            InvoiceView(
                row.id, row.external_id, row.account_id, row.currency, row.amount,
                row.issue_date, row.due_date, row.grace_days, row.status, row.scenario_id,
            )
            for row in invoices
        ],
        payments=[
            PaymentView(
                row.id, row.external_id, row.account_id, row.currency, row.amount,
                row.transaction_date, row.invoice_reference, row.status, row.scenario_id,
            )
            for row in payments
        ],
        allocations=[
            AllocationView(row.id, row.payment_id, row.invoice_id, row.amount, row.currency, row.allocation_source)
            for row in allocations
        ],
        settlements=[
            SettlementView(
                row.id, row.external_id, row.account_id, row.currency, row.gross_amount, row.fee_amount,
                row.refund_amount, row.chargeback_amount, row.adjustment_amount, row.net_amount,
                row.settlement_date, row.payout_reference, row.status, row.scenario_id,
            )
            for row in settlements
        ],
        settlement_lines=[
            SettlementLineView(row.settlement_id, row.payment_id, row.component_type, row.amount, row.currency)
            for row in lines
        ],
        refunds=[
            RefundView(row.id, row.payment_id, row.account_id, row.currency, row.amount, row.refund_date, row.scenario_id)
            for row in refunds
        ],
        chargebacks=[
            ChargebackView(
                row.id, row.payment_id, row.account_id, row.currency, row.amount,
                row.chargeback_date, row.reason_code, row.scenario_id,
            )
            for row in chargebacks
        ],
        bank_transactions=[
            BankTxnView(
                row.id, row.external_id, row.account_id, row.currency, row.direction, row.amount,
                row.value_date, row.reference, row.posting_status, row.scenario_id,
            )
            for row in bank_rows
        ],
        balances=[
            BalanceView(
                row.id, row.account_id, row.currency, row.statement_date,
                row.opening_balance, row.closing_balance, row.sequence_number, row.scenario_id,
            )
            for row in balances
        ],
        fee_contracts=[
            FeeContractView(row.account_id, row.currency, row.rate, row.effective_from, row.effective_to)
            for row in contracts
        ],
        account_links=links,
        policy=policy,
    )


def snapshot_hash(inputs: ReconInputs) -> str:
    digest = hashlib.sha256()

    def add(prefix: str, values: list[str]) -> None:
        digest.update(prefix.encode())
        for value in values:
            digest.update(b"\n")
            digest.update(value.encode())

    add("policy", [json.dumps({
        "tolerance": str(inputs.policy.absolute_tolerance),
        "weak": inputs.policy.weak_match_window_days,
        "bank": inputs.policy.bank_match_window_days,
        "timing": inputs.policy.bank_timing_window_days,
        "rounding": inputs.policy.rounding,
        "as_of": inputs.policy.as_of.isoformat(),
        "weak_amount": inputs.policy.enable_weak_amount_match,
        "bank_amount": inputs.policy.enable_unique_bank_amount_match,
        "rules": sorted(inputs.policy.active_rules),
    }, sort_keys=True)])
    add("invoices", sorted(f"{row.id}|{row.amount}|{row.status}|{row.due_date}|{row.currency}" for row in inputs.invoices))
    add("payments", sorted(f"{row.id}|{row.amount}|{row.status}|{row.transaction_date}|{row.invoice_reference}|{row.currency}" for row in inputs.payments))
    add("allocations", sorted(f"{row.payment_id}|{row.invoice_id}|{row.amount}|{row.source}" for row in inputs.allocations))
    add("settlements", sorted(
        f"{row.id}|{row.gross_amount}|{row.fee_amount}|{row.refund_amount}|{row.chargeback_amount}|{row.adjustment_amount}|{row.net_amount}|{row.payout_reference}|{row.status}"
        for row in inputs.settlements
    ))
    add("lines", sorted(f"{row.settlement_id}|{row.payment_id}|{row.component_type}|{row.amount}" for row in inputs.settlement_lines))
    add("bank", sorted(f"{row.id}|{row.amount}|{row.direction}|{row.value_date}|{row.reference}|{row.posting_status}" for row in inputs.bank_transactions))
    add("balances", sorted(f"{row.id}|{row.opening_balance}|{row.closing_balance}|{row.statement_date}" for row in inputs.balances))
    add("contracts", sorted(f"{row.account_id}|{row.currency}|{row.rate}|{row.effective_from}" for row in inputs.fee_contracts))
    return digest.hexdigest()


def run_reconciliation(
    session: Session,
    *,
    organisation_id: str,
    actor_id: str | None,
    period_start: date,
    period_end: date,
    as_of: date,
    force: bool = False,
    request_id: str | None = None,
) -> ReconciliationRun:
    if period_end < period_start:
        raise ValueError("period_end cannot be before period_start")
    policy = load_policy(session, organisation_id, as_of)
    inputs = load_inputs(session, organisation_id, period_start, period_end, policy)
    digest = snapshot_hash(inputs)
    if not force:
        existing = session.scalar(
            select(ReconciliationRun).where(
                ReconciliationRun.organisation_id == organisation_id,
                ReconciliationRun.input_snapshot_hash == digest,
                ReconciliationRun.status == "succeeded",
            )
        )
        if existing is not None:
            return existing

    started = time.perf_counter()
    run = ReconciliationRun(
        organisation_id=organisation_id,
        stage="all",
        status="running",
        period_start=period_start,
        period_end=period_end,
        input_snapshot_hash=digest,
        rules_hash=digest[:16],
        triggered_by=actor_id,
        started_at=datetime.now(timezone.utc),
        idempotency_key=None if force else digest,
    )
    session.add(run)
    session.flush()
    try:
        for chunk in _chunked_ids([row.id for row in inputs.payments]):
            session.execute(
                delete(PaymentAllocation).where(
                    PaymentAllocation.allocation_source == "engine",
                    PaymentAllocation.payment_id.in_(chunk),
                )
            )
        result = reconcile_all(inputs, policy)
        match_ids = _persist_matches(session, run.id, result.matches)
        seen_keys: set[str] = set()
        for case in result.cases:
            match_id = None
            if case.match_index is not None and case.match_index < len(match_ids):
                match_id = match_ids[case.match_index]
            _upsert_case(session, organisation_id, run.id, case, match_id)
            seen_keys.add(case.case_key)
        _retire_stale_cases(session, organisation_id, seen_keys, actor_id)
        allocation_rows = [
            {
                "id": new_id(),
                "payment_id": allocation.payment_id,
                "invoice_id": allocation.invoice_id,
                "amount": allocation.amount,
                "currency": allocation.currency,
                "allocation_source": "engine",
                "reconciliation_run_id": run.id,
                "created_at": datetime.now(timezone.utc),
            }
            for allocation in result.proposed_allocations
        ]
        for chunk in _chunked_ids(allocation_rows, 1000):
            session.execute(insert(PaymentAllocation), chunk)
        run.matched_count = sum(1 for item in result.matches if item.outcome == "matched")
        run.partial_count = sum(1 for item in result.matches if item.outcome == "partially_matched")
        run.unmatched_count = sum(1 for item in result.matches if item.outcome == "unmatched")
        run.ambiguous_count = sum(1 for item in result.matches if item.outcome == "ambiguous")
        run.exception_count = len(result.cases)
        run.duration_ms = int((time.perf_counter() - started) * 1000)
        run.status = "succeeded"
        run.finished_at = datetime.now(timezone.utc)
        record_audit(
            session,
            organisation_id=organisation_id,
            actor_id=actor_id,
            action="reconciliation.completed",
            entity_type="reconciliation_run",
            entity_id=run.id,
            summary={
                "matched": run.matched_count,
                "partial": run.partial_count,
                "unmatched": run.unmatched_count,
                "ambiguous": run.ambiguous_count,
                "exceptions": run.exception_count,
                "duration_ms": run.duration_ms,
                "snapshot_hash": digest,
            },
            request_id=request_id,
        )
        session.commit()
    except Exception as exc:
        session.rollback()
        failed = session.get(ReconciliationRun, run.id)
        if failed is None:
            failed = ReconciliationRun(
                id=run.id,
                organisation_id=organisation_id,
                stage="all",
                status="failed",
                period_start=period_start,
                period_end=period_end,
                input_snapshot_hash=digest,
                rules_hash=digest[:16],
                triggered_by=actor_id,
                error_message=str(exc),
                started_at=run.started_at,
                finished_at=datetime.now(timezone.utc),
            )
            session.add(failed)
        else:
            failed.status = "failed"
            failed.error_message = str(exc)
            failed.finished_at = datetime.now(timezone.utc)
        session.commit()
        raise
    session.refresh(run)
    return run


def _persist_matches(session: Session, run_id: str, matches: list[Match]) -> list[str]:
    """Insert matches in batches. One flush per row dominated a 10,000-payment run."""
    match_rows = []
    member_rows = []
    ids: list[str] = []
    for match in matches:
        match_id = new_id()
        ids.append(match_id)
        match_rows.append(
            {
                "id": match_id,
                "run_id": run_id,
                "stage": match.stage,
                "outcome": match.outcome,
                "match_type": match.match_type,
                "rule_code": match.rule_code,
                "confidence": match.confidence,
                "auto_finalised": match.auto_finalised,
                "currency": match.currency,
                "expected_amount": match.expected_amount,
                "actual_amount": match.actual_amount,
                "difference": match.difference,
                "evidence": _json_safe(match.evidence),
                "explanation": match.explanation,
                "scenario_id": match.scenario_id,
            }
        )
        seen: set[tuple[str, str]] = set()
        for member in match.members:
            key = (member.entity_type, member.entity_id)
            if key in seen:
                continue
            seen.add(key)
            member_rows.append(
                {
                    "id": new_id(),
                    "match_id": match_id,
                    "entity_type": member.entity_type,
                    "entity_id": member.entity_id,
                    "side": member.side,
                    "amount": member.amount,
                    "currency": member.currency,
                }
            )
    for chunk in _chunked_ids(match_rows, 1000):
        session.execute(insert(ReconciliationMatch), chunk)
    for chunk in _chunked_ids(member_rows, 1000):
        session.execute(insert(ReconciliationMatchMember), chunk)
    return ids


def _upsert_case(session: Session, organisation_id: str, run_id: str, case: ExceptionCase, match_id: str | None) -> None:
    existing = session.scalar(
        select(ReconciliationException).where(
            ReconciliationException.organisation_id == organisation_id,
            ReconciliationException.case_key == case.case_key,
        )
    )
    if existing is None:
        row = ReconciliationException(
            organisation_id=organisation_id,
            run_id=run_id,
            match_id=match_id,
            stage=case.stage,
            case_key=case.case_key,
            classification=case.classification,
            root_cause=case.root_cause,
            exposure_family=case.exposure_family,
            match_outcome="",
            workflow_status="open",
            currency=case.currency,
            expected_amount=case.expected_amount,
            actual_amount=case.actual_amount,
            difference=case.difference,
            amount_at_risk=case.amount_at_risk,
            counts_as_revenue_exposure=case.counts_as_revenue_exposure,
            counts_as_confirmed_loss=False,
            severity=case.severity,
            priority_score=case.priority_score,
            age_days=case.age_days,
            explanation=case.explanation,
            evidence=_json_safe(case.evidence),
            scenario_id=case.scenario_id,
            requires_review=case.requires_review,
            is_current=True,
        )
        session.add(row)
        session.flush()
        session.add(ExceptionEvidence(exception_id=row.id, evidence_type="engine", payload=_json_safe(case.evidence)))
        session.add(ExceptionStatusHistory(exception_id=row.id, from_status=None, to_status="open", reason="Opened by reconciliation"))
        return

    existing.run_id = run_id
    existing.match_id = match_id
    existing.is_current = True
    existing.expected_amount = case.expected_amount
    existing.actual_amount = case.actual_amount
    existing.difference = case.difference
    existing.explanation = case.explanation
    existing.evidence = _json_safe(case.evidence)
    existing.age_days = case.age_days
    existing.priority_score = case.priority_score
    existing.severity = case.severity
    existing.updated_at = datetime.now(timezone.utc)
    if existing.workflow_status == "written_off":
        return
    if existing.human_touched and existing.workflow_status in HUMAN_STATUSES:
        return
    existing.classification = case.classification
    existing.root_cause = case.root_cause
    existing.exposure_family = case.exposure_family
    existing.amount_at_risk = case.amount_at_risk
    existing.counts_as_revenue_exposure = case.counts_as_revenue_exposure
    existing.requires_review = case.requires_review
    existing.currency = case.currency
    session.add(ExceptionEvidence(exception_id=existing.id, evidence_type="engine", payload=_json_safe(case.evidence)))


def _retire_stale_cases(session: Session, organisation_id: str, seen_keys: set[str], actor_id: str | None) -> None:
    current = session.scalars(
        select(ReconciliationException).where(
            ReconciliationException.organisation_id == organisation_id,
            ReconciliationException.is_current.is_(True),
        )
    ).all()
    for row in current:
        if row.case_key in seen_keys:
            continue
        if row.human_touched or row.workflow_status in HUMAN_STATUSES:
            continue
        previous = row.workflow_status
        row.workflow_status = "resolved"
        row.is_current = False
        row.resolution_reason = "Cleared on rerun because the discrepancy was not reproduced."
        row.updated_at = datetime.now(timezone.utc)
        session.add(
            ExceptionStatusHistory(
                exception_id=row.id,
                from_status=previous,
                to_status="resolved",
                actor_id=actor_id,
                reason=row.resolution_reason,
            )
        )


def _json_safe(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value
