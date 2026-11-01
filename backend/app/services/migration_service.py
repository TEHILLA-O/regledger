"""Legacy migration workbench.

Rollback removes only the rows this run inserted. Existing books are left alone,
including when a key was skipped as a duplicate.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.money import CURRENCY_SCALE, money
from app.models.financial import FinancialAccount, Payment
from app.models.operations import MigrationRun
from app.services.audit_service import record_audit


def plan_migration(rows: list[dict], field_map: dict, session: Session, organisation_id: str) -> dict:
    accounts = {
        row.code: row
        for row in session.scalars(select(FinancialAccount).where(FinancialAccount.organisation_id == organisation_id)).all()
    }
    existing = {
        (row.account_id, row.external_id)
        for row in session.scalars(select(Payment).where(Payment.organisation_id == organisation_id)).all()
    }
    seen: set[tuple] = set()
    accepted = []
    rejected = []
    duplicates = []
    totals: dict[str, Decimal] = {}
    for index, source in enumerate(rows, start=1):
        mapped = {canonical: source.get(origin) for origin, canonical in field_map.items()}
        errors = []
        external = str(mapped.get("external_id") or "").strip()
        account_code = str(mapped.get("account_code") or "").strip()
        currency = str(mapped.get("currency") or "").strip().upper()
        if not external:
            errors.append("Missing external_id")
        if currency not in CURRENCY_SCALE:
            errors.append(f"Invalid currency {mapped.get('currency')}")
        try:
            amount = Decimal(str(mapped.get("amount")))
        except (InvalidOperation, TypeError):
            amount = None
            errors.append("Amount is not a decimal")
        try:
            paid_on = str(mapped.get("transaction_date") or "")[:10]
            datetime.strptime(paid_on, "%Y-%m-%d")
        except ValueError:
            paid_on = None
            errors.append("transaction_date must be YYYY-MM-DD")
        account = accounts.get(account_code)
        if account is None:
            errors.append(f"Unknown account_code {account_code}")
        elif currency and account.currency != currency:
            errors.append(f"Account {account_code} is {account.currency}, not {currency}")
        key = (None if account is None else account.id, external)
        if external and key in seen:
            duplicates.append({"row_number": index, "external_id": external, "where": "file"})
            errors.append("Duplicate key inside the file")
        if account is not None and (account.id, external) in existing:
            duplicates.append({"row_number": index, "external_id": external, "where": "target"})
            errors.append("Duplicate key already exists in payments")
        if errors:
            rejected.append({"row_number": index, "source": {key: None if value is None else str(value) for key, value in source.items()}, "reasons": errors})
            continue
        seen.add(key)
        assert amount is not None and account is not None and paid_on is not None
        accepted.append(
            {
                "external_id": external,
                "account_id": account.id,
                "currency": currency,
                "amount": format(money(amount, currency), "f"),
                "transaction_date": paid_on,
                "counterparty_name": str(mapped.get("counterparty_name") or ""),
            }
        )
        totals[currency] = totals.get(currency, Decimal("0")) + money(amount, currency)
    readiness = {
        "ready": not rejected and not duplicates,
        "accepted": len(accepted),
        "rejected": len(rejected),
        "duplicates": len(duplicates),
        "source_rows": len(rows),
    }
    return {
        "accepted_preview": accepted[:50],
        "accepted": accepted,
        "rejected": rejected,
        "duplicates": duplicates,
        "control_totals": {currency: format(amount, "f") for currency, amount in sorted(totals.items())},
        "readiness": readiness,
    }


def start_migration(
    session: Session,
    *,
    organisation_id: str,
    actor_id: str | None,
    name: str,
    rows: list[dict],
    field_map: dict,
    dry_run: bool,
    request_id: str | None = None,
) -> MigrationRun:
    planned = plan_migration(rows, field_map, session, organisation_id)
    run = MigrationRun(
        organisation_id=organisation_id,
        name=name,
        status="running",
        is_dry_run=dry_run,
        mapping=field_map,
        source_row_count=len(rows),
        target_row_count=0,
        rejected_count=planned["readiness"]["rejected"],
        duplicate_count=planned["readiness"]["duplicates"],
        control_totals=planned["control_totals"],
        duplicate_keys=planned["duplicates"],
        readiness=planned["readiness"],
        rejected_rows=planned["rejected"][:200],
        requested_by=actor_id,
        started_at=datetime.now(timezone.utc),
    )
    session.add(run)
    session.flush()
    created: list[str] = []
    if not dry_run and planned["readiness"]["ready"]:
        for item in planned["accepted"]:
            payment = Payment(
                organisation_id=organisation_id,
                account_id=item["account_id"],
                migration_run_id=run.id,
                external_id=item["external_id"],
                currency=item["currency"],
                amount=Decimal(item["amount"]),
                transaction_date=datetime.strptime(item["transaction_date"], "%Y-%m-%d").date(),
                transaction_timestamp=datetime.strptime(item["transaction_date"], "%Y-%m-%d").replace(tzinfo=timezone.utc),
                status="captured",
                method="migrated",
            )
            session.add(payment)
            session.flush()
            created.append(payment.id)
        run.target_row_count = len(created)
        run.created_entity_ids = {"payments": created}
        run.status = "succeeded"
    elif dry_run:
        run.target_row_count = 0
        run.status = "dry_run"
    else:
        run.status = "blocked"
        run.target_row_count = 0
    run.finished_at = datetime.now(timezone.utc)
    record_audit(
        session,
        organisation_id=organisation_id,
        actor_id=actor_id,
        action="migration.dry_run" if dry_run else "migration.executed",
        entity_type="migration_run",
        entity_id=run.id,
        summary={"status": run.status, "source_rows": run.source_row_count, "target_rows": run.target_row_count, "control_totals": run.control_totals},
        request_id=request_id,
    )
    session.commit()
    session.refresh(run)
    return run


def rollback_migration(session: Session, run: MigrationRun, actor_id: str | None, request_id: str | None = None) -> MigrationRun:
    if run.is_dry_run or run.rolled_back_at is not None:
        raise ValueError("This migration has nothing to roll back")
    ids = (run.created_entity_ids or {}).get("payments", [])
    if ids:
        session.execute(delete(Payment).where(Payment.id.in_(ids), Payment.migration_run_id == run.id))
    run.rolled_back_at = datetime.now(timezone.utc)
    run.status = "rolled_back"
    record_audit(
        session,
        organisation_id=run.organisation_id,
        actor_id=actor_id,
        action="migration.rolled_back",
        entity_type="migration_run",
        entity_id=run.id,
        summary={"removed_payments": len(ids)},
        reason="Compensation removed only rows inserted by this migration.",
        request_id=request_id,
    )
    session.commit()
    session.refresh(run)
    return run
