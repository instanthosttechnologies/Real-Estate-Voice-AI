from typing import Optional

from app.api.deps import get_current_customer, get_platform_customer, get_verified_platform_customer
from app.db.session import get_db
from app.models.customer import Customer
from app.models.lead import Lead
from app.models.site_visit import SiteVisit
from app.models.appointment import Appointment
from app.services.real_estate.appointment_booking_service import ensure_appointment_schema
from app.api.v1.appointments import AppointmentSchema
from app.schemas.customer import (
    CustomerLeadResponse,
    CustomerProfileResponse,
    CustomerRequirementUpdateRequest,
    CustomerSiteVisitResponse,
)
from app.services.real_estate.priority import calculate_lead_priority
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import Any

from app.services.multilingual_pdf import (
    build_conversation_pdf_bytes,
    build_unicode_site_visit_pdf_bytes,
    safe_filename_part,
)

router = APIRouter(prefix="/customer", tags=["Customer Portal"])


@router.get("/properties/{project_identifier}/images")
def get_project_images(project_identifier: str):
    """Return verified official images linked to this exact project ID, if available."""
    from app.services.real_estate.demo_dataset import DemoDatasetService
    demo_svc = DemoDatasetService.get_instance()
    res = demo_svc.get_property_images(project_identifier)
    return res


@router.get("/profile", response_model=CustomerProfileResponse)
def get_customer_profile(
    current_customer: Customer = Depends(get_current_customer),
):
    # OTP verification check
    if not current_customer.is_verified:
        raise HTTPException(
            status_code=403,
            detail="OTP verification is required to access the customer profile.",
        )

    return current_customer


@router.get("/leads", response_model=list[CustomerLeadResponse])
def list_customer_leads(
    current_customer: Customer = Depends(get_platform_customer),
    db: Session = Depends(get_db),
):
    """Returns the authenticated customer's own lead records only (if verified)."""
    if not current_customer.is_verified:
        return []
    leads = (
        db.execute(
            select(Lead)
            .where(Lead.customer_id == current_customer.id)
            .order_by(Lead.created_at.desc())
        )
        .scalars()
        .all()
    )
    return leads


@router.get("/requirements", response_model=Optional[CustomerLeadResponse])
def get_customer_requirements(
    current_customer: Customer = Depends(get_platform_customer),
    db: Session = Depends(get_db),
):
    """Returns the customer's most recent submitted requirements (if verified)."""
    if not current_customer.is_verified:
        return None
    latest_lead = (
        db.execute(
            select(Lead)
            .where(Lead.customer_id == current_customer.id)
            .order_by(Lead.created_at.desc())
        )
        .scalars()
        .first()
    )
    return latest_lead


@router.put("/requirements", response_model=CustomerLeadResponse)
def update_customer_requirements(
    req: CustomerRequirementUpdateRequest,
    current_customer: Customer = Depends(get_verified_platform_customer),
    db: Session = Depends(get_db),
):
    """
    Updates or registers customer requirements.
    Re-evaluates priority score and priority reason deterministically.
    """
    # Check if a lead exists to update, else create new
    lead = (
        db.execute(
            select(Lead)
            .where(Lead.customer_id == current_customer.id)
            .order_by(Lead.created_at.desc())
        )
        .scalars()
        .first()
    )

    if not lead:
        lead = Lead(customer_id=current_customer.id)
        db.add(lead)

    if req.preferred_location is not None:
        lead.preferred_location = req.preferred_location
    if req.preferred_configuration is not None:
        lead.preferred_config = req.preferred_configuration
    if req.budget_min is not None:
        lead.budget_min = req.budget_min
    if req.budget_max is not None:
        lead.budget_max = req.budget_max

    # Re-evaluate priority
    extracted = ExtractedCustomerRequirements(
        preferred_city=req.preferred_city,
        preferred_location=lead.preferred_location,
        configuration_type=lead.preferred_config,
        budget_min=float(lead.budget_min) if lead.budget_min else None,
        budget_max=float(lead.budget_max) if lead.budget_max else None,
        currency=req.currency or "INR",
        purchase_timeline=req.purchase_timeline,
        required_amenities=req.required_amenities or [],
    )
    eval_res = calculate_lead_priority(extracted)
    lead.lead_priority = eval_res.lead_priority
    lead.notes = (
        f"Score: {eval_res.priority_score}/100. Reason: {eval_res.priority_reason}"
    )

    db.commit()
    db.refresh(lead)
    return lead


