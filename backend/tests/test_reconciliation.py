"""Invoice, settlement, bank, and balance behaviour that the product promises."""

from datetime import date
from decimal import Decimal

from app.domain.reconciliation.balances import reconcile_balances
from app.domain.reconciliation.engine import reconcile_all
from app.domain.reconciliation.inputs import ReconInputs
from app.domain.reconciliation.invoice_payment import reconcile_invoices
from app.domain.reconciliation.payment_settlement import reconcile_settlements
from app.domain.reconciliation.settlement_bank import reconcile_bank
from app.domain.reconciliation.types import (
    AccountLink,
    AllocationView,
    BalanceView,
    BankTxnView,
    ChargebackView,
    FeeContractView,
    InvoiceView,
    PaymentView,
    Policy,
    RefundView,
    SettlementLineView,
    SettlementView,
)

AS_OF = date(2026, 4, 15)
POLICY = Policy(as_of=AS_OF)
ACCOUNT = "m-gbp"
BANK = "b-gbp"
RATE = Decimal("0.02")


def _invoice(invoice_id, external, amount, due, status="issued", grace=3, issue=None, scenario=None):
    return InvoiceView(
        id=invoice_id,
        external_id=external,
        account_id=ACCOUNT,
        currency="GBP",
        amount=Decimal(amount),
        issue_date=issue or date(2026, 1, 5),
        due_date=due,
        grace_days=grace,
        status=status,
        scenario_id=scenario,
    )


def _payment(payment_id, external, amount, paid_on, reference=None, scenario=None, status="captured"):
    return PaymentView(
        id=payment_id,
        external_id=external,
        account_id=ACCOUNT,
        currency="GBP",
        amount=Decimal(amount),
        transaction_date=paid_on,
        invoice_reference=reference,
        status=status,
        scenario_id=scenario,
    )


def _contract():
    return FeeContractView(ACCOUNT, "GBP", RATE, date(2025, 1, 1), None)


def _link(delay=3):
    return AccountLink(ACCOUNT, BANK, "GBP", delay)


def _case(cases, key):
    found = [item for item in cases if item.case_key == key]
    assert len(found) == 1, key
    return found[0]


def test_inactive_reference_rule_does_not_allocate():
    policy = Policy(
        as_of=AS_OF,
        active_rules=frozenset(code for code in POLICY.active_rules if code != "trusted_reference"),
    )
    invoice = _invoice("i1", "INV-1", "100.00", date(2026, 1, 20))
    payment = _payment("p1", "PAY-1", "100.00", date(2026, 1, 10), reference="INV-1")
    _matches, cases, proposed = reconcile_invoices([invoice], [payment], [], policy)
    assert proposed == []
    assert any(item.root_cause == "missing_payment" for item in cases)


def test_explicit_allocation_exact_match():
    invoice = _invoice("i1", "INV-1", "100.00", date(2026, 1, 20))
    payment = _payment("p1", "PAY-1", "100.00", date(2026, 1, 10))
    allocation = AllocationView("a1", "p1", "i1", Decimal("100.00"), "GBP", "explicit")
    matches, cases, _proposed = reconcile_invoices([invoice], [payment], [allocation], POLICY)
    assert matches[0].outcome == "matched"
    assert matches[0].rule_code == "explicit_allocation"
    assert cases == []


def test_partial_payment_is_potential_exposure_not_confirmed_loss():
    invoice = _invoice("i1", "INV-1", "200.00", date(2026, 2, 1), scenario="SCN-PARTIAL")
    payment = _payment("p1", "PAY-1", "150.00", date(2026, 1, 20), reference="INV-1")
    _matches, cases, proposed = reconcile_invoices([invoice], [payment], [], POLICY)
    item = _case(cases, "ip:i1:underpayment")
    assert item.classification == "potential_exposure"
    assert item.counts_as_confirmed_loss is False
    assert item.amount_at_risk == Decimal("50.00")
    assert item.counts_as_revenue_exposure is True
    assert proposed[0].amount == Decimal("150.00")


def test_missing_payment_inside_grace_is_timing():
    invoice = _invoice("i1", "INV-FUTURE", "300.00", date(2026, 5, 1), scenario="SCN-NOT-DUE")
    _matches, cases, _proposed = reconcile_invoices([invoice], [], [], POLICY)
    item = _case(cases, "ip:i1:not_yet_due")
    assert item.classification == "timing_difference"
    assert item.amount_at_risk == Decimal("0.00")
    assert item.counts_as_revenue_exposure is False


