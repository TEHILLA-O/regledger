"""The synthetic books stay internally consistent, including the named breaks."""

from datetime import date
from decimal import Decimal

from app.domain.reconciliation.engine import reconcile_all
from app.domain.reconciliation.inputs import ReconInputs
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
from app.synthetic.generator import build_dataset, integrity_errors


def _inputs(dataset):
    links = []
    for account in dataset.accounts:
        if account["settles_to_account_id"]:
            links.append(
                AccountLink(
                    account["id"],
                    account["settles_to_account_id"],
                    account["currency"],
                    account["settlement_delay_days"],
                )
            )
    return ReconInputs(
        invoices=[
            InvoiceView(
                row["id"], row["external_id"], row["account_id"], row["currency"], row["amount"],
                row["issue_date"], row["due_date"], row["grace_days"], row["status"], row["scenario_id"],
            )
            for row in dataset.invoices
        ],
        payments=[
            PaymentView(
                row["id"], row["external_id"], row["account_id"], row["currency"], row["amount"],
                row["transaction_date"], row["invoice_reference"], row["status"], row["scenario_id"],
            )
            for row in dataset.payments
        ],
        allocations=[
            AllocationView(row["id"], row["payment_id"], row["invoice_id"], row["amount"], row["currency"], row["allocation_source"])
            for row in dataset.allocations
        ],
        settlements=[
            SettlementView(
                row["id"], row["external_id"], row["account_id"], row["currency"], row["gross_amount"],
                row["fee_amount"], row["refund_amount"], row["chargeback_amount"], row["adjustment_amount"],
                row["net_amount"], row["settlement_date"], row["payout_reference"], row["status"], row["scenario_id"],
            )
            for row in dataset.settlements
        ],
        settlement_lines=[
            SettlementLineView(row["settlement_id"], row["payment_id"], row["component_type"], row["amount"], row["currency"])
            for row in dataset.settlement_lines
        ],
        refunds=[
            RefundView(row["id"], row["payment_id"], row["account_id"], row["currency"], row["amount"], row["refund_date"], row["scenario_id"])
            for row in dataset.refunds
        ],
        chargebacks=[
            ChargebackView(
                row["id"], row["payment_id"], row["account_id"], row["currency"], row["amount"],
                row["chargeback_date"], row["reason_code"], row["scenario_id"],
            )
            for row in dataset.chargebacks
        ],
        bank_transactions=[
            BankTxnView(
                row["id"], row["external_id"], row["account_id"], row["currency"], row["direction"],
                row["amount"], row["value_date"], row["reference"], row["posting_status"], row["scenario_id"],
            )
            for row in dataset.bank_transactions
        ],
        balances=[
            BalanceView(
                row["id"], row["account_id"], row["currency"], row["statement_date"],
                row["opening_balance"], row["closing_balance"], row["sequence_number"], row["scenario_id"],
            )
            for row in dataset.balances
        ],
        fee_contracts=[
            FeeContractView(row["account_id"], row["currency"], row["rate"], row["effective_from"], row["effective_to"])
            for row in dataset.fee_contracts
        ],
        account_links=links,
        policy=Policy(as_of=dataset.as_of),
    )


def test_dataset_balances_except_for_the_named_shortfall():
    dataset = build_dataset("org-1", payment_count=40, as_of=date(2026, 4, 15), seed=42)
    assert integrity_errors(dataset) == []
    assert len(dataset.payments) >= 40


def test_named_scenarios_survive_contact_with_the_clean_population():
    dataset = build_dataset("org-1", payment_count=80, as_of=date(2026, 4, 15), seed=42)
    result = reconcile_all(_inputs(dataset))
    revenue = sum((item.amount_at_risk for item in result.cases if item.counts_as_revenue_exposure), Decimal("0.00"))
    expected_revenue = sum(
        (Decimal(item["amount_at_risk"]) for item in dataset.expectations if item["counts_as_revenue_exposure"]),
        Decimal("0.00"),
    )
    assert revenue == expected_revenue
    for item in dataset.expectations:
        related = [case for case in result.cases if case.scenario_id == item["scenario_id"]]
        if item["root_cause"] == "none":
            assert not any(case.counts_as_revenue_exposure for case in related), item["scenario_id"]
            continue
        matched = [case for case in related if case.root_cause == item["root_cause"]]
        assert matched, item
        assert all(case.counts_as_confirmed_loss is False for case in matched)
        if item["counts_as_revenue_exposure"]:
            assert sum(case.amount_at_risk for case in matched) == Decimal(item["amount_at_risk"])
        else:
            assert all(case.counts_as_revenue_exposure is False for case in matched)


def test_same_seed_is_repeatable():
    first = build_dataset("org-1", payment_count=15, seed=7)
    second = build_dataset("org-1", payment_count=15, seed=7)
    assert [row["amount"] for row in first.payments] == [row["amount"] for row in second.payments]
    assert [row["id"] for row in first.payments] == [row["id"] for row in second.payments]
