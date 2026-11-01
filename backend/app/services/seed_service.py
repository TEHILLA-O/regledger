"""Idempotent demonstration seed.

Running this twice does not duplicate the organisation or its books.
The reconciliation that follows is also idempotent for an unchanged snapshot.
"""

from datetime import date, datetime, timezone

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.financial import (
    BankBalanceSnapshot,
    BankTransaction,
    Chargeback,
    ExchangeRate,
    FeeContract,
    FinancialAccount,
    Invoice,
    InvoiceLine,
    Payment,
    PaymentAllocation,
    ProcessingFee,
    Refund,
    Settlement,
    SettlementLine,
)
from app.models.identity import Organisation, Role, User, UserRole
from app.models.ingestion import DataSource, MappingProfile
from app.models.operations import AppSetting, Counterparty, Instrument, TradeRecord, TradeSettlement
from app.models.reconciliation import ReconciliationRule
from app.services.auth_service import hash_password
from app.services.recon_service import run_reconciliation
from app.synthetic.generator import build_dataset

ORG_NAME = "Harbour Payments Demo"
DEMO_USERS = (
    ("admin@regledger.demo", "DemoAdmin#2026", "Demo Administrator", "administrator"),
    ("analyst@regledger.demo", "DemoAnalyst#2026", "Demo Finance Analyst", "finance_analyst"),
    ("reviewer@regledger.demo", "DemoReviewer#2026", "Demo Reviewer", "reviewer"),
    ("auditor@regledger.demo", "DemoAuditor#2026", "Demo Auditor", "auditor"),
)


def seed_database(session: Session, payment_count: int | None = None, as_of: date | None = None) -> Organisation:
    settings = get_settings()
    existing = session.scalar(select(Organisation).where(Organisation.name == ORG_NAME))
    if existing is not None:
        return existing
    as_of = as_of or settings.demo_as_of
    payment_count = settings.payment_count if payment_count is None else payment_count
    organisation = Organisation(name=ORG_NAME, reporting_timezone=settings.reporting_timezone, base_currency="GBP")
    session.add(organisation)
    session.flush()
    role_ids = {}
    for code, name, description in (
        ("administrator", "Administrator", "Users, rules, imports, approvals."),
        ("finance_analyst", "Finance analyst", "Imports, reconciliation, investigations, draft reports."),
        ("reviewer", "Reviewer", "Investigation decisions and report approval."),
        ("auditor", "Read-only auditor", "Read access to books, cases, and reports."),
    ):
        role = Role(code=code, name=name, description=description)
        session.add(role)
        session.flush()
        role_ids[code] = role.id
    analyst_id = None
    for email, password, full_name, role_code in DEMO_USERS:
        user = User(
            organisation_id=organisation.id,
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
        )
        session.add(user)
        session.flush()
        session.add(UserRole(user_id=user.id, role_id=role_ids[role_code]))
        if role_code == "finance_analyst":
            analyst_id = user.id

    dataset = build_dataset(organisation.id, payment_count=payment_count, as_of=as_of)
    _bulk(session, FinancialAccount, dataset.accounts)
    _bulk(session, FeeContract, dataset.fee_contracts)
    _bulk(session, Invoice, dataset.invoices)
    _bulk(session, InvoiceLine, dataset.invoice_lines)
    _bulk(session, Payment, dataset.payments)
    _bulk(session, PaymentAllocation, dataset.allocations)
    _bulk(session, Settlement, dataset.settlements)
    _bulk(session, SettlementLine, dataset.settlement_lines)
    _bulk(session, ProcessingFee, dataset.fees)
    _bulk(session, Refund, dataset.refunds)
    _bulk(session, Chargeback, dataset.chargebacks)
    _bulk(session, BankTransaction, dataset.bank_transactions)
    _bulk(session, BankBalanceSnapshot, dataset.balances)
    _bulk(session, ExchangeRate, dataset.exchange_rates)
    _bulk(session, Instrument, dataset.instruments)
    _bulk(session, Counterparty, dataset.counterparties)
    _bulk(session, TradeRecord, dataset.trades)
    _bulk(session, TradeSettlement, dataset.trade_settlements)
    _catalogue(session, organisation.id, analyst_id, as_of)
    session.commit()
    run_reconciliation(
        session,
        organisation_id=organisation.id,
        actor_id=analyst_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 4, 30),
        as_of=as_of,
    )
    return organisation