def test_missing_payment_after_grace_is_potential_not_loss():
    invoice = _invoice("i1", "INV-MISS", "500.00", date(2026, 2, 1))
    _matches, cases, _ = reconcile_invoices([invoice], [], [], POLICY)
    item = _case(cases, "ip:i1:missing_payment")
    assert item.classification == "potential_exposure"
    assert item.amount_at_risk == Decimal("500.00")
    assert item.counts_as_confirmed_loss is False


def test_many_payments_one_invoice_and_split_allocation():
    invoice = _invoice("i1", "INV-M", "300.00", date(2026, 2, 1))
    payments = [
        _payment("p1", "PAY-A", "100.00", date(2026, 1, 10), "INV-M"),
        _payment("p2", "PAY-B", "100.00", date(2026, 1, 11), "INV-M"),
        _payment("p3", "PAY-C", "100.00", date(2026, 1, 12), "INV-M"),
    ]
    matches, cases, proposed = reconcile_invoices([invoice], payments, [], POLICY)
    assert matches[0].outcome == "matched"
    assert matches[0].match_type == "one_to_many"
    assert cases == []
    assert sum(item.amount for item in proposed) == Decimal("300.00")

    left = _invoice("l", "INV-L", "100.00", date(2026, 2, 1))
    right = _invoice("r", "INV-R", "150.00", date(2026, 2, 1))
    shared = _payment("ps", "PAY-S", "250.00", date(2026, 1, 15))
    allocations = [
        AllocationView("a1", "ps", "l", Decimal("100.00"), "GBP", "explicit"),
        AllocationView("a2", "ps", "r", Decimal("150.00"), "GBP", "explicit"),
    ]
    matches, cases, _ = reconcile_invoices([left, right], [shared], allocations, POLICY)
    assert {item.outcome for item in matches} == {"matched"}
    assert cases == []


def test_duplicate_payment_is_not_revenue_leakage_and_is_not_allocated_twice():
    invoice = _invoice("i1", "INV-D", "60.00", date(2026, 2, 1))
    first = _payment("p1", "PAY-D1", "60.00", date(2026, 1, 10), "INV-D")
    second = _payment("p2", "PAY-D2", "60.00", date(2026, 1, 10), "INV-D")
    matches, cases, proposed = reconcile_invoices([invoice], [first, second], [], POLICY)
    invoice_match = next(item for item in matches if item.members[0].entity_id == "i1")
    assert invoice_match.outcome == "matched"
    duplicate = _case(cases, "ip:p2:duplicate_payment")
    assert duplicate.counts_as_revenue_exposure is False
    assert duplicate.amount_at_risk == Decimal("0.00")
    assert duplicate.exposure_family == "duplicate_or_liability"
    assert sum(item.amount for item in proposed) == Decimal("60.00")


def test_ambiguous_amount_match_is_not_finalised():
    invoices = [
        _invoice("i1", "INV-A", "42.42", date(2026, 2, 1)),
        _invoice("i2", "INV-B", "42.42", date(2026, 2, 1)),
    ]
    payments = [
        _payment("p1", "PAY-A", "42.42", date(2026, 1, 15)),
        _payment("p2", "PAY-B", "42.42", date(2026, 1, 16)),
    ]
    matches, cases, proposed = reconcile_invoices(invoices, payments, [], POLICY)
    assert proposed == []
    assert all(item.auto_finalised is False for item in matches)
    assert {item.outcome for item in matches} == {"ambiguous"}
    assert all(item.counts_as_revenue_exposure is False for item in cases)


def test_unique_amount_match_is_finalised():
    invoice = _invoice("i1", "INV-U", "88.00", date(2026, 2, 1))
    payment = _payment("p1", "PAY-U", "88.00", date(2026, 1, 20))
    matches, cases, proposed = reconcile_invoices([invoice], [payment], [], POLICY)
    assert matches[0].outcome == "matched"
    assert matches[0].rule_code == "exact_amount_unique"
    assert proposed[0].amount == Decimal("88.00")
    assert cases == []


def test_overpayment_remainder_is_not_a_loss():
    invoice = _invoice("i1", "INV-O", "100.00", date(2026, 2, 1))
    payment = _payment("p1", "PAY-O", "120.00", date(2026, 1, 20), "INV-O")
    matches, cases, _ = reconcile_invoices([invoice], [payment], [], POLICY)
    assert matches[0].outcome == "matched"
    extra = _case(cases, "ip:p1:unallocated")
    assert extra.counts_as_revenue_exposure is False
    assert extra.difference == Decimal("20.00")


