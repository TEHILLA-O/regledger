"""Inputs gathered for one reconciliation snapshot."""

from dataclasses import dataclass, field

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


@dataclass
class ReconInputs:
    invoices: list[InvoiceView] = field(default_factory=list)
    payments: list[PaymentView] = field(default_factory=list)
    allocations: list[AllocationView] = field(default_factory=list)
    settlements: list[SettlementView] = field(default_factory=list)
    settlement_lines: list[SettlementLineView] = field(default_factory=list)
    refunds: list[RefundView] = field(default_factory=list)
    chargebacks: list[ChargebackView] = field(default_factory=list)
    bank_transactions: list[BankTxnView] = field(default_factory=list)
    balances: list[BalanceView] = field(default_factory=list)
    fee_contracts: list[FeeContractView] = field(default_factory=list)
    account_links: list[AccountLink] = field(default_factory=list)
    policy: Policy = field(default_factory=Policy)