def _bulk(session: Session, model, rows: list[dict]) -> None:
    if not rows:
        return
    table = model.__table__
    allowed = {column.name for column in table.columns}
    cleaned = [{key: value for key, value in row.items() if key in allowed} for row in rows]
    for start in range(0, len(cleaned), 1000):
        session.execute(insert(model), cleaned[start:start + 1000])


def _catalogue(session: Session, organisation_id: str, actor_id: str | None, as_of: date) -> None:
    sources = {
        "payments": ("payment", "Card payment export"),
        "invoices": ("invoice", "Billing invoice export"),
        "settlements": ("settlement", "Acquirer settlement file"),
        "bank": ("bank_transaction", "Bank statement lines"),
        "legacy_payments": ("payment", "Legacy payment extract"),
    }
    source_ids = {}
    for code, (source_type, description) in sources.items():
        source = DataSource(
            organisation_id=organisation_id,
            code=code,
            name=description,
            source_type=source_type,
            description=description,
        )
        session.add(source)
        session.flush()
        source_ids[code] = source.id
    session.add(
        MappingProfile(
            data_source_id=source_ids["legacy_payments"],
            name="Legacy payments v1",
            version=1,
            field_map={
                "txn_ref": "external_id",
                "paid_amt": "amount",
                "ccy": "currency",
                "processed_at": "transaction_date",
                "merchant_code": "account_code",
                "invoice_ref": "invoice_reference",
            },
            parsing_rules={"dates": "ISO-8601", "decimals": "dot"},
            is_active=True,
        )
    )
    session.add(
        MappingProfile(
            data_source_id=source_ids["payments"],
            name="Canonical payments",
            version=1,
            field_map={
                "external_id": "external_id",
                "amount": "amount",
                "currency": "currency",
                "transaction_date": "transaction_date",
                "account_code": "account_code",
                "invoice_reference": "invoice_reference",
                "status": "status",
            },
            parsing_rules={"dates": "ISO-8601"},
            is_active=True,
        )
    )
    for code, name, stage, priority in (
        ("trusted_reference", "Trusted external reference", "invoice_payment", 10),
        ("explicit_allocation", "Explicit allocation", "invoice_payment", 20),
        ("exact_amount_unique", "Unique amount and date", "invoice_payment", 40),
        ("settlement_components", "Settlement component bridge", "payment_settlement", 10),
        ("trusted_payout_reference", "Payout reference", "settlement_bank", 10),
        ("unique_bank_amount", "Unique bank amount and date", "settlement_bank", 40),
        ("balance_equation", "Statement balance equation", "bank_balance", 10),
    ):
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
    now = datetime.now(timezone.utc)
    session.add_all(
        [
            AppSetting(
                organisation_id=organisation_id,
                key="tolerance",
                value={
                    "absolute_tolerance": "0.01",
                    "weak_match_window_days": 5,
                    "bank_match_window_days": 4,
                    "bank_timing_window_days": 10,
                    "rounding": "HALF_EVEN",
                    "as_of": as_of.isoformat(),
                    "enable_weak_amount_match": True,
                    "enable_unique_bank_amount_match": True,
                },
                updated_at=now,
                updated_by=actor_id,
            ),
            AppSetting(
                organisation_id=organisation_id,
                key="reporting",
                value={"timezone": "Europe/London", "primary_currency": "GBP", "label": "Synthetic demonstration"},
                updated_at=now,
                updated_by=actor_id,
            ),
            AppSetting(
                organisation_id=organisation_id,
                key="retention",
                value={
                    "raw_record_days": 2555,
                    "export_days": 365,
                    "enforced": True,
                    "note": "The retention job deletes expired export files and raw records that no financial row still references. Canonical transactions are kept.",
                },
                updated_at=now,
                updated_by=actor_id,
            ),
        ]
    )
