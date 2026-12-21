"""Conservative voice authorization for tenant visit requests, not bookings."""
import re
import uuid
from datetime import date
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.core.config import settings
from app.models import Customer
from app.schemas.agent_tools import AgentToolResponse
from app.api.v1.company_visits import VisitInput, persist_visit

TOOL_NAME = "request_company_site_visit"
CONFIRMATION = "I confirm a site visit request for property IDENTIFIER on YYYY-MM-DD"


def eligible_catalogue(dataset):
    return (dataset is not None and dataset.is_active is True and dataset.status == 'active'
            and ' '.join((dataset.domain_name or '').casefold().replace('-', ' ').split()) in {'real estate', 'property', 'real estate property'}
            and bool(dataset.display_identifier) and dataset.display_identifier in (dataset.approved_fields or []))


def parse_confirmation(text):
    # Preserve identifier case. Reject appended instructions, quotes, conditions, negation and vague yes.
    if not isinstance(text, str) or len(text) > 240:
        return None
    match = re.fullmatch(r'I confirm a site visit request for property ([A-Za-z0-9][A-Za-z0-9._-]{0,127}) on ([0-9]{4}-[0-9]{2}-[0-9]{2})\.?', text.strip(), re.IGNORECASE | re.ASCII)
    if not match:
        return None
    try:
        return match[1], date.fromisoformat(match[2])
    except ValueError:
        return None


def tool_spec():
    return {"toolSpec": {"name": TOOL_NAME,
        "description": "Record a site visit request only after the customer says exactly: " + CONFIRMATION + ". Ask them to repeat the complete property identifier and date in this confirmation, never confirm on their behalf. No model arguments, no booking or time slot.",
        "inputSchema": {"json": {"type": "object", "properties": {}, "required": []}}}}


def rejected(message=None):
    return AgentToolResponse(tool_name=TOOL_NAME, success=False,
        error_message=message or "No visit request recorded. Explicitly confirm the property identifier and date: " + CONFIRMATION + ".",
        data={"saved": False, "booking_confirmed": False, "notification_sent": False},
        anti_hallucination_guidance="Do not claim any visit request, booking, slot or notification was confirmed. If storage outcome is uncertain, ask customer to check request history before retrying.")


def record_request(db, *, user_id, customer_id, company_id, event_id, session_verified, text):
    parsed = parse_confirmation(text)
    if (not parsed or not isinstance(db, Session) or session_verified is not True
            or getattr(settings, 'DRY_RUN_TEST_MODE', False)
            or not all(isinstance(v, uuid.UUID) for v in (user_id, customer_id, company_id, event_id))):
        return rejected()
    try:
        customer = db.get(Customer, customer_id)
        if customer is None:
            return rejected("Verified company customer required.")
        identifier, preferred_date = parsed
        row = persist_visit(VisitInput(client_request_id=event_id, property_identifier=identifier,
            preferred_date=preferred_date, confirmed_request=True), customer, db,
            expected_scope=(user_id, company_id))
        if row.booking_confirmed:
            return AgentToolResponse(tool_name=TOOL_NAME, success=False,
                error_message='This request already has a reservation. Check your visit request history for current appointment status.',
                data={'saved': False, 'notification_sent': False},
                anti_hallucination_guidance='No new visit request was recorded. Do not assert that an existing appointment was cancelled or is unconfirmed. Direct the customer to request history.')
        if row.status != 'requested':
            return rejected("This request is no longer active. Check your visit request history.")
        return AgentToolResponse(tool_name=TOOL_NAME, success=True,
            data={"saved": True, "request_id": str(row.id), "property_identifier": row.property_identifier,
                  "preferred_date": row.preferred_date.isoformat(), "status": "requested",
                  "booking_confirmed": False, "notification_sent": False,
                  "customer_message": "Your site visit request was recorded. No appointment or time slot has been confirmed."},
            anti_hallucination_guidance="Confirm only the recorded request, its identifier and preferred date. Never imply a reserved time slot, appointment, CRM lead or notification.")
    except HTTPException as exc:
        db.rollback()
        if exc.status_code in (403, 404, 409, 422):
            return rejected(str(exc.detail))
        return rejected("Visit request storage outcome is uncertain. Check your request history before retrying.")
    except Exception:
        db.rollback()
        return rejected("Visit request storage outcome is uncertain. Check your request history before retrying.")
