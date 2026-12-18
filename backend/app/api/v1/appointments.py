from datetime import date, datetime, timedelta, timezone
from typing import Any, List, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_platform_actor, require_platform_role
from app.db.session import get_db
from app.models.appointment import Appointment, AppointmentReminder
from app.models.user import User
from app.services.real_estate.appointment_booking_service import (
    book_appointment as svc_book_appointment,
    cancel_appointment_record as svc_cancel_appointment,
    dispatch_due_reminders as svc_dispatch_due_reminders,
    ensure_appointment_schema,
    reschedule_appointment_record as svc_reschedule_appointment,
    update_appointment_status_record as svc_update_appointment_status,
)
from app.services.real_estate.demo_dataset import DemoDatasetService

router = APIRouter(prefix="/appointments", tags=["Appointments & Calendar"])

ADMIN_APPOINTMENT_ROLES = ["admin", "super_owner", "super_admin", "sales_manager"]

STANDARD_SLOTS = [
    "10:00 AM - 11:00 AM",
    "11:30 AM - 12:30 PM",
    "02:00 PM - 03:00 PM",
    "03:30 PM - 04:30 PM",
    "05:00 PM - 06:00 PM",
]


class AppointmentSchema(BaseModel):
    id: uuid.UUID
    visiting_id: Optional[str] = None
    customer_id: Optional[uuid.UUID] = None
    customer_name: str
    contact_number: Optional[str] = None
    customer_email: Optional[str] = None
    project_id: str
    property_name: str
    property_address: Optional[str] = None
    city: str
    visit_date: date
    visit_time: str
    timezone: str = "Asia/Kolkata"
    appointment_type: str = "In-Person Site Visit"
    booking_status: str = "confirmed"
    conversation_id: Optional[str] = None
    booking_source: str = "AI Voice"
    customer_notes: Optional[str] = None
    assigned_agent: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class AppointmentReminderSchema(BaseModel):
    id: uuid.UUID
    appointment_id: uuid.UUID
    visiting_id: str
    reminder_type: str
    scheduled_for: datetime
    delivery_status: str
    delivered_at: Optional[datetime] = None
    failure_reason: Optional[str] = None
    message: str

    class Config:
        from_attributes = True


class AppointmentListResponse(BaseModel):
    total: int
    items: List[AppointmentSchema]
    active_confirmed_count: int
    rescheduled_count: int
    cancelled_count: int


class CreateAppointmentRequest(BaseModel):
    customer_name: str = Field(..., min_length=1)
    contact_number: Optional[str] = None
    project_id: Optional[str] = None
    property_name: str = Field(..., min_length=1)
    city: Optional[str] = None
    visit_date: date
    visit_time: str = Field(..., min_length=1)
    appointment_type: Optional[str] = "In-Person Site Visit"
    customer_notes: Optional[str] = None
    assigned_agent: Optional[str] = "Senior Property Advisor"
    idempotency_key: Optional[str] = None


class RescheduleAppointmentRequest(BaseModel):
    new_visit_date: date
    new_visit_time: str
    reschedule_reason: Optional[str] = None


class SlotsResponse(BaseModel):
    project_id: str
    property_name: str
    visit_date: date
    all_slots: List[str]
    available_slots: List[str]
    booked_slots: List[str]
    total_available: int