def test_cancelled_invoice_creates_no_exposure():
    invoice = _invoice("i1", "INV-C", "80.00", date(2026, 2, 1), status="cancelled")
    _matches, cases, _ = reconcile_invoices([invoice], [], [], POLICY)
    assert cases == []


def test_settlement_bridge_does_not_treat_fees_or_refunds_as_leakage():
    payments = [
        _payment("p1", "PAY-1", "4000.00", date(2026, 3, 1)),
        _payment("p2", "PAY-2", "3000.00", date(2026, 3, 1)),
        _payment("p3", "PAY-3", "2000.00", date(2026, 3, 1)),
        _payment("p4", "PAY-4", "1000.00", date(2026, 3, 1)),
    ]
    settlement = SettlementView(
        "s1",
        "STL-SHORT",
        ACCOUNT,
        "GBP",
        Decimal("10000.00"),
        Decimal("200.00"),
        Decimal("300.00"),
        Decimal("0.00"),
        Decimal("0.00"),
        Decimal("9420.00"),
        date(2026, 3, 3),
        "STL-SHORT",
        "settled",
        "SCN-SHORT",
    )
    lines = [
        SettlementLineView("s1", payment.id, "capture", payment.amount, "GBP")
        for payment in payments
    ]
    refund = RefundView("r1", "p4", ACCOUNT, "GBP", Decimal("300.00"), date(2026, 3, 2), "SCN-SHORT")
    matches, cases = reconcile_settlements(
        payments, [settlement], lines, [refund], [], [_contract()], [_link()], POLICY
    )
    assert matches[0].expected_amount == Decimal("9500.00")
    assert matches[0].actual_amount == Decimal("9420.00")
    payment_members = [member.amount for member in matches[0].members if member.entity_type == "payment"]
    assert sorted(payment_members) == [Decimal("1000.00"), Decimal("2000.00"), Decimal("3000.00"), Decimal("4000.00")]
    shortfall = _case(cases, "ps:s1:unexplained_shortfall")
    assert shortfall.amount_at_risk == Decimal("80.00")
    assert shortfall.classification == "potential_exposure"
    assert all(item.root_cause != "legitimate_fee" for item in cases)
    assert not any(item.amount_at_risk == Decimal("200.00") for item in cases)
    assert not any(item.amount_at_risk == Decimal("300.00") for item in cases)
    exposure = sum(item.amount_at_risk for item in cases if item.counts_as_revenue_exposure)
    assert exposure == Decimal("80.00")


def test_excess_fee_counts_only_the_excess():
    payment = _payment("p1", "PAY-F", "1000.00", date(2026, 3, 1))
    settlement = SettlementView(
        "s1", "STL-FEE", ACCOUNT, "GBP",
        Decimal("1000.00"), Decimal("35.00"), Decimal("0"), Decimal("0"), Decimal("0"),
        Decimal("965.00"), date(2026, 3, 3), "STL-FEE", "settled", "SCN-EXCESS-FEE",
    )
    lines = [SettlementLineView("s1", "p1", "capture", Decimal("1000.00"), "GBP")]
    _matches, cases = reconcile_settlements(
        [payment], [settlement], lines, [], [], [_contract()], [_link()], POLICY
    )
    item = _case(cases, "ps:s1:excess_fee")
    assert item.amount_at_risk == Decimal("15.00")
    assert sum(row.amount_at_risk for row in cases) == Decimal("15.00")


def test_settlement_delay_and_overdue_missing_settlement():
    recent = _payment("p-new", "PAY-NEW", "500.00", date(2026, 4, 14))
    old = _payment("p-old", "PAY-OLD", "800.00", date(2026, 3, 1))
    _matches, cases = reconcile_settlements(
        [recent, old], [], [], [], [], [_contract()], [_link(delay=3)], POLICY
    )
    timing = _case(cases, "ps:p-new:settlement_delay")
    assert timing.classification == "timing_difference"
    assert timing.amount_at_risk == Decimal("0.00")
    missing = _case(cases, "ps:p-old:missing_settlement")
    assert missing.amount_at_risk == Decimal("784.00")


