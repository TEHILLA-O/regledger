"""Append-only audit helper.

Callers pass a safe summary. Passwords, tokens, and raw credentials are not
accepted parameters, so they cannot land in the log by accident.
"""

from sqlalchemy.orm import Session

from app.models.reconciliation import AuditEvent


def record_audit(
    session: Session,
    *,
    organisation_id: str | None,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None,
    summary: dict | None = None,
    reason: str | None = None,
    request_id: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        organisation_id=organisation_id,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        change_summary=summary or {},
        reason=reason,
        request_id=request_id,
    )
    session.add(event)
    return event
