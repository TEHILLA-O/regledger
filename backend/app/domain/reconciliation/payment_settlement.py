"""Payment-to-settlement matching.

Expected net is the captured gross less documented refunds, chargebacks,
adjustments, and the contractual fee. A fee or refund explains part of the
bridge; only the amount that remains after that bridge is revenue exposure.
"""

from datetime import timedelta
from decimal import Decimal

from app.domain.exposure import build_case
from app.domain.money import ZERO, money, percent_fee, sum_money, within_tolerance
from app.domain.reconciliation.types import (
    AccountLink,
    ChargebackView,
    ExceptionCase,
    FeeContractView,
    Match,
    Member,
    PaymentView,
    Policy,
    RefundView,
    SettlementLineView,
    SettlementView,
)

STAGE = "payment_settlement"


def reconcile_settlements(
    payments: list[PaymentView],
    settlements: list[SettlementView],
    lines: list[SettlementLineView],
    refunds: list[RefundView],
    chargebacks: list[ChargebackView],
    contracts: list[FeeContractView],
    links: list[AccountLink],
    policy: Policy,
) -> tuple[list[Match], list[ExceptionCase]]:
    if "settlement_components" not in policy.active_rules:
        return [], []
    matches: list[Match] = []
    payment_amounts = {item.id: item.amount for item in payments}
    cases: list[ExceptionCase] = []
    delay_days = {link.merchant_account_id: link.settlement_delay_days for link in links}
    captures_by_settlement: dict[str, list[str]] = {}
    settled_payments: set[str] = set()
    for line in lines:
        if line.component_type != "capture" or not line.payment_id:
            continue
        captures_by_settlement.setdefault(line.settlement_id, []).append(line.payment_id)
        settled_payments.add(line.payment_id)

    refunds_by_payment: dict[str, Decimal] = {}
    for refund in refunds:
        if refund.payment_id:
            refunds_by_payment[refund.payment_id] = refunds_by_payment.get(refund.payment_id, ZERO) + refund.amount
    chargebacks_by_payment: dict[str, Decimal] = {}
    for chargeback in chargebacks:
        if chargeback.payment_id:
            chargebacks_by_payment[chargeback.payment_id] = (
                chargebacks_by_payment.get(chargeback.payment_id, ZERO) + chargeback.amount
            )

    for settlement in sorted(settlements, key=lambda row: row.external_id):
        bridge = _bridge(settlement, captures_by_settlement.get(settlement.id, []), refunds_by_payment, chargebacks_by_payment, contracts, policy)
        outcome = "matched" if abs(bridge["commercial_gap"]) <= policy.absolute_tolerance else "outside_tolerance"
        if settlement.status in {"pending", "delayed"} and outcome != "matched":
            outcome = "pending_settlement"
        evidence = {key: _fmt(value) if isinstance(value, Decimal) else value for key, value in bridge.items() if key != "payment_ids"}
        evidence["payment_ids"] = bridge["payment_ids"]
        evidence["settlement_external_id"] = settlement.external_id
        explanation = _settlement_explanation(settlement, bridge)
        match = Match(
            stage=STAGE,
            outcome=outcome,
            match_type="one_to_many" if len(bridge["payment_ids"]) > 1 else "one_to_one",
            rule_code="settlement_components",
            confidence="exact",
            auto_finalised=True,
            currency=settlement.currency,
            expected_amount=bridge["expected_net"],
            actual_amount=bridge["actual_net"],
            difference=bridge["commercial_gap"],
            members=[
                Member("settlement", settlement.id, "right", settlement.net_amount, settlement.currency),
                *[
                    Member("payment", payment_id, "left", payment_amounts.get(payment_id, ZERO), settlement.currency)
                    for payment_id in bridge["payment_ids"]
                ],
            ],
            evidence=evidence,
            explanation=explanation,
            scenario_id=settlement.scenario_id,
        )
        match_index = len(matches)
        matches.append(match)
        _append_settlement_cases(cases, settlement, bridge, explanation, evidence, policy, match_index)

        if bridge["linked_refund_gap"] > policy.absolute_tolerance:
            cases.append(
                build_case(
                    case_key=f"ps:{settlement.id}:refund_control",
                    stage=STAGE,
                    classification="unknown_discrepancy",
                    root_cause="refund_control_break",
                    exposure_family="review",
                    currency=settlement.currency,
                    expected_amount=bridge["linked_refunds"],
                    actual_amount=bridge["refunds"],
                    difference=bridge["linked_refund_gap"],
                    amount_at_risk=bridge["linked_refund_gap"],
                    as_of=policy.as_of,
                    business_date=settlement.settlement_date,
                    explanation="Refund records linked to this settlement do not add up to the settlement refund total.",
                    evidence=evidence,
                    policy=policy,
                    scenario_id=settlement.scenario_id,
                    requires_review=True,
                    counts_as_revenue_exposure=False,
                    match_index=match_index,
                )
            )

    payments_by_id = {item.id: item for item in payments}
    for payment in sorted(payments, key=lambda row: row.external_id):
        if payment.status != "captured" or payment.id in settled_payments:
            continue
        contractual = _contractual_fee(payment.amount, payment.account_id, payment.currency, payment.transaction_date, contracts, policy)
        expected_net = money(payment.amount - contractual, payment.currency, policy.rounding)
        delay = delay_days.get(payment.account_id, 3)
        deadline = payment.transaction_date + timedelta(days=delay)
        pending = policy.as_of <= deadline
        evidence = {
            "payment_external_id": payment.external_id,
            "captured": format(money(payment.amount, payment.currency, policy.rounding), "f"),
            "contractual_fee": format(contractual, "f"),
            "expected_net": format(expected_net, "f"),
            "settlement_deadline": deadline.isoformat(),
            "reason": "No settlement capture line references this payment.",
        }
        if pending:
            explanation = (
                f"Payment {payment.external_id} is still inside the {delay}-day settlement window "
                f"(deadline {deadline}). Pending settlement is a timing difference."
            )
            outcome = "pending_settlement"
            classification = "timing_difference"
            root = "settlement_delay"
            family = "timing"
            risk = ZERO
            revenue = False
        else:
            explanation = (
                f"Payment {payment.external_id} should have settled about {expected_net} {payment.currency} "
                f"after a contractual fee of {contractual}. No settlement has arrived."
            )
            outcome = "unmatched"
            classification = "potential_exposure"
            root = "missing_settlement"
            family = "revenue_shortfall"
            risk = expected_net
            revenue = True
        match = Match(
            stage=STAGE,
            outcome=outcome,
            match_type="none",
            rule_code=root,
            confidence="exact",
            auto_finalised=True,
            currency=payment.currency,
            expected_amount=expected_net,
            actual_amount=money(ZERO, payment.currency, policy.rounding),
            difference=expected_net,
            members=[Member("payment", payment.id, "left", payment.amount, payment.currency)],
            evidence=evidence,
            explanation=explanation,
            scenario_id=payment.scenario_id,
        )
        cases.append(
            build_case(
                case_key=f"ps:{payment.id}:{root}",
                stage=STAGE,
                classification=classification,
                root_cause=root,
                exposure_family=family,
                currency=payment.currency,
                expected_amount=expected_net,
                actual_amount=ZERO,
                difference=expected_net,
                amount_at_risk=risk,
                as_of=policy.as_of,
                business_date=payment.transaction_date,
                explanation=explanation,
                evidence=evidence,
                policy=policy,
                scenario_id=payment.scenario_id,
                requires_review=not pending,
                counts_as_revenue_exposure=revenue,
                match_index=len(matches),
            )
        )
        matches.append(match)

    for chargeback in chargebacks:
        payment = payments_by_id.get(chargeback.payment_id or "")
        business_date = chargeback.chargeback_date
        explanation = (
            f"Chargeback {chargeback.id} for {money(chargeback.amount, chargeback.currency, policy.rounding)} "
            f"{chargeback.currency} ({chargeback.reason_code}) is a documented deduction. "
            "It reduces the expected settlement and is not counted as leakage, but it stays on the review list."
        )
        cases.append(
            build_case(
                case_key=f"ps:{chargeback.id}:chargeback_review",
                stage=STAGE,
                classification="legitimate_adjustment",
                root_cause="chargeback",
                exposure_family="chargeback_review",
                currency=chargeback.currency,
                expected_amount=chargeback.amount,
                actual_amount=chargeback.amount,
                difference=ZERO,
                amount_at_risk=chargeback.amount,
                as_of=policy.as_of,
                business_date=business_date,
                explanation=explanation,
                evidence={
                    "reason_code": chargeback.reason_code,
                    "payment_id": chargeback.payment_id,
                    "payment_external_id": None if payment is None else payment.external_id,
                },
                policy=policy,
                scenario_id=chargeback.scenario_id,
                requires_review=True,
                counts_as_revenue_exposure=False,
            )
        )
    return matches, cases


