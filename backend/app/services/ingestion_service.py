"""File ingestion with validation, quarantine, and idempotent confirmation.

Raw rows are stored even when the canonical insert is rejected or skipped.
Re-sending the same file bytes returns the earlier successful batch.
"""

from __future__ import annotations

import hashlib
import io
import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.money import CURRENCY_SCALE, money
from app.models.financial import BankTransaction, FinancialAccount, Invoice, Payment, Settlement
from app.models.ingestion import (
    DataSource,
    IngestionBatch,
    MappingProfile,
    RawRecord,
    RejectedRecord,
    SourceFile,
    ValidationResult,
)
from app.services.audit_service import record_audit

REQUIRED = {
    "payment": ["external_id", "amount", "currency", "transaction_date", "account_code"],
    "invoice": ["external_id", "amount", "currency", "issue_date", "due_date", "account_code"],
    "settlement": ["external_id", "gross_amount", "net_amount", "currency", "settlement_date", "account_code"],
    "bank_transaction": ["external_id", "amount", "currency", "direction", "value_date", "account_code"],
}

MODEL = {
    "payment": Payment,
    "invoice": Invoice,
    "settlement": Settlement,
    "bank_transaction": BankTransaction,
}


def parse_bytes(filename: str, content: bytes) -> list[dict]:
    lower = filename.lower()
    if lower.endswith(".json"):
        payload = json.loads(content.decode("utf-8-sig"))
        if isinstance(payload, dict):
            payload = payload.get("records", [])
        if not isinstance(payload, list):
            raise ValueError("JSON uploads must be a list of objects or {records: [...]}")
        return [{str(key): value for key, value in row.items()} for row in payload]
    if lower.endswith(".xlsx"):
        frame = pd.read_excel(io.BytesIO(content), dtype=str)
    else:
        frame = pd.read_csv(io.BytesIO(content), dtype=str)
    frame = frame.where(pd.notna(frame), None)
    return frame.to_dict(orient="records")


def apply_mapping(rows: list[dict], field_map: dict) -> list[dict]:
    mapped = []
    for row in rows:
        item = {}
        for source, canonical in field_map.items():
            if source in row:
                item[canonical] = _blank(row.get(source))
        for key, value in row.items():
            item.setdefault(key, _blank(value))
        mapped.append(item)
    return mapped


def import_file(
    session: Session,
    *,
    organisation_id: str,
    actor_id: str | None,
    source: DataSource,
    profile: MappingProfile | None,
    filename: str,
    content: bytes,
    dry_run: bool,
    upload_dir: str,
    request_id: str | None = None,
) -> IngestionBatch:
    file_hash = hashlib.sha256(content).hexdigest()
    if not dry_run:
        previous = session.scalar(
            select(IngestionBatch).where(
                IngestionBatch.data_source_id == source.id,
                IngestionBatch.file_hash == file_hash,
                IngestionBatch.status == "succeeded",
                IngestionBatch.is_dry_run.is_(False),
            )
        )
        if previous is not None:
            return previous

    batch = IngestionBatch(
        data_source_id=source.id,
        mapping_profile_id=None if profile is None else profile.id,
        status="running",
        file_name=filename,
        file_hash=file_hash,
        content_type=filename.rsplit(".", 1)[-1].lower(),
        is_dry_run=dry_run,
        requested_by=actor_id,
        started_at=datetime.now(timezone.utc),
    )
    session.add(batch)
    session.flush()
    try:
        rows = parse_bytes(filename, content)
    except Exception as exc:
        batch.status = "failed"
        batch.error_message = str(exc)
        batch.finished_at = datetime.now(timezone.utc)
        session.add(ValidationResult(batch_id=batch.id, check_code="parse", severity="error", passed=False, message=str(exc)))
        session.commit()
        raise

    field_map = {} if profile is None else profile.field_map
    mapped = apply_mapping(rows, field_map)
    accounts = {
        row.code: row
        for row in session.scalars(select(FinancialAccount).where(FinancialAccount.organisation_id == organisation_id)).all()
    }
    target = MODEL.get(source.source_type)
    accepted = 0
    rejected = 0
    duplicates = 0
    destination = Path(upload_dir)
    destination.mkdir(parents=True, exist_ok=True)
    storage = destination / f"{batch.id}-{Path(filename).name}"
    storage.write_bytes(content)
    source_file = SourceFile(
        batch_id=batch.id,
        file_name=filename,
        file_hash=file_hash,
        storage_path=str(storage),
        byte_size=len(content),
    )
    session.add(source_file)
    session.flush()

    for index, (raw, row) in enumerate(zip(rows, mapped), start=1):
        payload = {str(key): None if value is None else str(value) for key, value in raw.items()}
        natural_key = row.get("external_id")
        content_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        session.add(
            RawRecord(
                batch_id=batch.id,
                source_file_id=source_file.id,
                row_number=index,
                record_type=source.source_type,
                natural_key=None if natural_key is None else str(natural_key),
                content_hash=content_hash,
                source_payload=payload,
            )
        )
        errors = _validate(source.source_type, row, accounts)
        if errors:
            rejected += 1
            session.add(
                RejectedRecord(
                    batch_id=batch.id,
                    row_number=index,
                    natural_key=None if natural_key is None else str(natural_key),
                    source_payload=payload,
                    reasons=errors,
                )
            )
            continue
        account = accounts[str(row["account_code"])]
        if target is not None and _exists(session, target, account.id, str(row["external_id"])):
            duplicates += 1
            session.add(
                ValidationResult(
                    batch_id=batch.id,
                    check_code="duplicate_natural_key",
                    severity="warning",
                    passed=False,
                    message=f"Row {index} matches an existing {source.source_type} and was not inserted again.",
                    row_number=index,
                )
            )
            continue
        if not dry_run and target is not None:
            session.add(_canonical(source.source_type, organisation_id, account, row, batch.id))
        accepted += 1

    batch.row_count = len(rows)
    batch.accepted_count = accepted
    batch.rejected_count = rejected
    batch.duplicate_count = duplicates
    batch.status = "succeeded"
    batch.finished_at = datetime.now(timezone.utc)
    session.add(
        ValidationResult(
            batch_id=batch.id,
            check_code="batch_totals",
            severity="info",
            passed=rejected == 0,
            message=f"accepted={accepted} rejected={rejected} duplicates={duplicates} dry_run={dry_run}",
        )
    )
    record_audit(
        session,
        organisation_id=organisation_id,
        actor_id=actor_id,
        action="ingestion.dry_run" if dry_run else "ingestion.confirmed",
        entity_type="ingestion_batch",
        entity_id=batch.id,
        summary={
            "file_name": filename,
            "file_hash": file_hash,
            "accepted": accepted,
            "rejected": rejected,
            "duplicates": duplicates,
            "source": source.code,
        },
        request_id=request_id,
    )
    session.commit()
    session.refresh(batch)
    return batch


