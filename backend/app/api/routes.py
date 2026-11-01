"""Versioned HTTP API.

Handlers stay thin: they check permissions, call a service, and shape the response.
"""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, request_id, require
from app.config import get_settings
from app.models.financial import BankTransaction, FeeContract, FinancialAccount, Invoice, Payment, Settlement
from app.models.identity import User
from app.models.ingestion import DataSource, IngestionBatch, MappingProfile, RejectedRecord
from app.models.operations import AppSetting, Instrument, MigrationRun, ReportingRun, TradeRecord, TradeSettlement
from app.models.reconciliation import (
    AuditEvent,
    ExceptionComment,
    ExceptionStatusHistory,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchMember,
    ReconciliationRule,
    ReconciliationRun,
)
from app.services.audit_service import record_audit
from app.services.auth_service import create_access_token, permissions_for, verify_password
from app.services.case_service import add_comment, transition
from app.services.dashboard_service import dashboard, revenue_summary
from app.services.ingestion_service import import_file
from app.services.migration_service import rollback_migration, start_migration
from app.services.recon_service import ensure_rule_catalogue, run_reconciliation
from app.services.retention_service import apply_retention
from app.services.report_service import TEMPLATES, approve_report, generate_report, reporting_context
from app.services.warehouse_service import catalogue, preview

router = APIRouter(prefix="/api/v1")


class LoginBody(BaseModel):
    email: str
    password: str


class TransitionBody(BaseModel):
    status: str
    reason: str


class CommentBody(BaseModel):
    body: str = Field(min_length=1)


class MigrationBody(BaseModel):
    name: str
    dry_run: bool = True
    field_map: dict[str, str]
    rows: list[dict]


class ReportBody(BaseModel):
    report_type: str
    period_start: date
    period_end: date


class JobBody(BaseModel):
    period_start: date = date(2026, 1, 1)
    period_end: date = date(2026, 4, 30)
    force: bool = False


class SettingBody(BaseModel):
    value: dict
    reason: str | None = None


class RuleBody(BaseModel):
    name: str | None = None
    priority: int | None = None
    is_active: bool | None = None
    parameters: dict | None = None
    reason: str | None = None


def _page(query, session: Session, page: int, page_size: int):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 200)
    total = session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_public(row) for row in rows], "total": total or 0, "page": page, "page_size": page_size}


def _public(row) -> dict:
    hidden = {"password_hash"}
    payload = {}
    for column in row.__table__.columns:
        if column.name in hidden:
            continue
        payload[column.name] = getattr(row, column.name)
    return payload


def _roles(user: User) -> list[str]:
    return [link.role.code for link in user.role_links]


@router.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "product": "RegLedger",
        "synthetic_data": True,
        "demo_mode": settings.demo_mode,
        "business_date": settings.demo_as_of,
    }


@router.post("/auth/login")
def login(body: LoginBody, session: Session = Depends(get_db)):
    user = session.scalar(select(User).where(User.email == body.email.lower().strip()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail={"code": "invalid_credentials", "message": "Email or password is incorrect"})
    roles = _roles(user)
    return {
        "access_token": create_access_token(user.id, user.email, roles),
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "roles": roles, "permissions": sorted(permissions_for(roles))},
    }


@router.get("/auth/me")
def me(user: User = Depends(require("read"))):
    roles = _roles(user)
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "roles": roles, "permissions": sorted(permissions_for(roles))}


@router.get("/dashboard")
def dashboard_route(
    period_start: date = date(2026, 1, 1),
    period_end: date = date(2026, 4, 30),
    user: User = Depends(require("read")),
    session: Session = Depends(get_db),
):
    return dashboard(session, user.organisation_id, period_start, period_end)


