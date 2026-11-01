"""Settlement-to-bank matching.

A shared payout reference is trusted. Amount-only matches are accepted only
when a single unsettled payout and a single unused credit agree on amount,
currency, bank account, and date window. Similar amounts are not enough on
their own.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from app.domain.exposure import build_case
from app.domain.money import ZERO, money, sum_money, within_tolerance
from app.domain.reconciliation.types import (
    AccountLink,
    BankTxnView,
    ExceptionCase,
    Match,
    Member,
    Policy,
    SettlementView,
)

STAGE = "settlement_bank"


def reconcile_bank(
    settlements: list[SettlementView],
    bank_transactions: list[BankTxnView],
    links: list[AccountLink],
    policy: Policy,
) -> tuple[list[Match], list[ExceptionCase]]:
    matches: list[Match] = []
    cases: list[ExceptionCase] = []
    bank_for = {link.merchant_account_id: link.bank_account_id for link in links}

    credits = [txn for txn in bank_transactions if txn.direction == "credit" and txn.posting_status == "cleared"]
    duplicate_ids = _duplicate_credit_ids(credits)
    usable = [txn for txn in credits if txn.id not in duplicate_ids]
    consumed: set[str] = set()

    for txn in credits:
        if txn.id not in duplicate_ids:
            continue
        match = Match(
            stage=STAGE,
            outcome="unmatched",
            match_type="none",
            rule_code="duplicate_bank_credit",
            confidence="exact",
            auto_finalised=True,
            currency=txn.currency,
            expected_amount=money(ZERO, txn.currency, policy.rounding),
            actual_amount=money(txn.amount, txn.currency, policy.rounding),
            difference=money(txn.amount, txn.currency, policy.rounding),
            members=[Member("bank_transaction", txn.id, "right", txn.amount, txn.currency)],
            evidence={
                "reason": "A cleared credit with the same account, reference, amount, and value date was already kept.",
                "external_id": txn.external_id,
                "reference": txn.reference,
            },
            explanation=(
                f"Bank credit {txn.external_id} looks like a duplicated statement line. "
                "It was not matched again, and it is not treated as extra revenue or as a loss."
            ),
            scenario_id=txn.scenario_id,
        )
        cases.append(
            build_case(
                case_key=f"sb:{txn.id}:duplicate_bank_credit",
                stage=STAGE,
                classification="unknown_discrepancy",
                root_cause="duplicate_bank_record",
                exposure_family="review",
                currency=txn.currency,
                expected_amount=ZERO,
                actual_amount=txn.amount,
                difference=txn.amount,
                amount_at_risk=txn.amount,
                as_of=policy.as_of,
                business_date=txn.value_date,
                explanation=match.explanation,
                evidence=match.evidence,
                policy=policy,
                scenario_id=txn.scenario_id,
                requires_review=True,
                counts_as_revenue_exposure=False,
                match_index=len(matches),
            )
        )
        matches.append(match)

    by_reference_settlement: dict[str, list[SettlementView]] = defaultdict(list)
    for settlement in settlements:
        if settlement.payout_reference and settlement.status == "settled":
            by_reference_settlement[settlement.payout_reference].append(settlement)
    by_reference_credit: dict[str, list[BankTxnView]] = defaultdict(list)
    for txn in usable:
        if txn.reference:
            by_reference_credit[txn.reference].append(txn)

    matched_settlements: set[str] = set()
    reference_groups = by_reference_settlement.items() if "trusted_payout_reference" in policy.active_rules else []
    for reference, group in sorted(reference_groups):
        credit_group = by_reference_credit.get(reference, [])
        if not credit_group:
            continue
        currency = group[0].currency
        if any(item.currency != currency for item in group) or any(item.currency != currency for item in credit_group):
            continue
        expected = sum_money((item.net_amount for item in group), currency, policy.rounding)
        actual = sum_money((item.amount for item in credit_group), currency, policy.rounding)
        if not within_tolerance(expected, actual, policy.absolute_tolerance):
            # Reference agrees but the amount does not. Keep the difference, not the whole payout.
            difference = money(expected - actual, currency, policy.rounding)
            evidence = {
                "payout_reference": reference,
                "settlement_ids": [item.external_id for item in group],
                "bank_ids": [item.external_id for item in credit_group],
                "expected_net": format(expected, "f"),
                "bank_total": format(actual, "f"),
                "rule": "trusted_payout_reference",
            }
            explanation = (
                f"Payout reference {reference} matches, but the bank total {actual} {currency} "
                f"differs from settlement net {expected} {currency} by {difference}."
            )
            match = _group_match(group, credit_group, "outside_tolerance", "trusted_payout_reference", expected, actual, difference, evidence, explanation)
            cases.append(
                build_case(
                    case_key=f"sb:{reference}:amount_variance",
                    stage=STAGE,
                    classification="potential_exposure",
                    root_cause="bank_amount_variance",
                    exposure_family="revenue_shortfall",
                    currency=currency,
                    expected_amount=expected,
                    actual_amount=actual,
                    difference=difference,
                    amount_at_risk=difference if difference > ZERO else ZERO,
                    as_of=policy.as_of,
                    business_date=min(item.settlement_date for item in group),
                    explanation=explanation,
                    evidence=evidence,
                    policy=policy,
                    scenario_id=group[0].scenario_id,
                    requires_review=True,
                    counts_as_revenue_exposure=difference > ZERO,
                    match_index=len(matches),
                )
            )
            matches.append(match)
            matched_settlements.update(item.id for item in group)
            consumed.update(item.id for item in credit_group)
            continue
        evidence = {
            "payout_reference": reference,
            "settlement_ids": [item.external_id for item in group],
            "bank_ids": [item.external_id for item in credit_group],
            "expected_net": format(expected, "f"),
            "bank_total": format(actual, "f"),
            "shape": "split" if len(credit_group) > 1 else "combined" if len(group) > 1 else "exact",
        }
        explanation = (
            f"Payout {reference} ties settlement net {expected} {currency} to bank credits of {actual} {currency} "
            f"({len(group)} settlement(s), {len(credit_group)} credit(s))."
        )
        matches.append(
            _group_match(
                group,
                credit_group,
                "matched",
                "trusted_payout_reference",
                expected,
                actual,
                money(ZERO, currency, policy.rounding),
                evidence,
                explanation,
            )
        )
        matched_settlements.update(item.id for item in group)
        consumed.update(item.id for item in credit_group)

    open_settlements = [item for item in settlements if item.id not in matched_settlements and item.status == "settled"]
    open_credits = [item for item in usable if item.id not in consumed]
    credit_hits: dict[str, list[SettlementView]] = defaultdict(list)
    settlement_hits: dict[str, list[BankTxnView]] = defaultdict(list)
    use_unique_amount = policy.enable_unique_bank_amount_match and "unique_bank_amount" in policy.active_rules
    credits_by_account: dict[tuple[str, str], list[BankTxnView]] = defaultdict(list)
    if use_unique_amount:
        for txn in open_credits:
            credits_by_account[(txn.account_id, txn.currency)].append(txn)
    if use_unique_amount:
        for settlement in open_settlements:
            bank_account = bank_for.get(settlement.account_id)
            for txn in credits_by_account.get((bank_account, settlement.currency), []):
                if not within_tolerance(txn.amount, settlement.net_amount, policy.absolute_tolerance):
                    continue
                delta = abs((txn.value_date - settlement.settlement_date).days)
                if delta > policy.bank_match_window_days:
                    continue
                credit_hits[txn.id].append(settlement)
                settlement_hits[settlement.id].append(txn)

    for settlement in sorted(open_settlements, key=lambda row: row.external_id):
        options = [] if not policy.enable_unique_bank_amount_match else settlement_hits.get(settlement.id, [])
        if len(options) == 1 and len(credit_hits[options[0].id]) == 1:
            txn = options[0]
            evidence = {
                "rule": "unique_amount_and_date",
                "settlement": settlement.external_id,
                "bank": txn.external_id,
                "date_delta_days": abs((txn.value_date - settlement.settlement_date).days),
            }
            explanation = (
                f"Settlement {settlement.external_id} matches bank credit {txn.external_id} "
                "on amount, account, and date window. The pairing was unique."
            )
            matches.append(
                _group_match(
                    [settlement],
                    [txn],
                    "matched",
                    "unique_amount_date",
                    money(settlement.net_amount, settlement.currency, policy.rounding),
                    money(txn.amount, txn.currency, policy.rounding),
                    money(ZERO, settlement.currency, policy.rounding),
                    evidence,
                    explanation,
                )
            )
            matched_settlements.add(settlement.id)
            consumed.add(txn.id)
            continue
        if len(options) > 1 or (len(options) == 1 and len(credit_hits[options[0].id]) > 1):
            evidence = {"candidate_bank_ids": [item.external_id for item in options]}
            explanation = (
                f"Settlement {settlement.external_id} has more than one bank credit with the same amount "
                "inside the date window. It was not auto-matched."
            )
            match = Match(
                stage=STAGE,
                outcome="ambiguous",
                match_type="suggested",
                rule_code="amount_date_ambiguous",
                confidence="suggested",
                auto_finalised=False,
                currency=settlement.currency,
                expected_amount=money(settlement.net_amount, settlement.currency, policy.rounding),
                actual_amount=money(ZERO, settlement.currency, policy.rounding),
                difference=money(settlement.net_amount, settlement.currency, policy.rounding),
                members=[Member("settlement", settlement.id, "left", settlement.net_amount, settlement.currency)]
                + [Member("bank_transaction", txn.id, "right", txn.amount, txn.currency) for txn in options],
                evidence=evidence,
                explanation=explanation,
                scenario_id=settlement.scenario_id,
            )
            cases.append(
                build_case(
                    case_key=f"sb:{settlement.id}:ambiguous",
                    stage=STAGE,
                    classification="unknown_discrepancy",
                    root_cause="ambiguous_bank_match",
                    exposure_family="review",
                    currency=settlement.currency,
                    expected_amount=settlement.net_amount,
                    actual_amount=ZERO,
                    difference=settlement.net_amount,
                    amount_at_risk=settlement.net_amount,
                    as_of=policy.as_of,
                    business_date=settlement.settlement_date,
                    explanation=explanation,
                    evidence=evidence,
                    policy=policy,
                    scenario_id=settlement.scenario_id,
                    requires_review=True,
                    counts_as_revenue_exposure=False,
                    match_index=len(matches),
                )
            )
            matches.append(match)
            matched_settlements.add(settlement.id)
            continue

        age = (policy.as_of - settlement.settlement_date).days
        within_timing = age <= policy.bank_timing_window_days
        net = money(settlement.net_amount, settlement.currency, policy.rounding)
        if within_timing:
            classification = "timing_difference"
            root = "bank_credit_pending"
            family = "timing"
            outcome = "pending_settlement"
            risk = ZERO
            revenue = False
            explanation = (
                f"Settlement {settlement.external_id} for {net} {settlement.currency} has no bank credit yet, "
                f"and {age} days is still inside the {policy.bank_timing_window_days}-day timing window."
            )
        else:
            classification = "potential_exposure"
            root = "missing_bank_credit"
            family = "revenue_shortfall"
            outcome = "unmatched"
            risk = net
            revenue = True
            explanation = (
                f"Settlement {settlement.external_id} for {net} {settlement.currency} dated {settlement.settlement_date} "
                "has no bank credit after the timing window. The exposure is this settlement net, "
                "not the original gross, so fees already assessed upstream are not counted again."
            )
        evidence = {
            "settlement_external_id": settlement.external_id,
            "payout_reference": settlement.payout_reference,
            "age_days": age,
            "timing_window_days": policy.bank_timing_window_days,
        }
        match = Match(
            stage=STAGE,
            outcome=outcome,
            match_type="none",
            rule_code=root,
            confidence="exact",
            auto_finalised=True,
            currency=settlement.currency,
            expected_amount=net,
            actual_amount=money(ZERO, settlement.currency, policy.rounding),
            difference=net,
            members=[Member("settlement", settlement.id, "left", net, settlement.currency)],
            evidence=evidence,
            explanation=explanation,
            scenario_id=settlement.scenario_id,
        )
        cases.append(
            build_case(
                case_key=f"sb:{settlement.id}:{root}",
                stage=STAGE,
                classification=classification,
                root_cause=root,
                exposure_family=family,
                currency=settlement.currency,
                expected_amount=net,
                actual_amount=ZERO,
                difference=net,
                amount_at_risk=risk,
                as_of=policy.as_of,
                business_date=settlement.settlement_date,
                explanation=explanation,
                evidence=evidence,
                policy=policy,
                scenario_id=settlement.scenario_id,
                requires_review=not within_timing,
                counts_as_revenue_exposure=revenue,
                match_index=len(matches),
            )
        )
        matches.append(match)

    for txn in sorted(usable, key=lambda row: row.external_id):
        if txn.id in consumed:
            continue
        explanation = (
            f"Bank credit {txn.external_id} for {money(txn.amount, txn.currency, policy.rounding)} {txn.currency} "
            f"(reference {txn.reference or 'none'}) is not tied to a settlement. "
            "Unallocated cash is not revenue leakage."
        )
        evidence = {"external_id": txn.external_id, "reference": txn.reference}
        match = Match(
            stage=STAGE,
            outcome="unmatched",
            match_type="none",
            rule_code="unallocated_bank_credit",
            confidence="exact",
            auto_finalised=True,
            currency=txn.currency,
            expected_amount=money(ZERO, txn.currency, policy.rounding),
            actual_amount=money(txn.amount, txn.currency, policy.rounding),
            difference=money(txn.amount, txn.currency, policy.rounding),
            members=[Member("bank_transaction", txn.id, "right", txn.amount, txn.currency)],
            evidence=evidence,
            explanation=explanation,
            scenario_id=txn.scenario_id,
        )
        cases.append(
            build_case(
                case_key=f"sb:{txn.id}:unallocated_bank_credit",
                stage=STAGE,
                classification="unknown_discrepancy",
                root_cause="unallocated_bank_credit",
                exposure_family="unallocated",
                currency=txn.currency,
                expected_amount=ZERO,
                actual_amount=txn.amount,
                difference=txn.amount,
                amount_at_risk=txn.amount,
                as_of=policy.as_of,
                business_date=txn.value_date,
                explanation=explanation,
                evidence=evidence,
                policy=policy,
                scenario_id=txn.scenario_id,
                requires_review=True,
                counts_as_revenue_exposure=False,
                match_index=len(matches),
            )
        )
        matches.append(match)
    return matches, cases


def _duplicate_credit_ids(credits: list[BankTxnView]) -> set[str]:
    groups: dict[tuple, list[BankTxnView]] = defaultdict(list)
    for txn in credits:
        if not txn.reference:
            continue
        groups[(txn.account_id, txn.currency, txn.amount, txn.value_date, txn.reference)].append(txn)
    duplicates: set[str] = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        ordered = sorted(group, key=lambda row: row.external_id)
        for extra in ordered[1:]:
            duplicates.add(extra.id)
    return duplicates


def _group_match(settlements, credits, outcome, rule, expected, actual, difference, evidence, explanation) -> Match:
    currency = settlements[0].currency
    if len(settlements) > 1 and len(credits) > 1:
        match_type = "many_to_many"
    elif len(credits) > 1:
        match_type = "one_to_many"
    elif len(settlements) > 1:
        match_type = "many_to_one"
    else:
        match_type = "one_to_one"
    return Match(
        stage=STAGE,
        outcome=outcome,
        match_type=match_type,
        rule_code=rule,
        confidence="exact" if rule == "trusted_payout_reference" else "high",
        auto_finalised=outcome != "ambiguous",
        currency=currency,
        expected_amount=expected,
        actual_amount=actual,
        difference=difference,
        members=[Member("settlement", item.id, "left", item.net_amount, item.currency) for item in settlements]
        + [Member("bank_transaction", item.id, "right", item.amount, item.currency) for item in credits],
        evidence=evidence,
        explanation=explanation,
        scenario_id=settlements[0].scenario_id,
    )