def _validate(source_type: str, row: dict, accounts: dict) -> list[str]:
    errors = []
    for field in REQUIRED.get(source_type, []):
        if row.get(field) in (None, ""):
            errors.append(f"Missing required field {field}")
    currency = str(row.get("currency") or "").upper()
    if row.get("currency") and currency not in CURRENCY_SCALE:
        errors.append(f"Unsupported currency {row.get('currency')}")
    for field in ("amount", "gross_amount", "net_amount", "fee_amount", "tax_amount"):
        if row.get(field) not in (None, ""):
            try:
                Decimal(str(row[field]))
            except (InvalidOperation, ValueError):
                errors.append(f"{field} is not a decimal amount")
    for field in ("transaction_date", "issue_date", "due_date", "settlement_date", "value_date"):
        if row.get(field) not in (None, ""):
            try:
                date.fromisoformat(str(row[field])[:10])
            except ValueError:
                errors.append(f"{field} must be an ISO date")
    code = row.get("account_code")
    if code and str(code) not in accounts:
        errors.append(f"Unknown account_code {code}")
    if source_type == "bank_transaction" and row.get("direction") not in (None, "", "credit", "debit"):
        errors.append("direction must be credit or debit")
    return errors


def _exists(session: Session, model, account_id: str, external_id: str) -> bool:
    return session.scalar(select(model.id).where(model.account_id == account_id, model.external_id == external_id)) is not None


def _canonical(source_type: str, organisation_id: str, account, row: dict, batch_id: str):
    currency = str(row["currency"]).upper()
    if source_type == "payment":
        paid = date.fromisoformat(str(row["transaction_date"])[:10])
        return Payment(
            organisation_id=organisation_id,
            account_id=account.id,
            batch_id=batch_id,
            external_id=str(row["external_id"]),
            currency=currency,
            amount=money(str(row["amount"]), currency),
            transaction_date=paid,
            transaction_timestamp=datetime(paid.year, paid.month, paid.day, 12, 0, tzinfo=timezone.utc),
            invoice_reference=row.get("invoice_reference") or None,
            status=row.get("status") or "captured",
            method=row.get("method") or "card",
        )
    if source_type == "invoice":
        return Invoice(
            organisation_id=organisation_id,
            account_id=account.id,
            batch_id=batch_id,
            external_id=str(row["external_id"]),
            currency=currency,
            amount=money(str(row["amount"]), currency),
            tax_amount=money(str(row.get("tax_amount") or "0"), currency),
            issue_date=date.fromisoformat(str(row["issue_date"])[:10]),
            due_date=date.fromisoformat(str(row["due_date"])[:10]),
            grace_days=int(row.get("grace_days") or account.grace_days or 3),
            status=row.get("status") or "issued",
            counterparty_name=row.get("counterparty_name") or "",
            description=row.get("description") or "",
        )
    if source_type == "settlement":
        gross = money(str(row["gross_amount"]), currency)
        net = money(str(row["net_amount"]), currency)
        fee = money(str(row.get("fee_amount") or "0"), currency)
        return Settlement(
            organisation_id=organisation_id,
            account_id=account.id,
            batch_id=batch_id,
            external_id=str(row["external_id"]),
            currency=currency,
            gross_amount=gross,
            fee_amount=fee,
            refund_amount=money(str(row.get("refund_amount") or "0"), currency),
            chargeback_amount=money(str(row.get("chargeback_amount") or "0"), currency),
            adjustment_amount=money(str(row.get("adjustment_amount") or "0"), currency),
            net_amount=net,
            settlement_date=date.fromisoformat(str(row["settlement_date"])[:10]),
            payout_reference=row.get("payout_reference") or str(row["external_id"]),
            status=row.get("status") or "settled",
        )
    return BankTransaction(
        organisation_id=organisation_id,
        account_id=account.id,
        batch_id=batch_id,
        external_id=str(row["external_id"]),
        currency=currency,
        direction=row["direction"],
        amount=money(str(row["amount"]), currency),
        value_date=date.fromisoformat(str(row["value_date"])[:10]),
        booking_date=date.fromisoformat(str(row["value_date"])[:10]),
        reference=row.get("reference") or "",
        description=row.get("description") or "",
        posting_status=row.get("posting_status") or "cleared",
    )


def _blank(value):
    if value is None:
        return None
    text = str(value).strip()
    return None if text == "" or text.lower() == "nan" else text