@router.get("/site-visits", response_model=list[CustomerSiteVisitResponse])
def list_customer_site_visits(
    current_customer: Customer = Depends(get_platform_customer),
    db: Session = Depends(get_db),
):
    """Returns the authenticated customer's own site visit bookings only (if verified)."""
    if not current_customer.is_verified:
        return []
    visits = (
        db.execute(
            select(SiteVisit)
            .where(SiteVisit.customer_id == current_customer.id)
            .order_by(SiteVisit.scheduled_start.desc())
        )
        .scalars()
        .all()
    )
    return visits


@router.get("/appointments", response_model=list[AppointmentSchema])
def list_customer_appointments(
    current_customer: Customer = Depends(get_platform_customer),
    db: Session = Depends(get_db),
):
    """Returns the authenticated customer's own Property Visit appointments only."""
    if not current_customer.is_verified:
        return []
    ensure_appointment_schema(db)
    appointments = (
        db.execute(
            select(Appointment)
            .where(Appointment.customer_id == current_customer.id)
            .order_by(Appointment.visit_date.desc(), Appointment.created_at.desc())
        )
        .scalars()
        .all()
    )

    return [
        AppointmentSchema.model_validate(appointment).model_copy(
            update={
                "customer_email": getattr(current_customer, "email", None)
            }
        )
        for appointment in appointments
    ]


@router.get("/properties/{project_identifier}/offers")
def get_project_offers(project_identifier: str, db: Session = Depends(get_db)):
    """Retrieves verified promotional offers for a project identifier."""
    from app.services.real_estate.offer_service import OfferService
    return OfferService.get_active_offers_for_project(db, project_identifier)


@router.get("/properties")
def list_customer_properties(
    category: Optional[str] = None,
    city: Optional[str] = None,
    property_type: Optional[str] = None,
    limit: int = 3,
):
    """
    Returns verified Actual_Project listings from the single authoritative master dataset.
    Excludes Portfolio_Summary and Duplicate_Alias records.
    """
    from app.services.real_estate.demo_dataset import DemoDatasetService
    demo_svc = DemoDatasetService.get_instance()
    all_matches = demo_svc.search_properties(
        category=category,
        city=city,
        property_type=property_type,
        limit=1000,
        include_unverified_preview=demo_svc._development_preview_enabled(),
    )
    results = all_matches[:limit]
    return {
        "total_matching_results": len(all_matches),
        "total_available_projects": len(all_matches),
        "returned_count": len(results),
        "properties": results,
    }


class ConversationPdfRequest(BaseModel):
    entries: list[dict[str, Any]] = Field(default_factory=list)
    session_id: Optional[str] = None
    started_at: Optional[str] = None
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    customer_email: Optional[str] = None


class SiteVisitPdfRequest(BaseModel):
    id: Optional[str] = None
    visiting_id: Optional[str] = None
    property_name: Optional[str] = None
    project_name: Optional[str] = None
    property_address: Optional[str] = None
    city: Optional[str] = None
    customer_name: Optional[str] = None
    contact_number: Optional[str] = None
    customer_email: Optional[str] = None
    email: Optional[str] = None
    visit_date: Optional[str] = None
    visit_time: Optional[str] = None
    assigned_agent: Optional[str] = None
    appointment_type: Optional[str] = None
    booking_status: Optional[str] = None
    status: Optional[str] = None
    customer_notes: Optional[str] = None


