"""Company-scoped internal advisor requests; no external notification or CRM writes."""
import re
import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models.audit_log import AuditLog
from app.models.customer import Customer
from app.models.user import User
from app.schemas.agent_tools import AgentToolResponse

TOOL_NAME = "request_company_advisor"
ACTION = "COMPANY_ADVISOR_REQUEST_RECORDED"
RESOURCE = "company_advisor_request"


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


def list_requests(db: Session, company_id: uuid.UUID, limit: int):
    # Company is derived from the current authenticated staff account. The
    # immutable original company scope AND current requester scope must match.
    rows = db.execute(select(AuditLog.id, AuditLog.timestamp, AuditLog.user_id).join(
        User, AuditLog.user_id == User.id).where(
        AuditLog.action == ACTION, AuditLog.resource_type == RESOURCE,
        AuditLog.resource_id == str(company_id), AuditLog.user_role == "customer",
        User.company_id == company_id, User.role == "customer", User.is_active.is_(True)
    ).order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).limit(limit)).all()
    return [{"ticket_id": "COMPANY-HANDOFF-" + row.id.hex.upper(),
             "recorded_at": row.timestamp, "requester_user_id": row.user_id,
             "status": "recorded", "notification_sent": False} for row in rows]
