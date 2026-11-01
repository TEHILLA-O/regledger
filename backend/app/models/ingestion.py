"""Ingestion, mapping, and quarantine tables.

Raw payloads stay immutable. A replay of the same file is recognised by hash
and does not create a second canonical transaction.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.mixins import IdMixin, TimestampMixin, utcnow


class DataSource(IdMixin, TimestampMixin, Base):
    __tablename__ = "data_sources"
    __table_args__ = (UniqueConstraint("organisation_id", "code", name="uq_source_code"),)

    organisation_id: Mapped[str] = mapped_column(ForeignKey("organisations.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")


class MappingProfile(IdMixin, TimestampMixin, Base):
    __tablename__ = "mapping_profiles"

    data_source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    field_map: Mapped[dict] = mapped_column(JSON, nullable=False)
    parsing_rules: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class IngestionBatch(IdMixin, Base):
    __tablename__ = "ingestion_batches"

    data_source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), nullable=False, index=True)
    mapping_profile_id: Mapped[str | None] = mapped_column(ForeignKey("mapping_profiles.id"))
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    file_name: Mapped[str] = mapped_column(String(400), default="")
    file_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    content_type: Mapped[str] = mapped_column(String(120), default="")
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    accepted_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    is_dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SourceFile(IdMixin, TimestampMixin, Base):
    __tablename__ = "source_files"

    batch_id: Mapped[str] = mapped_column(ForeignKey("ingestion_batches.id"), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(400), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, default=0)


class RawRecord(IdMixin, Base):
    __tablename__ = "raw_records"
    __table_args__ = (UniqueConstraint("batch_id", "row_number", name="uq_raw_batch_row"),)

    batch_id: Mapped[str] = mapped_column(ForeignKey("ingestion_batches.id"), nullable=False, index=True)
    source_file_id: Mapped[str | None] = mapped_column(ForeignKey("source_files.id"))
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    record_type: Mapped[str] = mapped_column(String(64), nullable=False)
    natural_key: Mapped[str | None] = mapped_column(String(200), index=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RejectedRecord(IdMixin, Base):
    __tablename__ = "rejected_records"

    batch_id: Mapped[str] = mapped_column(ForeignKey("ingestion_batches.id"), nullable=False, index=True)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    natural_key: Mapped[str | None] = mapped_column(String(200))
    source_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    reasons: Mapped[list] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ValidationResult(IdMixin, Base):
    __tablename__ = "validation_results"

    batch_id: Mapped[str] = mapped_column(ForeignKey("ingestion_batches.id"), nullable=False, index=True)
    check_code: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    row_number: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
