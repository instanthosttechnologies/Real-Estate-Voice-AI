"""Company-scoped internal advisor requests; no external notification or CRM writes."""
import re
import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models.audit_log import AuditLog
from app.models.customer import Customer
from app.models.user import User
from app.schemas.agent_tools import AgentToolResponse

TOOL_NAME = "request_company_advisor"
ACTION = "COMPANY_ADVISOR_REQUEST_RECORDED"
RESOURCE = "company_advisor_request"
ACK_ACTION = "COMPANY_ADVISOR_REQUEST_ACKNOWLEDGED"
ACK_NAMESPACE = uuid.UUID("fa35a72f-27cd-4f66-bf53-2d91a83bc9ef")


class AdvisorAcknowledgementError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


def explicit_advisor_request(text: str) -> bool:
    # Conservative, complete utterance match: never accept a quoted, negated,
    # conditional, or merely informational request as authorization.
    if not isinstance(text, str) or len(text) > 200:
        return False
    normalized = " ".join(text.lower().strip().rstrip(".!?").split())
    return bool(re.fullmatch(
        r"(?:please )?(?:(?:i (?:want|would like) to |can i |may i |could i |let me )?(?:speak|talk) (?:to|with) (?:a |the )?(?:human (?:advisor|agent|representative)|human|advisor)|(?:connect|transfer) me (?:to|with) (?:a |the )?(?:human (?:advisor|agent|representative)|human|advisor)|request (?:a |an )?(?:human )?advisor)(?: please)?", normalized))


def tool_spec():
    return {"toolSpec": {"name": TOOL_NAME,
        "description": "Record an internal request for a human advisor only after the customer explicitly asks to speak to one. No booking, email, phone transfer or callback guarantee. The server supplies identity; no arguments.",
        "inputSchema": {"json": {"type": "object", "properties": {}, "required": []}}}}


def rejected(message="Your advisor request was not recorded. Please explicitly ask to speak to a human advisor."):
    return AgentToolResponse(tool_name=TOOL_NAME, success=False, error_message=message,
        data={"saved": False, "notification_sent": False, "telephony_bridged": False},
        anti_hallucination_guidance="Do not claim a request was saved, a notification sent or a callback arranged.")


def record_request(db: Session, *, user_id, customer_id, company_id, event_id, session_verified: bool):
    # Only an actual non-proxied SQLAlchemy session may persist a request.
    if (not isinstance(db, Session) or getattr(settings, "DRY_RUN_TEST_MODE", False)
            or session_verified is not True or not all(isinstance(v, uuid.UUID) for v in (user_id, customer_id, company_id, event_id))):
        return rejected("A verified company customer session is required. No advisor request was recorded.")
    try:
        # SQL predicates re-check current membership and verification, rather
        # than trusting model parameters or an earlier cached ORM account.
        authorized = db.execute(select(Customer.id).join(User, Customer.user_id == User.id).where(
            Customer.id == customer_id, Customer.is_verified.is_(True),
            User.id == user_id, User.company_id == company_id,
            User.role == "customer", User.is_active.is_(True))).scalar_one_or_none()
        if authorized is None:
            return rejected("Your company account is no longer authorized. No advisor request was recorded.")
        existing = db.get(AuditLog, event_id)
        ticket = "COMPANY-HANDOFF-" + event_id.hex.upper()
        if existing is not None:
            if (existing.action != ACTION or existing.resource_type != RESOURCE
                    or existing.resource_id != str(company_id) or existing.user_id != user_id
                    or (existing.meta_info or {}).get("customer_id") != str(customer_id)):
                return rejected("The advisor request could not be verified.")
        else:
            db.add(AuditLog(id=event_id, user_id=user_id, user_role="customer", action=ACTION,
                resource_type=RESOURCE, resource_id=str(company_id), timestamp=datetime.now(timezone.utc),
                meta_info={"ticket_id": ticket, "customer_id": str(customer_id),
                           "notification_sent": False, "telephony_bridged": False}))
            db.commit()
        return AgentToolResponse(tool_name=TOOL_NAME, success=True,
            data={"handoff_ticket_id": ticket, "status": "recorded", "saved": True,
                  "notification_sent": False, "telephony_bridged": False,
                  "customer_message": "Your internal advisor request has been recorded. A notification or callback has not been confirmed."},
            anti_hallucination_guidance="Confirm only the recorded request and ticket. No notification, live transfer, booking or callback is confirmed.")
    except Exception:
        db.rollback()
        return rejected("The advisor request could not be saved. Please try again.")


