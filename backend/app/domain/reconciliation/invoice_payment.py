"""Invoice-to-payment matching.

Trusted links are used before amount guesses. An amount match is final only
when it is unique in both directions. Ambiguous candidates are returned for
review and do not consume the payment, so the same cash cannot be allocated
twice by a later rule.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from app.domain.exposure import build_case
from app.domain.money import ZERO, allocate_without_overflow, money, sum_money, within_tolerance
from app.domain.reconciliation.types import (
    AllocationView,
    ExceptionCase,
    InvoiceView,
    Match,
    Member,
    PaymentView,
    Policy,
)

STAGE = "invoice_payment"


def _member(entity_type: str, entity_id: str, side: str, amount: Decimal, currency: str) -> Member:
    return Member(entity_type, entity_id, side, money(amount, currency), currency)


def reconcile_invoices(
    invoices: list[InvoiceView],
    payments: list[PaymentView],
    allocations: list[AllocationView],
    policy: Policy,
) -> tuple[list[Match], list[ExceptionCase], list[AllocationView]]:
    invoice_by_id = {item.id: item for item in invoices}
    payment_by_id = {item.id: item for item in payments}
    matches: list[Match] = []
    cases: list[ExceptionCase] = []
    proposed: list[AllocationView] = []

    remaining = {
        item.id: money(item.amount, item.currency, policy.rounding)
        for item in payments
        if item.status == "captured"
    }
    duplicate_ids = _duplicate_payment_ids(payments)
    for payment_id in duplicate_ids:
        remaining[payment_id] = money(ZERO, payment_by_id[payment_id].currency, policy.rounding)

    open_amount = {}
    for invoice in invoices:
        if invoice.status == "cancelled":
            open_amount[invoice.id] = money(ZERO, invoice.currency, policy.rounding)
        else:
            open_amount[invoice.id] = money(invoice.amount, invoice.currency, policy.rounding)

    allocated_by_invoice: dict[str, list[tuple[PaymentView, Decimal, str]]] = defaultdict(list)

    explicit_rows = allocations if "explicit_allocation" in policy.active_rules else []
    for allocation in sorted(explicit_rows, key=lambda row: (row.invoice_id, row.payment_id, row.id)):
        invoice = invoice_by_id.get(allocation.invoice_id)
        payment = payment_by_id.get(allocation.payment_id)
        if invoice is None or payment is None or payment.status != "captured":
            continue
        if payment.id in duplicate_ids:
            continue
        if invoice.currency != payment.currency or invoice.currency != allocation.currency:
            _append_currency_case(cases, invoice, payment, policy, len(matches))
            continue
        take = allocate_without_overflow(
            allocation.amount,
            remaining.get(payment.id, ZERO),
            open_amount[invoice.id],
        )
        take = money(take, invoice.currency, policy.rounding)
        if take <= ZERO:
            continue
        remaining[payment.id] = money(remaining[payment.id] - take, payment.currency, policy.rounding)
        open_amount[invoice.id] = money(open_amount[invoice.id] - take, invoice.currency, policy.rounding)
        allocated_by_invoice[invoice.id].append((payment, take, allocation.source))

    referenced: dict[str, list[PaymentView]] = defaultdict(list)
    for payment in payments:
        if payment.status != "captured" or payment.id in duplicate_ids:
            continue
        if payment.invoice_reference:
            referenced[payment.invoice_reference].append(payment)

    if "trusted_reference" in policy.active_rules:
        _allocate_by_reference(invoices, referenced, remaining, open_amount, allocated_by_invoice, proposed, policy)

    # Weak matches only where one invoice and one payment point at each other.
    use_weak = policy.enable_weak_amount_match and "exact_amount_unique" in policy.active_rules
    unmatched_invoices = [] if not use_weak else [
        invoice
        for invoice in invoices
        if invoice.id not in allocated_by_invoice and invoice.status != "cancelled" and open_amount[invoice.id] > ZERO
    ]
    free_by_account: dict[tuple[str, str], list[PaymentView]] = defaultdict(list)
    if use_weak:
        for payment in payments:
            if (
                payment.status == "captured"
                and payment.id not in duplicate_ids
                and remaining.get(payment.id, ZERO) > ZERO
                and not payment.invoice_reference
            ):
                free_by_account[(payment.account_id, payment.currency)].append(payment)
    pair_candidates: dict[str, list[PaymentView]] = defaultdict(list)
    payment_hits: dict[str, list[InvoiceView]] = defaultdict(list)
    for invoice in unmatched_invoices:
        for payment in free_by_account.get((invoice.account_id, invoice.currency), []):
            if not _weak_candidate(invoice, payment, remaining[payment.id], policy):
                continue
            pair_candidates[invoice.id].append(payment)
            payment_hits[payment.id].append(invoice)

    for invoice in sorted(unmatched_invoices, key=lambda row: row.external_id):
        options = pair_candidates.get(invoice.id, [])
        if len(options) != 1:
            continue
        payment = options[0]
        if len(payment_hits[payment.id]) != 1:
            continue
        take = money(min(remaining[payment.id], open_amount[invoice.id]), invoice.currency, policy.rounding)
        remaining[payment.id] = money(remaining[payment.id] - take, payment.currency, policy.rounding)
        open_amount[invoice.id] = money(open_amount[invoice.id] - take, invoice.currency, policy.rounding)
        allocated_by_invoice[invoice.id].append((payment, take, "exact_amount"))
        proposed.append(
            AllocationView(
                id=f"engine:{payment.id}:{invoice.id}",
                payment_id=payment.id,
                invoice_id=invoice.id,
                amount=take,
                currency=invoice.currency,
                source="engine",
            )
        )
    ambiguous_invoice_ids = set()
    ambiguous_payment_ids: set[str] = set()
    for invoice in unmatched_invoices:
        if invoice.id in allocated_by_invoice:
            continue
        options = pair_candidates.get(invoice.id, [])
        if len(options) > 1 or (len(options) == 1 and len(payment_hits[options[0].id]) > 1):
            ambiguous_invoice_ids.add(invoice.id)
            ambiguous_payment_ids.update(payment.id for payment in options)
            match = Match(
                stage=STAGE,
                outcome="ambiguous",
                match_type="suggested",
                rule_code="amount_date_ambiguous",
                confidence="suggested",
                auto_finalised=False,
                currency=invoice.currency,
                expected_amount=money(invoice.amount, invoice.currency, policy.rounding),
                actual_amount=money(ZERO, invoice.currency, policy.rounding),
                difference=money(invoice.amount, invoice.currency, policy.rounding),
                members=[_member("invoice", invoice.id, "left", invoice.amount, invoice.currency)]
                + [
                    _member("payment", payment.id, "right", payment.amount, payment.currency)
                    for payment in options
                ],
                evidence={
                    "rule": "Several payments share this amount and date window. No allocation was made.",
                    "candidate_payment_ids": [payment.id for payment in options],
                    "candidate_external_ids": [payment.external_id for payment in options],
                },
                explanation=(
                    f"Invoice {invoice.external_id} has {len(options)} plausible payments "
                    "and was left for review."
                ),
                scenario_id=invoice.scenario_id,
            )
            cases.append(
                build_case(
                    case_key=f"ip:{invoice.id}:ambiguous",
                    stage=STAGE,
                    classification="unknown_discrepancy",
                    root_cause="ambiguous_match",
                    exposure_family="review",
                    currency=invoice.currency,
                    expected_amount=invoice.amount,
                    actual_amount=ZERO,
                    difference=invoice.amount,
                    amount_at_risk=invoice.amount,
                    as_of=policy.as_of,
                    business_date=invoice.due_date,
                    explanation=match.explanation,
                    evidence=match.evidence,
                    policy=policy,
                    scenario_id=invoice.scenario_id,
                    requires_review=True,
                    counts_as_revenue_exposure=False,
                    match_index=len(matches),
                )
            )
            matches.append(match)

    for invoice in sorted(invoices, key=lambda row: row.external_id):
        if invoice.id in ambiguous_invoice_ids:
            continue
        applied_rows = allocated_by_invoice.get(invoice.id, [])
        applied = sum_money((amount for _, amount, _ in applied_rows), invoice.currency, policy.rounding)
        expected = money(ZERO if invoice.status == "cancelled" else invoice.amount, invoice.currency, policy.rounding)
        if invoice.status == "cancelled" and applied <= ZERO:
            continue
        difference = money(expected - applied, invoice.currency, policy.rounding)
        if applied <= ZERO and invoice.id not in allocated_by_invoice:
            outcome = "unmatched"
            rule = "no_payment"
            match_type = "none"
            confidence = "exact"
            finalised = True
        elif within_tolerance(applied, expected, policy.absolute_tolerance):
            outcome = "matched"
            rule = _rule_from_sources(applied_rows)
            match_type = _match_type(applied_rows)
            confidence = "exact"
            finalised = True
        elif applied > expected + policy.absolute_tolerance:
            outcome = "outside_tolerance"
            rule = _rule_from_sources(applied_rows)
            match_type = _match_type(applied_rows)
            confidence = "exact"
            finalised = True
        else:
            outcome = "partially_matched"
            rule = _rule_from_sources(applied_rows)
            match_type = _match_type(applied_rows)
            confidence = "exact"
            finalised = True

        evidence = {
            "invoice_external_id": invoice.external_id,
            "invoice_amount": format(expected, "f"),
            "applied_amount": format(applied, "f"),
            "open_amount": format(difference if difference > ZERO else ZERO, "f"),
            "due_date": invoice.due_date.isoformat(),
            "grace_days": invoice.grace_days,
            "allocations": [
                {
                    "payment_id": payment.id,
                    "payment_external_id": payment.external_id,
                    "amount": format(amount, "f"),
                    "source": source,
                }
                for payment, amount, source in applied_rows
            ],
        }
        explanation = _invoice_explanation(invoice, outcome, expected, applied, difference, policy)
        match = Match(
            stage=STAGE,
            outcome=outcome,
            match_type=match_type,
            rule_code=rule,
            confidence=confidence,
            auto_finalised=finalised,
            currency=invoice.currency,
            expected_amount=expected,
            actual_amount=applied,
            difference=difference,
            members=[_member("invoice", invoice.id, "left", expected, invoice.currency)]
            + [
                _member("payment", payment.id, "right", amount, invoice.currency)
                for payment, amount, _ in applied_rows
            ],
            evidence=evidence,
            explanation=explanation,
            scenario_id=invoice.scenario_id,
        )
        if outcome != "matched":
            cases.append(_invoice_case(invoice, outcome, expected, applied, difference, evidence, policy, len(matches)))
        matches.append(match)

    for payment in sorted(payments, key=lambda row: row.external_id):
        if payment.id in duplicate_ids:
            match = Match(
                stage=STAGE,
                outcome="unmatched",
                match_type="none",
                rule_code="duplicate_payment",
                confidence="exact",
                auto_finalised=True,
                currency=payment.currency,
                expected_amount=money(ZERO, payment.currency, policy.rounding),
                actual_amount=money(payment.amount, payment.currency, policy.rounding),
                difference=money(payment.amount, payment.currency, policy.rounding),
                members=[_member("payment", payment.id, "right", payment.amount, payment.currency)],
                evidence={
                    "reason": "Another captured payment already uses this reference, amount, account, and date.",
                    "external_id": payment.external_id,
                    "invoice_reference": payment.invoice_reference,
                },
                explanation=(
                    f"Payment {payment.external_id} duplicates an earlier capture and was not allocated. "
                    "This is a possible refund liability, not missing revenue."
                ),
                scenario_id=payment.scenario_id,
            )
            cases.append(
                build_case(
                    case_key=f"ip:{payment.id}:duplicate_payment",
                    stage=STAGE,
                    classification="potential_exposure",
                    root_cause="duplicate_payment",
                    exposure_family="duplicate_or_liability",
                    currency=payment.currency,
                    expected_amount=ZERO,
                    actual_amount=payment.amount,
                    difference=payment.amount,
                    amount_at_risk=payment.amount,
                    as_of=policy.as_of,
                    business_date=payment.transaction_date,
                    explanation=match.explanation,
                    evidence=match.evidence,
                    policy=policy,
                    scenario_id=payment.scenario_id,
                    requires_review=True,
                    counts_as_revenue_exposure=False,
                    match_index=len(matches),
                )
            )
            matches.append(match)
            continue
        leftover = remaining.get(payment.id, ZERO)
        if payment.status != "captured" or leftover <= policy.absolute_tolerance:
            continue
        if payment.id in ambiguous_payment_ids:
            continue
        match = Match(
            stage=STAGE,
            outcome="unmatched",
            match_type="none",
            rule_code="unallocated_payment",
            confidence="exact",
            auto_finalised=True,
            currency=payment.currency,
            expected_amount=money(ZERO, payment.currency, policy.rounding),
            actual_amount=leftover,
            difference=leftover,
            members=[_member("payment", payment.id, "right", leftover, payment.currency)],
            evidence={
                "reason": "Captured cash has no remaining invoice to apply it to.",
                "external_id": payment.external_id,
                "original_amount": format(money(payment.amount, payment.currency, policy.rounding), "f"),
            },
            explanation=(
                f"Payment {payment.external_id} has {leftover} {payment.currency} unallocated. "
                "Unallocated cash is not treated as revenue leakage."
            ),
            scenario_id=payment.scenario_id,
        )
        cases.append(
            build_case(
                case_key=f"ip:{payment.id}:unallocated",
                stage=STAGE,
                classification="unknown_discrepancy",
                root_cause="unallocated_payment",
                exposure_family="unallocated",
                currency=payment.currency,
                expected_amount=ZERO,
                actual_amount=leftover,
                difference=leftover,
                amount_at_risk=leftover,
                as_of=policy.as_of,
                business_date=payment.transaction_date,
                explanation=match.explanation,
                evidence=match.evidence,
                policy=policy,
                scenario_id=payment.scenario_id,
                requires_review=True,
                counts_as_revenue_exposure=False,
                match_index=len(matches),
            )
        )
        matches.append(match)

    _assert_no_double_spend(payments, allocated_by_invoice, policy)
    return matches, cases, proposed


def _duplicate_payment_ids(payments: list[PaymentView]) -> set[str]:
    groups: dict[tuple, list[PaymentView]] = defaultdict(list)
    for payment in payments:
        if payment.status != "captured" or not payment.invoice_reference:
            continue
        key = (
            payment.account_id,
            payment.currency,
            payment.amount,
            payment.transaction_date,
            payment.invoice_reference,
        )
        groups[key].append(payment)
    duplicates: set[str] = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        ordered = sorted(group, key=lambda row: row.external_id)
        for extra in ordered[1:]:
            duplicates.add(extra.id)
    return duplicates


def _allocate_by_reference(invoices, referenced, remaining, open_amount, allocated_by_invoice, proposed, policy: Policy) -> None:
    for invoice in sorted(invoices, key=lambda row: row.external_id):
        if invoice.id in allocated_by_invoice or invoice.status == "cancelled":
            continue
        candidates = [
            payment
            for payment in referenced.get(invoice.external_id, [])
            if payment.account_id == invoice.account_id
            and payment.currency == invoice.currency
            and remaining.get(payment.id, ZERO) > ZERO
        ]
        candidates.sort(key=lambda row: (row.transaction_date, row.external_id))
        for payment in candidates:
            if open_amount[invoice.id] <= ZERO:
                break
            take = allocate_without_overflow(remaining[payment.id], open_amount[invoice.id])
            take = money(take, invoice.currency, policy.rounding)
            if take <= ZERO:
                continue
            remaining[payment.id] = money(remaining[payment.id] - take, payment.currency, policy.rounding)
            open_amount[invoice.id] = money(open_amount[invoice.id] - take, invoice.currency, policy.rounding)
            allocated_by_invoice[invoice.id].append((payment, take, "reference"))
            proposed.append(
                AllocationView(
                    id=f"engine:{payment.id}:{invoice.id}",
                    payment_id=payment.id,
                    invoice_id=invoice.id,
                    amount=take,
                    currency=invoice.currency,
                    source="engine",
                )
            )


def _weak_candidate(invoice: InvoiceView, payment: PaymentView, remaining: Decimal, policy: Policy) -> bool:
    if payment.account_id != invoice.account_id or payment.currency != invoice.currency:
        return False
    if not within_tolerance(remaining, invoice.amount, policy.absolute_tolerance):
        return False
    start = invoice.issue_date
    end = invoice.due_date + timedelta(days=policy.weak_match_window_days)
    return start <= payment.transaction_date <= end


def _rule_from_sources(rows: list[tuple[PaymentView, Decimal, str]]) -> str:
    sources = {source for _, _, source in rows}
    if sources <= {"explicit", "manual"}:
        return "explicit_allocation"
    if "reference" in sources:
        return "trusted_reference"
    if "exact_amount" in sources:
        return "exact_amount_unique"
    return "explicit_allocation"


def _match_type(rows: list[tuple[PaymentView, Decimal, str]]) -> str:
    if len(rows) <= 1:
        return "one_to_one"
    return "one_to_many"


def _invoice_explanation(invoice, outcome, expected, applied, difference, policy: Policy) -> str:
    if outcome == "matched":
        return f"Invoice {invoice.external_id} is covered by allocated payments ({applied} {invoice.currency})."
    if outcome == "partially_matched":
        return (
            f"Invoice {invoice.external_id} is still short by {difference} {invoice.currency}. "
            f"Expected {expected}, applied {applied}."
        )
    if invoice.status == "cancelled":
        return f"Cancelled invoice {invoice.external_id} still has {applied} {invoice.currency} applied."
    grace_end = invoice.due_date + timedelta(days=invoice.grace_days)
    if policy.as_of <= grace_end:
        return (
            f"Invoice {invoice.external_id} has no matching payment, but it is inside its grace period "
            f"(due {invoice.due_date}, grace {invoice.grace_days} days). This is timing, not a loss."
        )
    return (
        f"Invoice {invoice.external_id} for {expected} {invoice.currency} was due on {invoice.due_date} "
        "and no payment has been allocated. The shortfall is potential exposure until it is investigated."
    )


def _invoice_case(invoice, outcome, expected, applied, difference, evidence, policy: Policy, match_index: int):
    grace_end = invoice.due_date + timedelta(days=invoice.grace_days)
    open_short = difference if difference > ZERO else ZERO
    if invoice.status == "cancelled":
        classification = "unknown_discrepancy"
        family = "review"
        root = "payment_on_cancelled_invoice"
        risk = ZERO
        revenue = False
        review = True
    elif outcome == "unmatched" and policy.as_of <= grace_end:
        classification = "timing_difference"
        family = "timing"
        root = "not_yet_due"
        risk = ZERO
        revenue = False
        review = False
    elif open_short > policy.absolute_tolerance:
        classification = "potential_exposure"
        family = "revenue_shortfall"
        root = "underpayment" if applied > ZERO else "missing_payment"
        risk = open_short
        revenue = True
        review = True
    else:
        classification = "unknown_discrepancy"
        family = "review"
        root = "overpayment"
        risk = ZERO
        revenue = False
        review = True
    return build_case(
        case_key=f"ip:{invoice.id}:{root}",
        stage=STAGE,
        classification=classification,
        root_cause=root,
        exposure_family=family,
        currency=invoice.currency,
        expected_amount=expected,
        actual_amount=applied,
        difference=difference,
        amount_at_risk=risk,
        as_of=policy.as_of,
        business_date=invoice.due_date,
        explanation=_invoice_explanation(invoice, outcome, expected, applied, difference, policy),
        evidence=evidence,
        policy=policy,
        scenario_id=invoice.scenario_id,
        requires_review=review,
        counts_as_revenue_exposure=revenue,
        match_index=match_index,
    )


def _append_currency_case(cases, invoice, payment, policy: Policy, match_index: int) -> None:
    cases.append(
        build_case(
            case_key=f"ip:{invoice.id}:{payment.id}:currency",
            stage=STAGE,
            classification="unknown_discrepancy",
            root_cause="currency_mismatch",
            exposure_family="review",
            currency=invoice.currency,
            expected_amount=invoice.amount,
            actual_amount=ZERO,
            difference=invoice.amount,
            amount_at_risk=invoice.amount,
            as_of=policy.as_of,
            business_date=invoice.due_date,
            explanation=(
                f"Payment {payment.external_id} is {payment.currency} and invoice {invoice.external_id} "
                f"is {invoice.currency}. No conversion was applied."
            ),
            evidence={"payment_currency": payment.currency, "invoice_currency": invoice.currency},
            policy=policy,
            scenario_id=invoice.scenario_id,
            requires_review=True,
            counts_as_revenue_exposure=False,
            match_index=match_index,
        )
    )


def _assert_no_double_spend(payments, allocated_by_invoice, policy: Policy) -> None:
    """A payment's applied total cannot exceed the amount that was captured."""
    used: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for rows in allocated_by_invoice.values():
        for payment, amount, _source in rows:
            used[payment.id] += amount
    for payment in payments:
        applied = money(used[payment.id], payment.currency, policy.rounding)
        captured = money(payment.amount, payment.currency, policy.rounding)
        if applied > captured + policy.absolute_tolerance:
            raise RuntimeError(f"Payment {payment.external_id} was allocated more than once")