def _pdf_response(pdf_bytes: bytes, filename: str) -> Response:
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/pdf/conversation")
def export_conversation_pdf(
    payload: ConversationPdfRequest,
    current_customer: Customer = Depends(get_verified_platform_customer),
):
    """Export the authenticated customer's conversation transcript as a Unicode-safe PDF."""
    try:
        pdf_bytes = build_conversation_pdf_bytes(
            entries=payload.entries,
            session_id=payload.session_id,
            started_at=payload.started_at,
            customer_name=payload.customer_name or getattr(current_customer, "full_name", None),
            customer_phone=payload.customer_phone or getattr(current_customer, "phone", None),
            customer_email=payload.customer_email or getattr(current_customer, "email", None),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    safe_ref = safe_filename_part(payload.session_id or "conversation", "conversation")
    return _pdf_response(pdf_bytes, f"conversation-{safe_ref}.pdf")


@router.post("/pdf/site-visit")
def export_site_visit_pdf(
    payload: SiteVisitPdfRequest,
    current_customer: Customer = Depends(get_verified_platform_customer),
    db: Session = Depends(get_db),
):
    """Export an authoritative persisted appointment/site visit pass as a Unicode-safe PDF.

    Security invariant: never fabricate a confirmed booking document from client-supplied
    fields alone. A valid persisted Appointment ID or Visiting ID owned by the authenticated
    customer is strictly required.
    """
    import uuid as _uuid
    ensure_appointment_schema(db)

    if not payload.id and not payload.visiting_id:
        raise HTTPException(
            status_code=400,
            detail="A valid appointment id or visiting_id is required.",
        )

    existing_appt: Optional[Appointment] = None
    if payload.id:
        try:
            _parsed_id = _uuid.UUID(str(payload.id))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid appointment id format.") from exc
        existing_appt = db.execute(
            select(Appointment).where(Appointment.id == _parsed_id)
        ).scalars().first()
    elif payload.visiting_id:
        existing_appt = db.execute(
            select(Appointment).where(Appointment.visiting_id == str(payload.visiting_id).strip())
        ).scalars().first()

    if existing_appt is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")

    if str(existing_appt.customer_id) != str(current_customer.id):
        raise HTTPException(
            status_code=403,
            detail="You are not authorized to download another customer's appointment PDF.",
        )

    booking = {
        "visiting_id": existing_appt.visiting_id,
        "property_name": existing_appt.property_name,
        "property_address": existing_appt.property_address,
        "city": existing_appt.city,
        "customer_name": existing_appt.customer_name,
        "contact_number": existing_appt.contact_number,
        "customer_email": getattr(current_customer, "email", None),
        "visit_date": existing_appt.visit_date,
        "visit_time": existing_appt.visit_time,
        "assigned_agent": existing_appt.assigned_agent,
        "appointment_type": existing_appt.appointment_type,
        "booking_status": existing_appt.booking_status,
        "customer_notes": existing_appt.customer_notes,
    }
    pdf_bytes = build_unicode_site_visit_pdf_bytes(booking)
    safe_id = safe_filename_part(booking.get("visiting_id") or "visit", "visit")
    return _pdf_response(pdf_bytes, f"Visitor_Pass_{safe_id}.pdf")


@router.get("/appointments/{appointment_id}/pdf")
def export_customer_appointment_pdf(
    appointment_id: str,
    current_customer: Customer = Depends(get_verified_platform_customer),
    db: Session = Depends(get_db),
):
    """Download the authenticated customer's persisted appointment confirmation as a Unicode PDF."""
    import uuid as _uuid
    ensure_appointment_schema(db)
    try:
        parsed_appt_id = _uuid.UUID(str(appointment_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Appointment not found.") from exc
    appt = db.execute(
        select(Appointment).where(Appointment.id == parsed_appt_id)
    ).scalars().first()
    if appt is None:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    if str(appt.customer_id) != str(current_customer.id):
        raise HTTPException(
            status_code=403,
            detail="You are not authorized to download another customer's appointment PDF.",
        )
    pdf_bytes = build_unicode_site_visit_pdf_bytes(
        {
            "visiting_id": appt.visiting_id,
            "property_name": appt.property_name,
            "property_address": appt.property_address,
            "city": appt.city,
            "customer_name": appt.customer_name,
            "contact_number": appt.contact_number,
            "customer_email": getattr(current_customer, "email", None),
            "visit_date": appt.visit_date,
            "visit_time": appt.visit_time,
            "assigned_agent": appt.assigned_agent,
            "appointment_type": appt.appointment_type,
            "booking_status": appt.booking_status,
            "customer_notes": appt.customer_notes,
        }
    )
    safe_id = safe_filename_part(appt.visiting_id or appt.id, "appointment")
    return _pdf_response(pdf_bytes, f"Visitor_Pass_{safe_id}.pdf")


