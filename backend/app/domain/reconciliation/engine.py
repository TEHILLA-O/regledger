"""Run every reconciliation stage on one consistent snapshot."""

from app.domain.reconciliation.balances import reconcile_balances
from app.domain.reconciliation.invoice_payment import reconcile_invoices
from app.domain.reconciliation.payment_settlement import reconcile_settlements
from app.domain.reconciliation.settlement_bank import reconcile_bank
from app.domain.reconciliation.types import EngineResult, Policy


def reconcile_all(inputs, policy: Policy | None = None) -> EngineResult:
    active = policy or inputs.policy
    invoice_matches, invoice_cases, proposed = reconcile_invoices(
        inputs.invoices,
        inputs.payments,
        inputs.allocations,
        active,
    )
    settlement_matches, settlement_cases = reconcile_settlements(
        inputs.payments,
        inputs.settlements,
        inputs.settlement_lines,
        inputs.refunds,
        inputs.chargebacks,
        inputs.fee_contracts,
        inputs.account_links,
        active,
    )
    bank_matches, bank_cases = reconcile_bank(
        inputs.settlements,
        inputs.bank_transactions,
        inputs.account_links,
        active,
    )
    balance_matches, balance_cases = reconcile_balances(
        inputs.balances,
        inputs.bank_transactions,
        active,
    )
    return EngineResult(
        matches=invoice_matches + settlement_matches + bank_matches + balance_matches,
        cases=invoice_cases + settlement_cases + bank_cases + balance_cases,
        proposed_allocations=proposed,
    )