@router.get("", response_model=AppointmentListResponse)
def list_appointments(
    status_filter: Optional[str] = Query(None, alias="status"),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    city: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_admin: User = Depends(require_platform_role(ADMIN_APPOINTMENT_ROLES)),
    db: Session = Depends(get_db),
):
    """
    Lists appointments with rich filtering for the Admin Calendar and Booking Management.
    """
    ensure_appointment_schema(db)
    stmt = select(Appointment)

    if status_filter and status_filter.lower() != "all":
        stmt = stmt.where(Appointment.booking_status == status_filter.lower())

    if date_from:
        stmt = stmt.where(Appointment.visit_date >= date_from)
    if date_to:
        stmt = stmt.where(Appointment.visit_date <= date_to)

    if city:
        stmt = stmt.where(Appointment.city.ilike(f"%{city}%"))

    if search:
        s = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Appointment.visiting_id.ilike(s),
                Appointment.customer_name.ilike(s),
                Appointment.property_name.ilike(s),
                Appointment.contact_number.ilike(s),
            )
        )

    # Count total
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    # Get status breakdown counts
    confirmed_cnt = db.scalar(
        select(func.count(Appointment.id)).where(Appointment.booking_status == "confirmed")
    ) or 0
    rescheduled_cnt = db.scalar(
        select(func.count(Appointment.id)).where(Appointment.booking_status == "rescheduled")
    ) or 0
    cancelled_cnt = db.scalar(
        select(func.count(Appointment.id)).where(Appointment.booking_status == "cancelled")
    ) or 0

    # Sort by visit_date, then created_at desc
    stmt = stmt.order_by(Appointment.visit_date.asc(), Appointment.visit_time.asc()).offset(offset).limit(limit)
    items = db.scalars(stmt).all()

    return AppointmentListResponse(
        total=total,
        items=items,
        active_confirmed_count=confirmed_cnt,
        rescheduled_count=rescheduled_cnt,
        cancelled_count=cancelled_cnt,
    )


@router.get("/reminders", response_model=List[AppointmentReminderSchema])
def list_appointment_reminders(
    delivery_status: Optional[str] = Query(None),
    current_admin: User = Depends(require_platform_role(ADMIN_APPOINTMENT_ROLES)),
    db: Session = Depends(get_db),
):
    """Lists scheduled, delivered, failed, and cancelled admin reminders."""
    ensure_appointment_schema(db)
    stmt = select(AppointmentReminder)
    if delivery_status and delivery_status.lower() != "all":
        stmt = stmt.where(AppointmentReminder.delivery_status == delivery_status.lower())
    stmt = stmt.order_by(AppointmentReminder.scheduled_for.asc())
    return db.scalars(stmt).all()


@router.post("/reminders/dispatch")
def dispatch_appointment_reminders(
    current_admin: User = Depends(require_platform_role(ADMIN_APPOINTMENT_ROLES)),
    db: Session = Depends(get_db),
):
    """Evaluates and delivers due 24h / 1h admin reminders for active appointments."""
    return svc_dispatch_due_reminders(db)


@router.get("/slots", response_model=SlotsResponse)
def get_appointment_slots(
    project_identifier: str = Query(..., description="Project name or ID"),
    target_date: date = Query(..., description="Date to check (YYYY-MM-DD)"),
    actor=Depends(get_platform_actor),
    db: Session = Depends(get_db),
):
    """
    Queries slot availability for a specific project and date with double-booking checks.
    """
    demo_svc = DemoDatasetService.get_instance()
    details = demo_svc.get_property_details(project_identifier)
    proj_id = details["project_id"] if details else project_identifier
    proj_name = details["project_name"] if details else project_identifier

    from app.services.real_estate.appointment_booking_service import (
        get_calendar_availability,
    )

    calendar = get_calendar_availability(
        db,
        proj_id,
        target_date,
    )

    booked_slots = calendar["booked_slots"]
    available_slots = calendar["available_slots"]

    return SlotsResponse(
        project_id=proj_id,
        property_name=proj_name,
        visit_date=target_date,
        all_slots=calendar["all_slots"],
        available_slots=available_slots,
        booked_slots=list(booked_slots),
        total_available=len(available_slots),
    )


