"""Reporting runs, settings, migrations, and trade analytics."""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, MoneyAmount
from app.models.mixins import IdMixin, TimestampMixin, utcnow


class ReportingRun(IdMixin, Base):
    __tablename__ = "reporting_runs"

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    report_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    template_version: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    data_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    source_batch_ids: Mapped[list] = mapped_column(JSON, default=list)
    reconciliation_run_ids: Mapped[list] = mapped_column(JSON, default=list)
    control_totals: Mapped[dict] = mapped_column(JSON, default=dict)
    validation_results: Mapped[list] = mapped_column(JSON, default=list)
    disclaimer: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    output_paths: Mapped[dict] = mapped_column(JSON, default=dict)
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppSetting(IdMixin, Base):
    __tablename__ = "app_settings"
    __table_args__ = (UniqueConstraint("organisation_id", "key", name="uq_setting_key"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False)
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    value: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class MigrationRun(IdMixin, Base):
    __tablename__ = "migration_runs"

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)
    is_dry_run: Mapped[bool] = mapped_column(Boolean, default=True)
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    source_row_count: Mapped[int] = mapped_column(Integer, default=0)
    target_row_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    control_totals: Mapped[dict] = mapped_column(JSON, default=dict)
    duplicate_keys: Mapped[list] = mapped_column(JSON, default=list)
    readiness: Mapped[dict] = mapped_column(JSON, default=dict)
    rejected_rows: Mapped[list] = mapped_column(JSON, default=list)
    created_entity_ids: Mapped[dict] = mapped_column(JSON, default=dict)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Instrument(IdMixin, Base):
    __tablename__ = "instruments"

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)


class Counterparty(IdMixin, Base):
    __tablename__ = "counterparties"

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    country: Mapped[str] = mapped_column(String(2), default="")


class TradeRecord(IdMixin, TimestampMixin, Base):
    __tablename__ = "trade_records"

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.id"), nullable=False, index=True)
    counterparty_id: Mapped[str] = mapped_column(ForeignKey("counterparties.id"), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    settlement_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[object] = mapped_column(Numeric(20, 4), nullable=False)
    price: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    notional: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    fees: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    scenario_id: Mapped[str | None] = mapped_column(String(64))


class TradeSettlement(IdMixin, Base):
    __tablename__ = "trade_settlements"
    __table_args__ = (UniqueConstraint("external_id", name="uq_trade_settlement_external"),)

    trade_id: Mapped[str] = mapped_column(ForeignKey("trade_records.id"), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(80), nullable=False)
    settlement_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    fail_reason: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
