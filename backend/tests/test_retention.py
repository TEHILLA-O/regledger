"""Retention removes expired files and unreferenced raw rows only."""

import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.database import SessionLocal
from app.models.financial import Payment
from app.models.ingestion import DataSource, IngestionBatch, RawRecord
from app.models.operations import AppSetting
from app.services.retention_service import apply_retention


def test_retention_keeps_referenced_raw_records(tmp_path, client):
    del client
    session = SessionLocal()
    payment = session.scalars(select(Payment).limit(1)).one()
    source = session.scalars(select(DataSource).where(DataSource.organisation_id == payment.organisation_id).limit(1)).one()
    previous_raw = payment.raw_record_id
    setting = session.scalar(select(AppSetting).where(AppSetting.organisation_id == payment.organisation_id, AppSetting.key == "retention"))
    previous_value = dict(setting.value)
    batch = IngestionBatch(data_source_id=source.id, status="succeeded", file_name="old.csv", file_hash="retention-test-hash")
    session.add(batch)
    session.flush()
    old = datetime.now(timezone.utc) - timedelta(days=10)
    kept = RawRecord(batch_id=batch.id, row_number=1, record_type="payment", content_hash="kept", source_payload={"row": 1}, created_at=old)
    disposable = RawRecord(batch_id=batch.id, row_number=2, record_type="payment", content_hash="drop", source_payload={"row": 2}, created_at=old)
    session.add_all([kept, disposable])
    session.flush()
    payment.raw_record_id = kept.id
    setting.value = {"raw_record_days": 1, "export_days": 1, "enforced": True}
    session.commit()
    export_dir = tmp_path / "exports"
    upload_dir = tmp_path / "uploads"
    export_dir.mkdir()
    upload_dir.mkdir()
    expired = export_dir / "old.csv"
    fresh = export_dir / "new.csv"
    expired.write_text("old", encoding="utf-8")
    fresh.write_text("new", encoding="utf-8")
    os.utime(expired, (old.timestamp(), old.timestamp()))
    try:
        result = apply_retention(
            session,
            organisation_id=payment.organisation_id,
            actor_id=None,
            upload_dir=str(upload_dir),
            export_dir=str(export_dir),
            now=datetime.now(timezone.utc),
        )
        assert result["enforced"] is True
        assert result["deleted_raw_records"] == 1
        assert not expired.exists()
        assert fresh.read_text(encoding="utf-8") == "new"
        session.expire_all()
        assert session.get(RawRecord, kept.id) is not None
        assert session.get(RawRecord, disposable.id) is None
    finally:
        payment = session.get(Payment, payment.id)
        payment.raw_record_id = previous_raw
        setting = session.scalar(select(AppSetting).where(AppSetting.organisation_id == payment.organisation_id, AppSetting.key == "retention"))
        setting.value = previous_value
        session.commit()
        session.close()
