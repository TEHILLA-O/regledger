"""Investigation transitions.

Write-off is a human decision. It is the only path that records a confirmed loss,
and it is refused for timing gaps, fees, refunds, and other non-revenue items.
"""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.reconciliation import ExceptionComment, ExceptionStatusHistory, ReconciliationException
from app.services.audit_service import record_audit

ALLOWED = {"open", "under_investigation", "resolved", "written_off"}


def add_comment(session: Session, case: ReconciliationException, author_id: str | None, body: str, request_id: str | None) -> None:
    session.add(ExceptionComment(exception_id=case.id, author_id=author_id, body=body.strip()))
    record_audit(
        session,
        organisation_id=case.organisation_id,
        actor_id=author_id,
        action="exception.commented",
        entity_type="reconciliation_exception",
        entity_id=case.id,
        summary={"case_key": case.case_key},
        request_id=request_id,
    )
    session.commit()


def transition(
    session: Session,
    case: ReconciliationException,
    actor_id: str | None,
    to_status: str,
    reason: str,
    request_id: str | None,
) -> ReconciliationException:
    if to_status not in ALLOWED:
        raise ValueError("Unsupported workflow status")
    if not reason.strip():
        raise ValueError("A reason is required")
    if to_status == "written_off" and not case.counts_as_revenue_exposure:
        raise ValueError(
            "Only potential revenue exposure can be written off as a confirmed loss. "
            "Resolve timing differences, fees, refunds, and review items instead."
        )
    previous = case.workflow_status
    case.workflow_status = to_status
    case.human_touched = True
    case.resolution_reason = reason.strip()
    case.updated_at = datetime.now(timezone.utc)
    if to_status == "written_off":
        case.classification = "confirmed_loss"
        case.counts_as_confirmed_loss = True
        case.counts_as_revenue_exposure = False
        if case.amount_at_risk == 0:
            case.amount_at_risk = abs(case.difference)
    session.add(
        ExceptionStatusHistory(
            exception_id=case.id,
            from_status=previous,
            to_status=to_status,
            actor_id=actor_id,
            reason=reason.strip(),
        )
    )
    record_audit(
        session,
        organisation_id=case.organisation_id,
        actor_id=actor_id,
        action="exception.transition",
        entity_type="reconciliation_exception",
        entity_id=case.id,
        summary={"from": previous, "to": to_status, "case_key": case.case_key, "amount_at_risk": format(Decimal(case.amount_at_risk), "f")},
        reason=reason.strip(),
        request_id=request_id,
    )
    session.commit()
    session.refresh(case)
    return case