@router.post("", response_model=AppointmentSchema, status_code=status.HTTP_201_CREATED)
def create_appointment(
    payload: CreateAppointmentRequest,
    actor=Depends(get_platform_actor),
    db: Session = Depends(get_db),
):
    """
    Creates a new appointment with unique Visiting ID, strict double-booking prevention,
    idempotency key support, and automatic 24h / 1h admin reminder scheduling.
    """
    actor_type, actor_obj = actor
    if actor_type == "customer":
        raise HTTPException(status_code=403, detail="Confirm your visit using the booking verification code in the voice assistant.")
    try:
        return svc_book_appointment(
            db,
            customer_name=actor_obj.full_name if actor_type == "customer" and getattr(actor_obj, "full_name", None) else payload.customer_name,
            contact_number=actor_obj.phone if actor_type == "customer" and getattr(actor_obj, "phone", None) else payload.contact_number,
            customer_id=actor_obj.id if actor_type == "customer" else None,
            project_id=payload.project_id,
            property_name=payload.property_name,
            city=payload.city,
            visit_date=payload.visit_date,
            visit_time=payload.visit_time,
            appointment_type=payload.appointment_type or "In-Person Site Visit",
            booking_source="Customer Portal" if actor_type == "customer" else "Admin Portal",
            customer_notes=payload.customer_notes,
            assigned_agent=payload.assigned_agent,
            idempotency_key=payload.idempotency_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("/{appointment_id}", response_model=AppointmentSchema)
def get_appointment(
    appointment_id: uuid.UUID,
    actor=Depends(get_platform_actor),
    db: Session = Depends(get_db),
):
    actor_type, actor_obj = actor
    appt = db.get(Appointment, appointment_id)
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if actor_type == "customer" and appt.customer_id != actor_obj.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to another customer's appointment.")
    return appt


@router.put("/{appointment_id}/reschedule", response_model=AppointmentSchema)
def reschedule_appointment(
    appointment_id: uuid.UUID,
    payload: RescheduleAppointmentRequest,
    actor=Depends(get_platform_actor),
    db: Session = Depends(get_db),
):
    """
    Reschedules an appointment to a new date and time slot, preserving Visiting ID and updating reminders.
    """
    actor_type, actor_obj = actor
    if actor_type == "customer":
        raise HTTPException(status_code=403, detail="Confirm your visit using the booking verification code in the voice assistant.")
    try:
        return svc_reschedule_appointment(
            db,
            identifier=str(appointment_id),
            new_visit_date=payload.new_visit_date,
            new_visit_time=payload.new_visit_time,
            customer_id=actor_obj.id if actor_type == "customer" else None,
            reschedule_reason=payload.reschedule_reason,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail=msg)


@router.delete("/{appointment_id}", response_model=AppointmentSchema)
def cancel_appointment(
    appointment_id: uuid.UUID,
    reason: Optional[str] = Query(None),
    actor=Depends(get_platform_actor),
    db: Session = Depends(get_db),
):
    """
    Cancels an appointment, marks status as 'cancelled', and cancels future reminders.
    """
    actor_type, actor_obj = actor
    if actor_type == "customer":
        raise HTTPException(status_code=403, detail="Confirm your visit using the booking verification code in the voice assistant.")
    try:
        return svc_cancel_appointment(
            db,
            identifier=str(appointment_id),
            customer_id=actor_obj.id if actor_type == "customer" else None,
            reason=reason,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


class UpdateAppointmentStatusRequest(BaseModel):
    booking_status: str


@router.patch("/{appointment_id}/status", response_model=AppointmentSchema)
def update_appointment_status(
    appointment_id: uuid.UUID,
    payload: UpdateAppointmentStatusRequest,
    current_admin: User = Depends(require_platform_role(ADMIN_APPOINTMENT_ROLES)),
    db: Session = Depends(get_db),
):
    """
    Updates appointment booking status (e.g. pending, confirmed, completed, cancelled)
    with database-level persistence.
    """
    valid_statuses = {"pending", "confirmed", "completed", "cancelled", "rescheduled"}
    st = payload.booking_status.lower().strip()
    if st not in valid_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status '{payload.booking_status}'. Must be one of: {', '.join(valid_statuses)}",
        )
    appt = db.get(Appointment, appointment_id)
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")

    try:
        return svc_update_appointment_status(
            db,
            appointment_id=appointment_id,
            booking_status=st,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))

