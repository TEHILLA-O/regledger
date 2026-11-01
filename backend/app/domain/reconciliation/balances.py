"""Bank statement balance checks.

Expected closing balance is the opening balance plus cleared credits minus
cleared debits. A statement imbalance is a control break. It does not identify
which payment failed to arrive.
"""

from collections import defaultdict
from decimal import Decimal

from app.domain.exposure import build_case
from app.domain.money import ZERO, money, within_tolerance
from app.domain.reconciliation.types import BalanceView, BankTxnView, ExceptionCase, Match, Member, Policy

STAGE = "bank_balance"


def reconcile_balances(
    snapshots: list[BalanceView],
    bank_transactions: list[BankTxnView],
    policy: Policy,
) -> tuple[list[Match], list[ExceptionCase]]:
    if "balance_equation" not in policy.active_rules:
        return [], []
    matches: list[Match] = []
    cases: list[ExceptionCase] = []
    grouped: dict[tuple[str, str], list[BalanceView]] = defaultdict(list)
    for snapshot in snapshots:
        grouped[(snapshot.account_id, snapshot.currency)].append(snapshot)

    for (account_id, currency), rows in grouped.items():
        ordered = sorted(rows, key=lambda item: (item.statement_date, item.sequence_number))
        previous: BalanceView | None = None
        for snapshot in ordered:
            if previous is not None:
                if not within_tolerance(previous.closing_balance, snapshot.opening_balance, policy.absolute_tolerance):
                    difference = money(
                        previous.closing_balance - snapshot.opening_balance,
                        currency,
                        policy.rounding,
                    )
                    explanation = (
                        f"Closing balance on {previous.statement_date} does not roll into the opening balance "
                        f"on {snapshot.statement_date}. This is a statement continuity break, not a payment match."
                    )
                    evidence = {
                        "previous_close": format(money(previous.closing_balance, currency, policy.rounding), "f"),
                        "next_open": format(money(snapshot.opening_balance, currency, policy.rounding), "f"),
                        "does_not_prove_payment_receipt": True,
                    }
                    match = Match(
                        stage=STAGE,
                        outcome="outside_tolerance",
                        match_type="none",
                        rule_code="balance_continuity",
                        confidence="exact",
                        auto_finalised=True,
                        currency=currency,
                        expected_amount=money(previous.closing_balance, currency, policy.rounding),
                        actual_amount=money(snapshot.opening_balance, currency, policy.rounding),
                        difference=difference,
                        members=[Member("bank_balance_snapshot", snapshot.id, "left", snapshot.opening_balance, currency)],
                        evidence=evidence,
                        explanation=explanation,
                        scenario_id=snapshot.scenario_id,
                    )
                    cases.append(
                        build_case(
                            case_key=f"bal:{account_id}:{snapshot.statement_date.isoformat()}:continuity",
                            stage=STAGE,
                            classification="unknown_discrepancy",
                            root_cause="balance_continuity",
                            exposure_family="balance_variance",
                            currency=currency,
                            expected_amount=previous.closing_balance,
                            actual_amount=snapshot.opening_balance,
                            difference=difference,
                            amount_at_risk=abs(difference),
                            as_of=policy.as_of,
                            business_date=snapshot.statement_date,
                            explanation=explanation,
                            evidence=evidence,
                            policy=policy,
                            scenario_id=snapshot.scenario_id,
                            requires_review=True,
                            counts_as_revenue_exposure=False,
                            match_index=len(matches),
                        )
                    )
                    matches.append(match)

            cleared = [
                txn
                for txn in bank_transactions
                if txn.account_id == account_id
                and txn.currency == currency
                and txn.value_date == snapshot.statement_date
                and txn.posting_status == "cleared"
            ]
            credits = sum(
                (money(txn.amount, currency, policy.rounding) for txn in cleared if txn.direction == "credit"),
                ZERO,
            )
            debits = sum(
                (money(txn.amount, currency, policy.rounding) for txn in cleared if txn.direction == "debit"),
                ZERO,
            )
            credits = money(credits, currency, policy.rounding)
            debits = money(debits, currency, policy.rounding)
            expected_close = money(snapshot.opening_balance + credits - debits, currency, policy.rounding)
            recorded_close = money(snapshot.closing_balance, currency, policy.rounding)
            difference = money(recorded_close - expected_close, currency, policy.rounding)
            balanced = within_tolerance(expected_close, recorded_close, policy.absolute_tolerance)
            evidence = {
                "opening_balance": format(money(snapshot.opening_balance, currency, policy.rounding), "f"),
                "cleared_credits": format(credits, "f"),
                "cleared_debits": format(debits, "f"),
                "expected_closing_balance": format(expected_close, "f"),
                "recorded_closing_balance": format(recorded_close, "f"),
                "formula": "opening + cleared credits - cleared debits",
                "does_not_prove_payment_receipt": True,
                "cleared_transaction_ids": [txn.external_id for txn in cleared],
            }
            if balanced:
                explanation = (
                    f"Account {account_id} on {snapshot.statement_date} closes at {recorded_close} {currency}, "
                    "which matches opening plus cleared movements. "
                    "This check does not prove that any individual payment was received."
                )
                outcome = "matched"
            else:
                explanation = (
                    f"Account {account_id} on {snapshot.statement_date} records a close of {recorded_close} {currency} "
                    f"against a calculated close of {expected_close} {currency}. "
                    "The variance is a statement control break and is not allocated to a payment."
                )
                outcome = "outside_tolerance"
            match = Match(
                stage=STAGE,
                outcome=outcome,
                match_type="none",
                rule_code="balance_equation",
                confidence="exact",
                auto_finalised=True,
                currency=currency,
                expected_amount=expected_close,
                actual_amount=recorded_close,
                difference=difference,
                members=[Member("bank_balance_snapshot", snapshot.id, "left", recorded_close, currency)],
                evidence=evidence,
                explanation=explanation,
                scenario_id=snapshot.scenario_id,
            )
            if not balanced:
                cases.append(
                    build_case(
                        case_key=f"bal:{account_id}:{snapshot.statement_date.isoformat()}:equation",
                        stage=STAGE,
                        classification="unknown_discrepancy",
                        root_cause="balance_equation",
                        exposure_family="balance_variance",
                        currency=currency,
                        expected_amount=expected_close,
                        actual_amount=recorded_close,
                        difference=difference,
                        amount_at_risk=abs(difference),
                        as_of=policy.as_of,
                        business_date=snapshot.statement_date,
                        explanation=explanation,
                        evidence=evidence,
                        policy=policy,
                        scenario_id=snapshot.scenario_id,
                        requires_review=True,
                        counts_as_revenue_exposure=False,
                        match_index=len(matches),
                    )
                )
            matches.append(match)
            previous = snapshot
    return matches, cases
