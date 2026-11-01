"""Delete only what the retention policy names.

Canonical invoices, payments, settlements, and bank lines are kept. A raw
record that one of those rows still points at is kept as well. Export files
and unreferenced raw payloads can be removed once they are older than the
configured number of days.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.financial import BankTransaction, Invoice, Payment, Settlement
from app.models.ingestion import DataSource, IngestionBatch, RawRecord, SourceFile
from app.models.operations import AppSetting
from app.services.audit_service import record_audit


def apply_retention(
    session: Session,
    *,
    organisation_id: str,
    actor_id: str | None,
    upload_dir: str,
    export_dir: str,
    request_id: str | None = None,
    now: datetime | None = None,
) -> dict:
    moment = now or datetime.now(timezone.utc)
    setting = session.scalar(select(AppSetting).where(AppSetting.organisation_id == organisation_id, AppSetting.key == "retention"))
    value = setting.value if setting else {}
    raw_days = int(value.get("raw_record_days", 2555))
    export_days = int(value.get("export_days", 365))
    enforced = bool(value.get("enforced", False))
    if not enforced:
        record_audit(
            session,
            organisation_id=organisation_id,
            actor_id=actor_id,
            action="retention.skipped",
            entity_type="app_setting",
            entity_id=setting.id if setting else None,
            summary={"enforced": False, "raw_record_days": raw_days, "export_days": export_days},
            reason="Retention is recorded but enforcement is off.",
            request_id=request_id,
        )
        session.commit()
        return {"enforced": False, "deleted_raw_records": 0, "deleted_files": 0}

    raw_cutoff = moment - timedelta(days=raw_days)
    export_cutoff = moment - timedelta(days=export_days)
    referenced = _referenced_raw_ids(session, organisation_id)
    removed_raw = 0
    removed_files: list[str] = []
    batches = session.scalars(
        select(IngestionBatch)
        .join(DataSource, DataSource.id == IngestionBatch.data_source_id)
        .where(DataSource.organisation_id == organisation_id)
    ).all()
    batch_ids = [row.id for row in batches]
    if batch_ids:
        raw_rows = session.scalars(select(RawRecord).where(RawRecord.batch_id.in_(batch_ids))).all()
        for row in raw_rows:
            if row.id in referenced or not _before(row.created_at, raw_cutoff):
                continue
            session.delete(row)
            removed_raw += 1
        files = [row for row in session.scalars(select(SourceFile).where(SourceFile.batch_id.in_(batch_ids))).all() if _before(row.created_at, raw_cutoff)]
        for source in files:
            removed_files.extend(_unlink_if_old(Path(source.storage_path), raw_cutoff))
    removed_files.extend(_purge_directory(Path(export_dir), export_cutoff))
    removed_files.extend(_purge_directory(Path(upload_dir), raw_cutoff))
    record_audit(
        session,
        organisation_id=organisation_id,
        actor_id=actor_id,
        action="retention.applied",
        entity_type="app_setting",
        entity_id=setting.id if setting else None,
        summary={
            "enforced": True,
            "raw_record_days": raw_days,
            "export_days": export_days,
            "deleted_raw_records": removed_raw,
            "deleted_files": removed_files,
        },
        request_id=request_id,
    )
    session.commit()
    return {"enforced": True, "deleted_raw_records": removed_raw, "deleted_files": len(removed_files)}


def _before(value: datetime | None, cutoff: datetime) -> bool:
    if value is None:
        return False
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value < cutoff


def _referenced_raw_ids(session: Session, organisation_id: str) -> set[str]:
    found: set[str] = set()
    for model in (Payment, Invoice, Settlement, BankTransaction):
        ids = session.scalars(
            select(model.raw_record_id).where(model.organisation_id == organisation_id, model.raw_record_id.is_not(None))
        ).all()
        found.update(item for item in ids if item)
    return found


def _purge_directory(folder: Path, cutoff: datetime) -> list[str]:
    if not folder.exists():
        return []
    removed = []
    for path in folder.rglob("*"):
        if not path.is_file():
            continue
        modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        if modified >= cutoff:
            continue
        path.unlink()
        removed.append(str(path))
    return removed


def _unlink_if_old(path: Path, cutoff: datetime) -> list[str]:
    if not path.is_file():
        return []
    modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    if modified >= cutoff:
        return []
    path.unlink()
    return [str(path)]