def test_chargeback_is_reviewed_and_not_added_to_revenue_exposure():
    payment = _payment("p1", "PAY-CB", "400.00", date(2026, 3, 1))
    settlement = SettlementView(
        "s1", "STL-CB", ACCOUNT, "GBP",
        Decimal("400.00"), Decimal("8.00"), Decimal("0"), Decimal("50.00"), Decimal("0"),
        Decimal("342.00"), date(2026, 3, 4), "STL-CB", "settled", "SCN-CHARGEBACK",
    )
    lines = [SettlementLineView("s1", "p1", "capture", Decimal("400.00"), "GBP")]
    chargeback = ChargebackView("cb1", "p1", ACCOUNT, "GBP", Decimal("50.00"), date(2026, 3, 4), "10.4", "SCN-CHARGEBACK")
    _matches, cases = reconcile_settlements(
        [payment], [settlement], lines, [], [chargeback], [_contract()], [_link()], POLICY
    )
    review = _case(cases, "ps:cb1:chargeback_review")
    assert review.classification == "legitimate_adjustment"
    assert review.counts_as_revenue_exposure is False
    assert review.requires_review is True
    assert sum(item.amount_at_risk for item in cases if item.counts_as_revenue_exposure) == Decimal("0.00")


def _settlement(settlement_id, external, net, paid_on, reference, gross=None):
    gross_amount = Decimal(gross) if gross is not None else Decimal(net)
    fee = Decimal("0.00") if gross is None else Decimal(gross) - Decimal(net)
    return SettlementView(
        settlement_id, external, ACCOUNT, "GBP",
        gross_amount, fee, Decimal("0"), Decimal("0"), Decimal("0"),
        Decimal(net), paid_on, reference, "settled", external,
    )


def _credit(txn_id, external, amount, paid_on, reference):
    return BankTxnView(
        txn_id, external, BANK, "GBP", "credit", Decimal(amount), paid_on, reference, "cleared", external
    )


def test_split_and_combined_payouts_match_on_reference():
    split = _settlement("s1", "STL-SPLIT", "980.00", date(2026, 3, 5), "STL-SPLIT", gross="1000.00")
    credits = [
        _credit("b1", "BNK-1", "500.00", date(2026, 3, 6), "STL-SPLIT"),
        _credit("b2", "BNK-2", "480.00", date(2026, 3, 6), "STL-SPLIT"),
    ]
    matches, cases = reconcile_bank([split], credits, [_link()], POLICY)
    assert matches[0].outcome == "matched"
    assert matches[0].match_type == "one_to_many"
    assert cases == []

    first = _settlement("a", "STL-A", "200.00", date(2026, 3, 5), "BATCH-7")
    second = _settlement("b", "STL-B", "300.00", date(2026, 3, 5), "BATCH-7")
    combined = [_credit("c", "BNK-C", "500.00", date(2026, 3, 6), "BATCH-7")]
    matches, cases = reconcile_bank([first, second], combined, [_link()], POLICY)
    assert matches[0].outcome == "matched"
    assert matches[0].match_type == "many_to_one"
    assert cases == []


def test_missing_bank_credit_is_net_only_and_duplicate_is_not_reused():
    settlement = _settlement("s1", "STL-NOBANK", "150.00", date(2026, 3, 1), "STL-NOBANK")
    _matches, cases = reconcile_bank([settlement], [], [_link()], POLICY)
    missing = _case(cases, "sb:s1:missing_bank_credit")
    assert missing.amount_at_risk == Decimal("150.00")
    assert missing.counts_as_confirmed_loss is False

    kept = _credit("b1", "BNK-A", "150.00", date(2026, 3, 2), "STL-DUP")
    shadow = _credit("b2", "BNK-B", "150.00", date(2026, 3, 2), "STL-DUP")
    paired = _settlement("s2", "STL-DUP", "150.00", date(2026, 3, 1), "STL-DUP")
    matches, cases = reconcile_bank([paired], [kept, shadow], [_link()], POLICY)
    assert any(item.outcome == "matched" for item in matches)
    duplicate = _case(cases, "sb:b2:duplicate_bank_credit")
    assert duplicate.counts_as_revenue_exposure is False
    # The duplicate line must not create a second missing-bank or a second match.
    assert len([item for item in matches if item.outcome == "matched"]) == 1


def test_late_reference_still_matches_and_unallocated_credit_is_not_loss():
    settlement = _settlement("s1", "STL-LATE", "90.00", date(2026, 3, 1), "STL-LATE")
    credit = _credit("b1", "BNK-LATE", "90.00", date(2026, 3, 20), "STL-LATE")
    matches, cases = reconcile_bank([settlement], [credit], [_link()], POLICY)
    assert matches[0].outcome == "matched"
    assert cases == []

    orphan = _credit("b9", "BNK-ORPHAN", "75.00", date(2026, 3, 8), "UNKNOWN-CREDIT")
    _matches, cases = reconcile_bank([], [orphan], [_link()], POLICY)
    item = _case(cases, "sb:b9:unallocated_bank_credit")
    assert item.counts_as_revenue_exposure is False