def _bridge(settlement, payment_ids, refunds_by_payment, chargebacks_by_payment, contracts, policy: Policy) -> dict:
    currency = settlement.currency
    gross = money(settlement.gross_amount, currency, policy.rounding)
    recorded_fee = money(settlement.fee_amount, currency, policy.rounding)
    refunds = money(settlement.refund_amount, currency, policy.rounding)
    chargebacks = money(settlement.chargeback_amount, currency, policy.rounding)
    adjustments = money(settlement.adjustment_amount, currency, policy.rounding)
    actual_net = money(settlement.net_amount, currency, policy.rounding)
    contractual = _contractual_fee(gross, settlement.account_id, currency, settlement.settlement_date, contracts, policy)
    contract_known = _contract_rate(settlement.account_id, currency, settlement.settlement_date, contracts) is not None
    if not contract_known:
        contractual = recorded_fee
    excess = money(max(ZERO, recorded_fee - contractual), currency, policy.rounding)
    expected_net = money(gross - refunds - chargebacks - adjustments - contractual, currency, policy.rounding)
    commercial_gap = money(expected_net - actual_net, currency, policy.rounding)
    attributed_excess = money(min(max(commercial_gap, ZERO), excess), currency, policy.rounding)
    unexplained = money(commercial_gap - attributed_excess, currency, policy.rounding)
    linked_refunds = sum_money(
        (refunds_by_payment.get(payment_id, ZERO) for payment_id in payment_ids),
        currency,
        policy.rounding,
    )
    linked_chargebacks = sum_money(
        (chargebacks_by_payment.get(payment_id, ZERO) for payment_id in payment_ids),
        currency,
        policy.rounding,
    )
    return {
        "gross": gross,
        "recorded_fee": recorded_fee,
        "contractual_fee": contractual,
        "excess_fee": excess,
        "refunds": refunds,
        "chargebacks": chargebacks,
        "adjustments": adjustments,
        "expected_net": expected_net,
        "actual_net": actual_net,
        "commercial_gap": commercial_gap,
        "attributed_excess": attributed_excess,
        "unexplained": unexplained,
        "linked_refunds": linked_refunds,
        "linked_chargebacks": linked_chargebacks,
        "linked_refund_gap": money(abs(linked_refunds - refunds), currency, policy.rounding),
        "payment_ids": payment_ids,
        "contract_known": contract_known,
    }