def _visible_requests(company_id):
    return select(AuditLog.id, AuditLog.timestamp, AuditLog.user_id).join(
        User, AuditLog.user_id == User.id).where(
        AuditLog.action == ACTION, AuditLog.resource_type == RESOURCE,
        AuditLog.resource_id == str(company_id), AuditLog.user_role == "customer",
        User.company_id == company_id, User.role == "customer", User.is_active.is_(True))


def _ack_id(request_id):
    return uuid.uuid5(ACK_NAMESPACE, str(request_id))


def _valid_ack(event, request_id, company_id):
    return (event is not None and event.id == _ack_id(request_id)
            and event.action == ACK_ACTION and event.resource_type == RESOURCE
            and event.resource_id == str(company_id)
            and event.user_role in ("admin", "super_owner")
            and (event.meta_info or {}).get("request_id") == str(request_id))


def _ticket(row, acknowledged=False):
    return {"ticket_id": "COMPANY-HANDOFF-" + row.id.hex.upper(),
            "recorded_at": row.timestamp, "requester_user_id": row.user_id,
            "status": "acknowledged" if acknowledged else "recorded",
            "notification_sent": False}


def list_requests(db: Session, company_id: uuid.UUID, limit: int):
    # Both original request and current requester must be in the staff namespace.
    rows = db.execute(_visible_requests(company_id).order_by(
        AuditLog.timestamp.desc(), AuditLog.id.desc()).limit(limit)).all()
    if not rows:
        return []
    events = db.scalars(select(AuditLog).where(AuditLog.id.in_([_ack_id(row.id) for row in rows]),
        AuditLog.action == ACK_ACTION, AuditLog.resource_type == RESOURCE,
        AuditLog.resource_id == str(company_id))).all()
    by_id = {event.id: event for event in events}
    return [_ticket(row, _valid_ack(by_id.get(_ack_id(row.id)), row.id, company_id)) for row in rows]


def acknowledge_request(db: Session, *, staff_id, company_id, ticket_id):
    """Append one immutable acknowledgement. Never imply external delivery."""
    if getattr(settings, "DRY_RUN_TEST_MODE", False):
        raise AdvisorAcknowledgementError(409, "Dry-run mode: no acknowledgement recorded.")
    match = re.fullmatch(r"COMPANY-HANDOFF-([0-9A-F]{32})", ticket_id)
    if not match:
        raise AdvisorAcknowledgementError(404, "Advisor request not found.")
    request_id = uuid.UUID(hex=match.group(1))
    event_id = _ack_id(request_id)

    def authorized_request():
        staff_role = db.scalar(select(User.role).where(User.id == staff_id,
            User.company_id == company_id, User.is_active.is_(True),
            User.role.in_(["admin", "super_owner"]))) if company_id is not None else None
        if staff_role is None:
            raise AdvisorAcknowledgementError(403, "A company-scoped staff account is required.")
        row = db.execute(_visible_requests(company_id).where(AuditLog.id == request_id)).one_or_none()
        if row is None:
            raise AdvisorAcknowledgementError(404, "Advisor request not found.")
        return staff_role, row

    try:
        staff_role, row = authorized_request()
        existing = db.get(AuditLog, event_id)
        if existing is not None:
            if not _valid_ack(existing, request_id, company_id):
                raise AdvisorAcknowledgementError(409, "Advisor acknowledgement conflict.")
            return _ticket(row, True)
        db.add(AuditLog(id=event_id, user_id=staff_id, user_role=staff_role,
            action=ACK_ACTION, resource_type=RESOURCE, resource_id=str(company_id),
            timestamp=datetime.now(timezone.utc), meta_info={"request_id": str(request_id),
            "notification_sent": False}))
        try:
            db.commit()
        except IntegrityError:
            # A simultaneous acknowledgement can win the deterministic PK race.
            # Do not report success unless the stored event and current scope match.
            db.rollback()
            _, row = authorized_request()
            if not _valid_ack(db.get(AuditLog, event_id), request_id, company_id):
                raise AdvisorAcknowledgementError(409, "Advisor acknowledgement conflict.")
        return _ticket(row, True)
    except AdvisorAcknowledgementError:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise AdvisorAcknowledgementError(503, "Advisor acknowledgement could not be saved.") from exc