@router.get("/payments")
def payments(page: int = 1, page_size: int = 25, currency: str | None = None, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(Payment).where(Payment.organisation_id == user.organisation_id).order_by(Payment.transaction_date, Payment.external_id)
    if currency:
        query = query.where(Payment.currency == currency.upper())
    return _page(query, session, page, page_size)


@router.get("/invoices")
def invoices(page: int = 1, page_size: int = 25, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(Invoice).where(Invoice.organisation_id == user.organisation_id).order_by(Invoice.issue_date, Invoice.external_id)
    return _page(query, session, page, page_size)


@router.get("/settlements")
def settlements(page: int = 1, page_size: int = 25, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(Settlement).where(Settlement.organisation_id == user.organisation_id).order_by(Settlement.settlement_date, Settlement.external_id)
    return _page(query, session, page, page_size)


@router.get("/bank-transactions")
def bank_transactions(page: int = 1, page_size: int = 25, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(BankTransaction).where(BankTransaction.organisation_id == user.organisation_id).order_by(BankTransaction.value_date, BankTransaction.external_id)
    return _page(query, session, page, page_size)


@router.get("/sources")
def sources(user: User = Depends(require("read")), session: Session = Depends(get_db)):
    rows = session.scalars(select(DataSource).where(DataSource.organisation_id == user.organisation_id).order_by(DataSource.code)).all()
    return {"items": [_public(row) for row in rows]}


@router.get("/mappings")
def mappings(user: User = Depends(require("read")), session: Session = Depends(get_db)):
    source_ids = [row.id for row in session.scalars(select(DataSource).where(DataSource.organisation_id == user.organisation_id)).all()]
    rows = session.scalars(select(MappingProfile).where(MappingProfile.data_source_id.in_(source_ids))).all() if source_ids else []
    return {"items": [_public(row) for row in rows]}


@router.post("/uploads")
async def upload(
    request: Request,
    file: UploadFile = File(...),
    source_code: str = Form(...),
    dry_run: bool = Form(True),
    mapping_profile_id: str | None = Form(None),
    user: User = Depends(require("ingest")),
    session: Session = Depends(get_db),
):
    source = session.scalar(select(DataSource).where(DataSource.organisation_id == user.organisation_id, DataSource.code == source_code))
    if source is None:
        raise HTTPException(status_code=404, detail={"code": "unknown_source", "message": "Choose a configured source"})
    profile = session.get(MappingProfile, mapping_profile_id) if mapping_profile_id else None
    content = await file.read()
    try:
        batch = import_file(
            session,
            organisation_id=user.organisation_id,
            actor_id=user.id,
            source=source,
            profile=profile,
            filename=file.filename or "upload.csv",
            content=content,
            dry_run=dry_run,
            upload_dir=get_settings().upload_dir,
            request_id=request_id(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "invalid_file", "message": str(exc)}) from exc
    return _public(batch)


@router.get("/ingestion-batches")
def batches(page: int = 1, page_size: int = 25, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    source_ids = [row.id for row in session.scalars(select(DataSource).where(DataSource.organisation_id == user.organisation_id)).all()]
    query = select(IngestionBatch).where(IngestionBatch.data_source_id.in_(source_ids or ["none"])).order_by(IngestionBatch.created_at.desc())
    return _page(query, session, page, page_size)


@router.get("/ingestion-batches/{batch_id}")
def batch_detail(batch_id: str, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    batch = _owned_batch(session, user, batch_id)
    rejected = session.scalars(select(RejectedRecord).where(RejectedRecord.batch_id == batch.id).order_by(RejectedRecord.row_number)).all()
    return {**_public(batch), "rejected": [_public(row) for row in rejected]}


@router.get("/ingestion-batches/{batch_id}/rejected")
def rejected_download(batch_id: str, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    batch = _owned_batch(session, user, batch_id)
    rows = session.scalars(select(RejectedRecord).where(RejectedRecord.batch_id == batch.id)).all()
    return {"batch_id": batch.id, "items": [_public(row) for row in rows]}


@router.post("/reconciliations")
def start_reconciliation(body: JobBody, request: Request, user: User = Depends(require("reconcile")), session: Session = Depends(get_db)):
    return _run_job(body, request, user, session)


@router.post("/jobs/reconciliation")
def job_reconciliation(body: JobBody, request: Request, user: User = Depends(require("reconcile")), session: Session = Depends(get_db)):
    return _run_job(body, request, user, session)


def _run_job(body: JobBody, request: Request, user: User, session: Session):
    settings = get_settings()
    try:
        run = run_reconciliation(
            session,
            organisation_id=user.organisation_id,
            actor_id=user.id,
            period_start=body.period_start,
            period_end=body.period_end,
            as_of=settings.demo_as_of,
            force=body.force,
            request_id=request_id(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "invalid_period", "message": str(exc)}) from exc
    return _public(run)


@router.get("/reconciliations")
def reconciliation_runs(page: int = 1, page_size: int = 25, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(ReconciliationRun).where(ReconciliationRun.organisation_id == user.organisation_id).order_by(ReconciliationRun.created_at.desc())
    return _page(query, session, page, page_size)


@router.get("/reconciliations/{run_id}")
def reconciliation_detail(run_id: str, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    run = session.get(ReconciliationRun, run_id)
    if run is None or run.organisation_id != user.organisation_id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Reconciliation run not found"})
    return _public(run)


@router.get("/reconciliations/{run_id}/matches")
def reconciliation_matches(
    run_id: str,
    outcome: str | None = None,
    stage: str | None = None,
    page: int = 1,
    page_size: int = 25,
    user: User = Depends(require("read")),
    session: Session = Depends(get_db),
):
    run = session.get(ReconciliationRun, run_id)
    if run is None or run.organisation_id != user.organisation_id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Reconciliation run not found"})
    query = select(ReconciliationMatch).where(ReconciliationMatch.run_id == run.id).order_by(ReconciliationMatch.stage, ReconciliationMatch.rule_code)
    if outcome:
        query = query.where(ReconciliationMatch.outcome == outcome)
    if stage:
        query = query.where(ReconciliationMatch.stage == stage)
    page_data = _page(query, session, page, page_size)
    for item in page_data["items"]:
        members = session.scalars(select(ReconciliationMatchMember).where(ReconciliationMatchMember.match_id == item["id"])).all()
        item["members"] = [_public(member) for member in members]
    return page_data


@router.get("/reconciliation-rules")
def rules(user: User = Depends(require("read")), session: Session = Depends(get_db)):
    ensure_rule_catalogue(session, user.organisation_id)
    rows = session.scalars(select(ReconciliationRule).where(ReconciliationRule.organisation_id == user.organisation_id).order_by(ReconciliationRule.priority)).all()
    session.commit()
    return {"items": [_public(row) for row in rows]}


@router.put("/reconciliation-rules/{code}")
def update_rule(code: str, body: RuleBody, request: Request, user: User = Depends(require("rules")), session: Session = Depends(get_db)):
    ensure_rule_catalogue(session, user.organisation_id)
    row = session.scalar(select(ReconciliationRule).where(ReconciliationRule.organisation_id == user.organisation_id, ReconciliationRule.code == code))
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Rule not found"})
    before = {"name": row.name, "priority": row.priority, "is_active": row.is_active, "parameters": row.parameters}
    if body.name is not None:
        row.name = body.name
    if body.priority is not None:
        row.priority = body.priority
    if body.is_active is not None:
        row.is_active = body.is_active
    if body.parameters is not None:
        row.parameters = body.parameters
    record_audit(
        session,
        organisation_id=user.organisation_id,
        actor_id=user.id,
        action="reconciliation_rule.updated",
        entity_type="reconciliation_rule",
        entity_id=row.id,
        summary={"code": code, "before": before, "after": {"name": row.name, "priority": row.priority, "is_active": row.is_active, "parameters": row.parameters}},
        reason=body.reason,
        request_id=request_id(request),
    )
    session.commit()
    session.refresh(row)
    return _public(row)


@router.get("/exceptions")
def exceptions(
    page: int = 1,
    page_size: int = 25,
    classification: str | None = None,
    root_cause: str | None = None,
    workflow_status: str | None = None,
    currency: str | None = None,
    scenario_id: str | None = None,
    revenue_only: bool = False,
    user: User = Depends(require("read")),
    session: Session = Depends(get_db),
):
    query = select(ReconciliationException).where(ReconciliationException.organisation_id == user.organisation_id).order_by(ReconciliationException.priority_score.desc())
    if classification:
        query = query.where(ReconciliationException.classification == classification)
    if root_cause:
        query = query.where(ReconciliationException.root_cause == root_cause)
    if workflow_status:
        query = query.where(ReconciliationException.workflow_status == workflow_status)
    if currency:
        query = query.where(ReconciliationException.currency == currency.upper())
    if scenario_id:
        query = query.where(ReconciliationException.scenario_id == scenario_id)
    if revenue_only:
        query = query.where(ReconciliationException.counts_as_revenue_exposure.is_(True))
    return _page(query, session, page, page_size)


@router.get("/exceptions/{exception_id}")
def exception_detail(exception_id: str, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    case = _owned_case(session, user, exception_id)
    comments = session.scalars(select(ExceptionComment).where(ExceptionComment.exception_id == case.id).order_by(ExceptionComment.created_at)).all()
    history = session.scalars(select(ExceptionStatusHistory).where(ExceptionStatusHistory.exception_id == case.id).order_by(ExceptionStatusHistory.created_at)).all()
    return {**_public(case), "comments": [_public(row) for row in comments], "history": [_public(row) for row in history]}


@router.post("/exceptions/{exception_id}/comments")
def comment(exception_id: str, body: CommentBody, request: Request, user: User = Depends(require("investigate")), session: Session = Depends(get_db)):
    case = _owned_case(session, user, exception_id)
    add_comment(session, case, user.id, body.body, request_id(request))
    return {"status": "recorded"}


@router.post("/exceptions/{exception_id}/transition")
def transition_route(exception_id: str, body: TransitionBody, request: Request, user: User = Depends(require("investigate")), session: Session = Depends(get_db)):
    case = _owned_case(session, user, exception_id)
    try:
        updated = transition(session, case, user.id, body.status, body.reason, request_id(request))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "invalid_transition", "message": str(exc)}) from exc
    return _public(updated)


@router.get("/revenue-assurance")
def revenue(user: User = Depends(require("read")), session: Session = Depends(get_db)):
    return revenue_summary(session, user.organisation_id)


@router.post("/migrations")
def migrate(body: MigrationBody, request: Request, user: User = Depends(require("migrate")), session: Session = Depends(get_db)):
    run = start_migration(
        session,
        organisation_id=user.organisation_id,
        actor_id=user.id,
        name=body.name,
        rows=body.rows,
        field_map=body.field_map,
        dry_run=body.dry_run,
        request_id=request_id(request),
    )
    return _public(run)


@router.get("/migrations")
def migration_list(page: int = 1, page_size: int = 25, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(MigrationRun).where(MigrationRun.organisation_id == user.organisation_id).order_by(MigrationRun.created_at.desc())
    return _page(query, session, page, page_size)


@router.get("/migrations/{migration_id}")
def migration_detail(migration_id: str, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    run = session.get(MigrationRun, migration_id)
    if run is None or run.organisation_id != user.organisation_id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Migration not found"})
    return _public(run)


@router.post("/migrations/{migration_id}/rollback")
def migration_rollback(migration_id: str, request: Request, user: User = Depends(require("migrate")), session: Session = Depends(get_db)):
    run = session.get(MigrationRun, migration_id)
    if run is None or run.organisation_id != user.organisation_id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Migration not found"})
    try:
        updated = rollback_migration(session, run, user.id, request_id(request))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "rollback_rejected", "message": str(exc)}) from exc
    return _public(updated)


@router.get("/warehouse")
def warehouse(user: User = Depends(require("read")), session: Session = Depends(get_db)):
    return {"items": catalogue(session), "sql_execution": False}


@router.get("/warehouse/{table_name}")
def warehouse_preview(table_name: str, limit: int = 25, offset: int = 0, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    try:
        return preview(session, table_name, min(limit, 100), max(offset, 0))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "unknown_dataset", "message": str(exc)}) from exc


@router.get("/reports/templates")
def report_templates(period_start: date = date(2026, 1, 1), period_end: date = date(2026, 4, 30), user: User = Depends(require("read")), session: Session = Depends(get_db)):
    return reporting_context(session, user.organisation_id, period_start, period_end)


@router.post("/reports")
def create_report(body: ReportBody, request: Request, user: User = Depends(require("report")), session: Session = Depends(get_db)):
    try:
        report = generate_report(
            session,
            organisation_id=user.organisation_id,
            actor_id=user.id,
            report_type=body.report_type,
            period_start=body.period_start,
            period_end=body.period_end,
            export_dir=get_settings().export_dir,
            request_id=request_id(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "invalid_report", "message": str(exc)}) from exc
    return _public(report)


@router.get("/reports")
def reports(page: int = 1, page_size: int = 25, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(ReportingRun).where(ReportingRun.organisation_id == user.organisation_id).order_by(ReportingRun.created_at.desc())
    return _page(query, session, page, page_size)


@router.get("/reports/{report_id}")
def report_detail(report_id: str, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    report = _owned_report(session, user, report_id)
    return _public(report)


@router.get("/reports/{report_id}/download")
def report_download(report_id: str, export_format: str = Query("csv", alias="format"), user: User = Depends(require("read")), session: Session = Depends(get_db)):
    report = _owned_report(session, user, report_id)
    path = (report.output_paths or {}).get(export_format)
    if not path:
        raise HTTPException(status_code=404, detail={"code": "missing_export", "message": "That export was not produced"})
    media = {"csv": "text/csv", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf"}
    return FileResponse(path, media_type=media.get(export_format, "application/octet-stream"), filename=f"{report.report_type}.{export_format}")


@router.post("/reports/{report_id}/approve")
def report_approve(report_id: str, request: Request, user: User = Depends(require("approve")), session: Session = Depends(get_db)):
    report = _owned_report(session, user, report_id)
    try:
        updated = approve_report(session, report, user.id, request_id(request))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "approval_rejected", "message": str(exc)}) from exc
    return _public(updated)


@router.post("/jobs/retention")
def job_retention(request: Request, user: User = Depends(require("rules")), session: Session = Depends(get_db)):
    settings = get_settings()
    return apply_retention(
        session,
        organisation_id=user.organisation_id,
        actor_id=user.id,
        upload_dir=settings.upload_dir,
        export_dir=settings.export_dir,
        request_id=request_id(request),
    )


@router.post("/jobs/reporting")
def job_reporting(body: ReportBody, request: Request, user: User = Depends(require("report")), session: Session = Depends(get_db)):
    return create_report(body, request, user, session)


@router.get("/trades")
def trades(page: int = 1, page_size: int = 25, status: str | None = None, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(TradeRecord).where(TradeRecord.organisation_id == user.organisation_id).order_by(TradeRecord.trade_date, TradeRecord.external_id)
    if status:
        query = query.where(TradeRecord.status == status)
    return _page(query, session, page, page_size)


@router.get("/trades/summary")
def trade_summary(user: User = Depends(require("read")), session: Session = Depends(get_db)):
    trades = session.scalars(select(TradeRecord).where(TradeRecord.organisation_id == user.organisation_id)).all()
    instruments = {row.id: row for row in session.scalars(select(Instrument)).all()}
    settlements = session.scalars(select(TradeSettlement)).all()
    by_status: dict[str, int] = {}
    by_class: dict[str, dict[str, Decimal]] = {}
    for row in trades:
        by_status[row.status] = by_status.get(row.status, 0) + 1
        asset = instruments[row.instrument_id].asset_class if row.instrument_id in instruments else "unknown"
        by_class.setdefault(asset, {})
        by_class[asset][row.currency] = by_class[asset].get(row.currency, Decimal("0")) + row.notional
    failed = [row for row in settlements if row.status == "failed"]
    delayed = [row for row in trades if row.status == "delayed"]
    return {
        "trade_count": len(trades),
        "by_status": by_status,
        "notional_by_asset_class": [
            {"asset_class": asset, "currency": currency, "notional": amount}
            for asset, currencies in sorted(by_class.items())
            for currency, amount in sorted(currencies.items())
        ],
        "failed_settlements": len(failed),
        "delayed_trades": len(delayed),
        "settlement_completion_rate_basis": "Settled trades divided by all synthetic trades. This is not an exchange submission.",
        "settlement_completion_rate": None if not trades else Decimal(by_status.get("settled", 0)) / Decimal(len(trades)),
    }


@router.get("/audit-events")
def audit(page: int = 1, page_size: int = 50, action: str | None = None, user: User = Depends(require("read")), session: Session = Depends(get_db)):
    query = select(AuditEvent).where(AuditEvent.organisation_id == user.organisation_id).order_by(AuditEvent.created_at.desc())
    if action:
        query = query.where(AuditEvent.action == action)
    return _page(query, session, page, page_size)


@router.get("/settings")
def get_settings_route(user: User = Depends(require("read")), session: Session = Depends(get_db)):
    ensure_rule_catalogue(session, user.organisation_id)
    rows = session.scalars(select(AppSetting).where(AppSetting.organisation_id == user.organisation_id)).all()
    contracts = session.scalars(select(FeeContract).join(FinancialAccount, FinancialAccount.id == FeeContract.account_id).where(FinancialAccount.organisation_id == user.organisation_id)).all()
    accounts = session.scalars(select(FinancialAccount).where(FinancialAccount.organisation_id == user.organisation_id).order_by(FinancialAccount.code)).all()
    account_by_id = {row.id: row for row in accounts}
    fee_rows = []
    for contract in contracts:
        account = account_by_id.get(contract.account_id)
        fee_rows.append({**_public(contract), "account_code": account.code if account else "", "account_name": account.name if account else ""})
    session.commit()
    return {
        "settings": [_public(row) for row in rows],
        "fee_contracts": fee_rows,
        "accounts": [_public(row) for row in accounts],
        "rules": [_public(row) for row in session.scalars(select(ReconciliationRule).where(ReconciliationRule.organisation_id == user.organisation_id).order_by(ReconciliationRule.priority)).all()],
        "templates": TEMPLATES,
    }


@router.put("/settings/{key}")
def update_setting(key: str, body: SettingBody, request: Request, user: User = Depends(require("rules")), session: Session = Depends(get_db)):
    if key not in {"tolerance", "reporting", "retention"}:
        raise HTTPException(status_code=404, detail={"code": "unknown_setting", "message": "Unknown setting"})
    row = session.scalar(select(AppSetting).where(AppSetting.organisation_id == user.organisation_id, AppSetting.key == key))
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "unknown_setting", "message": "Unknown setting"})
    before = row.value
    row.value = body.value
    row.updated_by = user.id
    record_audit(
        session,
        organisation_id=user.organisation_id,
        actor_id=user.id,
        action="settings.updated",
        entity_type="app_setting",
        entity_id=row.id,
        summary={"key": key, "before": before, "after": body.value},
        reason=body.reason,
        request_id=request_id(request),
    )
    session.commit()
    session.refresh(row)
    return _public(row)


@router.get("/users")
def users(user: User = Depends(require("admin")), session: Session = Depends(get_db)):
    rows = session.scalars(select(User).where(User.organisation_id == user.organisation_id).order_by(User.email)).all()
    return {"items": [{**_public(row), "roles": _roles(row)} for row in rows]}


def _owned_batch(session: Session, user: User, batch_id: str) -> IngestionBatch:
    batch = session.get(IngestionBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Batch not found"})
    source = session.get(DataSource, batch.data_source_id)
    if source is None or source.organisation_id != user.organisation_id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Batch not found"})
    return batch


def _owned_case(session: Session, user: User, exception_id: str) -> ReconciliationException:
    case = session.get(ReconciliationException, exception_id)
    if case is None or case.organisation_id != user.organisation_id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Exception not found"})
    return case


def _owned_report(session: Session, user: User, report_id: str) -> ReportingRun:
    report = session.get(ReportingRun, report_id)
    if report is None or report.organisation_id != user.organisation_id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Report not found"})
    return report