def _append_settlement_cases(cases, settlement, bridge, explanation, evidence, policy: Policy, match_index: int) -> None:
    if bridge["attributed_excess"] > policy.absolute_tolerance:
        cases.append(
            build_case(
                case_key=f"ps:{settlement.id}:excess_fee",
                stage=STAGE,
                classification="potential_exposure",
                root_cause="excess_fee",
                exposure_family="excess_deduction",
                currency=settlement.currency,
                expected_amount=bridge["contractual_fee"],
                actual_amount=bridge["recorded_fee"],
                difference=bridge["attributed_excess"],
                amount_at_risk=bridge["attributed_excess"],
                as_of=policy.as_of,
                business_date=settlement.settlement_date,
                explanation=(
                    f"Settlement {settlement.external_id} charged {bridge['recorded_fee']} {settlement.currency} "
                    f"against a contractual fee of {bridge['contractual_fee']}. "
                    f"Only the excess {bridge['attributed_excess']} is potential exposure."
                ),
                evidence=evidence,
                policy=policy,
                scenario_id=settlement.scenario_id,
                requires_review=True,
                counts_as_revenue_exposure=True,
                match_index=match_index,
            )
        )
    if bridge["unexplained"] > policy.absolute_tolerance:
        cases.append(
            build_case(
                case_key=f"ps:{settlement.id}:unexplained_shortfall",
                stage=STAGE,
                classification="potential_exposure",
                root_cause="unexplained_shortfall",
                exposure_family="revenue_shortfall",
                currency=settlement.currency,
                expected_amount=bridge["expected_net"],
                actual_amount=bridge["actual_net"],
                difference=bridge["unexplained"],
                amount_at_risk=bridge["unexplained"],
                as_of=policy.as_of,
                business_date=settlement.settlement_date,
                explanation=explanation,
                evidence=evidence,
                policy=policy,
                scenario_id=settlement.scenario_id,
                requires_review=True,
                counts_as_revenue_exposure=True,
                match_index=match_index,
            )
        )
    elif bridge["commercial_gap"] < -policy.absolute_tolerance:
        cases.append(
            build_case(
                case_key=f"ps:{settlement.id}:surplus",
                stage=STAGE,
                classification="unknown_discrepancy",
                root_cause="settlement_surplus",
                exposure_family="review",
                currency=settlement.currency,
                expected_amount=bridge["expected_net"],
                actual_amount=bridge["actual_net"],
                difference=bridge["commercial_gap"],
                amount_at_risk=abs(bridge["commercial_gap"]),
                as_of=policy.as_of,
                business_date=settlement.settlement_date,
                explanation=(
                    f"Settlement {settlement.external_id} paid more than the contractual expectation. "
                    "A surplus is not recorded as lost revenue."
                ),
                evidence=evidence,
                policy=policy,
                scenario_id=settlement.scenario_id,
                requires_review=True,
                counts_as_revenue_exposure=False,
                match_index=match_index,
            )
        )