def test_balance_equation_and_the_limit_of_what_it_proves():
    snapshot = BalanceView(
        "bal-1", BANK, "GBP", date(2026, 3, 31), Decimal("1000.00"), Decimal("1250.00"), 1, "SCN-BAL-GAP"
    )
    movements = [
        _credit("c", "BNK-C", "500.00", date(2026, 3, 31), "X"),
        BankTxnView("d", "BNK-D", BANK, "GBP", "debit", Decimal("200.00"), date(2026, 3, 31), "Y", "cleared", "SCN-BAL-GAP"),
    ]
    matches, cases = reconcile_balances([snapshot], movements, POLICY)
    item = _case(cases, "bal:b-gbp:2026-03-31:equation")
    assert item.difference == Decimal("-50.00")
    assert item.counts_as_revenue_exposure is False
    assert matches[0].evidence["does_not_prove_payment_receipt"] is True
    assert "payment" not in item.root_cause


def test_full_engine_does_not_double_count_shortfall_and_bank_net():
    """The worked example: 80 unexplained at settlement, and the 9,420 does arrive at the bank."""
    payments = [
        _payment("p1", "PAY-1", "4000.00", date(2026, 3, 1)),
        _payment("p2", "PAY-2", "3000.00", date(2026, 3, 1)),
        _payment("p3", "PAY-3", "2000.00", date(2026, 3, 1)),
        _payment("p4", "PAY-4", "1000.00", date(2026, 3, 1)),
    ]
    invoices = [
        _invoice(f"i{index}", f"INV-{index}", payment.amount, date(2026, 3, 10))
        for index, payment in enumerate(payments, start=1)
    ]
    allocations = [
        AllocationView(f"a{index}", payment.id, invoice.id, payment.amount, "GBP", "explicit")
        for index, (payment, invoice) in enumerate(zip(payments, invoices), start=1)
    ]
    settlement = SettlementView(
        "s1", "STL-SHORT", ACCOUNT, "GBP",
        Decimal("10000"), Decimal("200"), Decimal("300"), Decimal("0"), Decimal("0"),
        Decimal("9420"), date(2026, 3, 3), "STL-SHORT", "settled", "SCN-SHORT",
    )
    lines = [SettlementLineView("s1", payment.id, "capture", payment.amount, "GBP") for payment in payments]
    refund = RefundView("r1", "p4", ACCOUNT, "GBP", Decimal("300"), date(2026, 3, 2))
    bank = _credit("b1", "BNK-SHORT", "9420.00", date(2026, 3, 4), "STL-SHORT")
    result = reconcile_all(
        ReconInputs(
            invoices=invoices,
            payments=payments,
            allocations=allocations,
            settlements=[settlement],
            settlement_lines=lines,
            refunds=[refund],
            bank_transactions=[bank],
            fee_contracts=[_contract()],
            account_links=[_link()],
            policy=POLICY,
        )
    )
    revenue = sum(item.amount_at_risk for item in result.cases if item.counts_as_revenue_exposure)
    assert revenue == Decimal("80.00")
    assert _case(result.cases, "ps:s1:unexplained_shortfall").amount_at_risk == Decimal("80.00")
    assert not any(item.root_cause == "missing_bank_credit" for item in result.cases)


def test_repeated_engine_calls_are_identical():
    invoice = _invoice("i1", "INV-1", "100.00", date(2026, 2, 1))
    payment = _payment("p1", "PAY-1", "100.00", date(2026, 1, 20), "INV-1")
    first, cases_a, proposed_a = reconcile_invoices([invoice], [payment], [], POLICY)
    second, cases_b, proposed_b = reconcile_invoices([invoice], [payment], [], POLICY)
    assert [(item.outcome, item.difference, item.rule_code) for item in first] == [
        (item.outcome, item.difference, item.rule_code) for item in second
    ]
    assert [(item.case_key, item.amount_at_risk) for item in cases_a] == [
        (item.case_key, item.amount_at_risk) for item in cases_b
    ]
    assert [(item.payment_id, item.amount) for item in proposed_a] == [
        (item.payment_id, item.amount) for item in proposed_b
    ]
