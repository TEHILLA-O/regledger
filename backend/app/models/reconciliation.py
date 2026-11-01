"""Reconciliation results, investigations, and the audit log.

Cases are unique on (organisation, case_key). A rerun updates the open case
instead of inserting a second copy of the same discrepancy. Workflow state
that a person has set is preserved by the service, not by deleting history.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, MoneyAmount, RateAmount
from app.models.mixins import IdMixin, utcnow


class ReconciliationRule(IdMixin, Base):
    __tablename__ = "reconciliation_rules"
    __table_args__ = (UniqueConstraint("organisation_id", "code", name="uq_rule_code"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    stage: Mapped[str] = mapped_column(String(40), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReconciliationRun(IdMixin, Base):
    __tablename__ = "reconciliation_runs"

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    stage: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    input_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    rules_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    matched_count: Mapped[int] = mapped_column(Integer, default=0)
    partial_count: Mapped[int] = mapped_column(Integer, default=0)
    unmatched_count: Mapped[int] = mapped_column(Integer, default=0)
    ambiguous_count: Mapped[int] = mapped_column(Integer, default=0)
    exception_count: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    triggered_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReconciliationMatch(IdMixin, Base):
    __tablename__ = "reconciliation_matches"

    run_id: Mapped[str] = mapped_column(ForeignKey("reconciliation_runs.id"), nullable=False, index=True)
    stage: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    match_type: Mapped[str] = mapped_column(String(40), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(80), nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), nullable=False)
    auto_finalised: Mapped[bool] = mapped_column(Boolean, default=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    expected_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    actual_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    difference: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    explanation: Mapped[str] = mapped_column(Text, default="")
    scenario_id: Mapped[str | None] = mapped_column(String(64))


class ReconciliationMatchMember(IdMixin, Base):
    __tablename__ = "reconciliation_match_members"
    __table_args__ = (UniqueConstraint("match_id", "entity_type", "entity_id", name="uq_match_member"),)

    match_id: Mapped[str] = mapped_column(ForeignKey("reconciliation_matches.id"), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    side: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)


class ReconciliationException(IdMixin, Base):
    __tablename__ = "reconciliation_exceptions"
    __table_args__ = (UniqueConstraint("organisation_id", "case_key", name="uq_exception_case"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("reconciliation_runs.id"), index=True)
    match_id: Mapped[str | None] = mapped_column(ForeignKey("reconciliation_matches.id"))
    stage: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    case_key: Mapped[str] = mapped_column(String(200), nullable=False)
    classification: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    root_cause: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    exposure_family: Mapped[str] = mapped_column(String(40), nullable=False)
    match_outcome: Mapped[str] = mapped_column(String(40), default="")
    workflow_status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    expected_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    actual_amount: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    difference: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    amount_at_risk: Mapped[object] = mapped_column(MoneyAmount, nullable=False)
    counts_as_revenue_exposure: Mapped[bool] = mapped_column(Boolean, default=False)
    counts_as_confirmed_loss: Mapped[bool] = mapped_column(Boolean, default=False)
    severity: Mapped[str] = mapped_column(String(20), default="low")
    priority_score: Mapped[object] = mapped_column(RateAmount, nullable=False)
    age_days: Mapped[int] = mapped_column(Integer, default=0)
    explanation: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    scenario_id: Mapped[str | None] = mapped_column(String(64), index=True)
    requires_review: Mapped[bool] = mapped_column(Boolean, default=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    assigned_to: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    resolution_reason: Mapped[str | None] = mapped_column(Text)
    human_touched: Mapped[bool] = mapped_column(Boolean, default=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExceptionEvidence(IdMixin, Base):
    __tablename__ = "exception_evidence"

    exception_id: Mapped[str] = mapped_column(ForeignKey("reconciliation_exceptions.id"), nullable=False, index=True)
    evidence_type: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExceptionComment(IdMixin, Base):
    __tablename__ = "exception_comments"

    exception_id: Mapped[str] = mapped_column(ForeignKey("reconciliation_exceptions.id"), nullable=False, index=True)
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExceptionStatusHistory(IdMixin, Base):
    __tablename__ = "exception_status_history"

    exception_id: Mapped[str] = mapped_column(ForeignKey("reconciliation_exceptions.id"), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(40))
    to_status: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(IdMixin, Base):
    __tablename__ = "audit_events"

    organisation_id: Mapped[str | None] = mapped_column(ForeignKey("organisations.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), index=True)
    change_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