def _settlement_explanation(settlement, bridge) -> str:
    return (
        f"Settlement {settlement.external_id}: captured {bridge['gross']}, "
        f"contractual fee {bridge['contractual_fee']} (recorded {bridge['recorded_fee']}), "
        f"refunds {bridge['refunds']}, chargebacks {bridge['chargebacks']}, "
        f"adjustments {bridge['adjustments']}. "
        f"Expected net {bridge['expected_net']}, actual net {bridge['actual_net']}, "
        f"of which excess fees {bridge['attributed_excess']} and unexplained {bridge['unexplained']}."
    )


def _contract_rate(account_id: str, currency: str, on_date, contracts: list[FeeContractView]) -> Decimal | None:
    applicable = [
        contract
        for contract in contracts
        if contract.account_id == account_id
        and contract.currency == currency
        and contract.effective_from <= on_date
        and (contract.effective_to is None or on_date <= contract.effective_to)
    ]
    if not applicable:
        return None
    applicable.sort(key=lambda contract: contract.effective_from)
    return applicable[-1].rate


def _contractual_fee(gross, account_id, currency, on_date, contracts, policy: Policy) -> Decimal:
    rate = _contract_rate(account_id, currency, on_date, contracts)
    if rate is None:
        return money(ZERO, currency, policy.rounding)
    return percent_fee(gross, rate, currency, policy.rounding)


def _fmt(value: Decimal) -> str:
    return format(value, "f")
