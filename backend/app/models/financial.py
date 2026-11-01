"""Canonical financial entities.

Amounts use MoneyAmount so every read returns Decimal. External IDs are unique
per account, which is what makes re-ingestion idempotent.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, MoneyAmount, RateAmount
from app.models.mixins import IdMixin, TimestampMixin, utcnow


class FinancialAccount(IdMixin, TimestampMixin, Base):
    __tablename__ = "financial_accounts"
    __table_args__ = (UniqueConstraint("organisation_id", "code", name="uq_account_code"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    account_type: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    external_ref: Mapped[str | None] = mapped_column(String(120))
    settles_to_account_id: Mapped[str | None] = mapped_column(ForeignKey("financial_accounts.id"))
    grace_days: Mapped[int] = mapped_column(Integer, default=3)
    settlement_delay_days: Mapped[int] = mapped_column(Integer, default=3)


class FeeContract(IdMixin, TimestampMixin, Base):
    __tablename__ = "fee_contracts"

    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    fee_type: Mapped[str] = mapped_column(String(32), default="percentage")
    rate: Mapped[object] = mapped_column(RateAmount, nullable=False)
    fixed_amount: Mapped[object | None] = mapped_column(MoneyAmount)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)


class Invoice(IdMixin, TimestampMixin, Base):
    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("account_id", "external_id", name="uq_invoice_external"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_batches.id"))
    raw_record_id: Mapped[str | None] = mapped_column(ForeignKey("raw_records.id"))
    migration_run_id: Mapped[str | None] = mapped_column(String(36), index=True)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    tax_amount: Mapped[object] = mapped_column(MoneyAmount, default=0)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    grace_days: Mapped[int] = mapped_column(Integer, default=3)
    status: Mapped[str] = mapped_column(String(32), default="issued", index=True)
    counterparty_name: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    scenario_id: Mapped[str | None] = mapped_column(String(64), index=True)


class InvoiceLine(IdMixin, Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (UniqueConstraint("invoice_id", "line_number", name="uq_invoice_line"),)

    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="")
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)


class Payment(IdMixin, TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("account_id", "external_id", name="uq_payment_external"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_batches.id"), index=True)
    raw_record_id: Mapped[str | None] = mapped_column(ForeignKey("raw_records.id"))
    migration_run_id: Mapped[str | None] = mapped_column(String(36), index=True)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    transaction_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invoice_reference: Mapped[str | None] = mapped_column(String(120), index=True)
    status: Mapped[str] = mapped_column(String(32), default="captured", index=True)
    method: Mapped[str] = mapped_column(String(40), default="card")
    scenario_id: Mapped[str | None] = mapped_column(String(64), index=True)


class PaymentAllocation(IdMixin, Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (UniqueConstraint("payment_id", "invoice_id", name="uq_allocation_pair"),)

    payment_id: Mapped[str] = mapped_column(ForeignKey("payments.id"), nullable=False, index=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), nullable=False, index=True)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    allocation_source: Mapped[str] = mapped_column(String(32), nullable=False)
    reconciliation_run_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Settlement(IdMixin, TimestampMixin, Base):
    __tablename__ = "settlements"
    __table_args__ = (UniqueConstraint("account_id", "external_id", name="uq_settlement_external"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_batches.id"))
    raw_record_id: Mapped[str | None] = mapped_column(ForeignKey("raw_records.id"))
    external_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    gross_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    fee_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    refund_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    chargeback_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    adjustment_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    net_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    settlement_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payout_reference: Mapped[str] = mapped_column(String(120), default="", index=True)
    status: Mapped[str] = mapped_column(String(32), default="settled", index=True)
    scenario_id: Mapped[str | None] = mapped_column(String(64), index=True)


class SettlementLine(IdMixin, Base):
    __tablename__ = "settlement_lines"

    settlement_id: Mapped[str] = mapped_column(ForeignKey("settlements.id"), nullable=False, index=True)
    payment_id: Mapped[str | None] = mapped_column(ForeignKey("payments.id"), index=True)
    component_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    external_reference: Mapped[str | None] = mapped_column(String(120))


class ProcessingFee(IdMixin, Base):
    __tablename__ = "processing_fees"

    settlement_id: Mapped[str | None] = mapped_column(ForeignKey("settlements.id"), index=True)
    payment_id: Mapped[str | None] = mapped_column(ForeignKey("payments.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    contractual_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    rate_applied: Mapped[object | None] = mapped_column(RateAmount)
    fee_code: Mapped[str] = mapped_column(String(64), default="mdr")
    is_excess: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Refund(IdMixin, TimestampMixin, Base):
    __tablename__ = "refunds"
    __table_args__ = (UniqueConstraint("account_id", "external_id", name="uq_refund_external"),)

    payment_id: Mapped[str | None] = mapped_column(ForeignKey("payments.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    refund_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(String(200), default="")
    scenario_id: Mapped[str | None] = mapped_column(String(64))


class Chargeback(IdMixin, TimestampMixin, Base):
    __tablename__ = "chargebacks"
    __table_args__ = (UniqueConstraint("account_id", "external_id", name="uq_chargeback_external"),)

    payment_id: Mapped[str | None] = mapped_column(ForeignKey("payments.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    chargeback_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason_code: Mapped[str] = mapped_column(String(32), default="")
    status: Mapped[str] = mapped_column(String(32), default="open")
    scenario_id: Mapped[str | None] = mapped_column(String(64))


class BankTransaction(IdMixin, TimestampMixin, Base):
    __tablename__ = "bank_transactions"
    __table_args__ = (UniqueConstraint("account_id", "external_id", name="uq_bank_external"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_batches.id"))
    raw_record_id: Mapped[str | None] = mapped_column(ForeignKey("raw_records.id"))
    external_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    value_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    booking_date: Mapped[date | None] = mapped_column(Date)
    reference: Mapped[str] = mapped_column(String(120), default="", index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    posting_status: Mapped[str] = mapped_column(String(20), default="cleared", index=True)
    scenario_id: Mapped[str | None] = mapped_column(String(64))


class BankBalanceSnapshot(IdMixin, Base):
    __tablename__ = "bank_balance_snapshots"
    __table_args__ = (
        UniqueConstraint("account_id", "statement_date", "sequence_number", name="uq_balance_order"),
    )

    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    statement_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    opening_balance: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    closing_balance: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, default=1)
    source_external_id: Mapped[str | None] = mapped_column(String(120))
    scenario_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExchangeRate(IdMixin, Base):
    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint("base_currency", "quote_currency", "rate_date", "source", name="uq_fx_rate"),
    )

    base_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate: Mapped[object] = mapped_column(RateAmount, nullable=False)
    rate_date: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    rounding_rule: Mapped[str] = mapped_column(String(20), default="HALF_EVEN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AccountingAdjustment(IdMixin, TimestampMixin, Base):
    __tablename__ = "accounting_adjustments"
    __table_args__ = (UniqueConstraint("account_id", "external_id", name="uq_adjustment_external"),)

    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    reason: Mapped[str] = mapped_column(String(300), default="")
    adjustment_date: Mapped[date] = mapped_column(Date, nullable=False)
