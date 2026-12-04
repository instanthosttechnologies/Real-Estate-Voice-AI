import logging
import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import inspect, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, AppointmentReminder
from app.models.audit_log import AuditLog
from app.services.real_estate.demo_dataset import DemoDatasetService

logger = logging.getLogger("appointment_booking")

STANDARD_SLOTS = [
    "10:00 AM - 11:00 AM",
    "11:30 AM - 12:30 PM",
    "02:00 PM - 03:00 PM",
    "03:30 PM - 04:30 PM",
    "05:00 PM - 06:00 PM",
]


def ensure_appointment_schema(db: Session) -> None:
    """
    Idempotently ensures `appointments` has `visiting_id` and `property_address`
    and that `appointment_reminders` table exists without resetting any data.
    """
    bind = db.get_bind()
    if bind is None:
        return
    inspector = inspect(bind)
    if inspector.has_table("appointments"):
        cols = {c["name"] for c in inspector.get_columns("appointments")}
        if "visiting_id" not in cols:
            db.connection().exec_driver_sql("ALTER TABLE appointments ADD COLUMN visiting_id VARCHAR(40)")
        if "idempotency_key" not in cols:
            db.connection().exec_driver_sql("ALTER TABLE appointments ADD COLUMN idempotency_key VARCHAR(80)")
        if "property_address" not in cols:
            db.connection().exec_driver_sql("ALTER TABLE appointments ADD COLUMN property_address TEXT")
        db.connection().exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_active_appointment_slot "
            "ON appointments (project_id, visit_date, visit_time) "
            "WHERE booking_status IN ('confirmed', 'rescheduled')"
        )
        db.connection().exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_appointment_idempotency_key "
            "ON appointments (idempotency_key) WHERE idempotency_key IS NOT NULL"
        )
    if not inspector.has_table("appointment_reminders"):
        AppointmentReminder.__table__.create(bind=bind, checkfirst=True)


def generate_visiting_id(visit_date: date) -> str:
    return f"VIS-{visit_date.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"


def normalize_visit_time_slot(raw_time: str) -> str:
    """Normalizes customer-spoken time into a canonical slot if it matches a standard start time."""
    t_str = str(raw_time or "").strip()
    if t_str in STANDARD_SLOTS:
        return t_str
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?", t_str, flags=re.IGNORECASE)
    if not m:
        return t_str
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = (m.group(3) or "").upper()
    if ampm == "PM" and hour < 12:
        hour += 12
    elif ampm == "AM" and hour == 12:
        hour = 0
    elif not ampm and 1 <= hour <= 6:
        # Business hours afternoon heuristic (e.g. "2:00" -> 2 PM)
        hour += 12
    slot_map = {
        (10, 0): "10:00 AM - 11:00 AM",
        (11, 30): "11:30 AM - 12:30 PM",
        (14, 0): "02:00 PM - 03:00 PM",
        (15, 30): "03:30 PM - 04:30 PM",
        (17, 0): "05:00 PM - 06:00 PM",
    }
    if (hour, minute) in slot_map:
        return slot_map[(hour, minute)]
    dt = datetime(2000, 1, 1, hour % 24, minute % 60)
    return dt.strftime("%I:%M %p")


def parse_visit_slot_start(visit_date: date, visit_time: str, tz_name: str = "Asia/Kolkata") -> datetime:
    """Parses visit_date + visit_time in local timezone and returns UTC datetime."""
    try:
        tz = ZoneInfo(tz_name or "Asia/Kolkata")
    except Exception:
        tz = timezone.utc

    start_part = str(visit_time or "").split("-")[0].strip()
    parsed_t: Optional[time] = None
    for fmt in ("%I:%M %p", "%H:%M", "%I %p"):
        try:
            parsed_t = datetime.strptime(start_part, fmt).time()
            break
        except ValueError:
            continue
    if parsed_t is None:
        parsed_t = time(10, 0)

    local_dt = datetime(visit_date.year, visit_date.month, visit_date.day, parsed_t.hour, parsed_t.minute, tzinfo=tz)
    return local_dt.astimezone(timezone.utc)


def build_admin_reminder_message(appt: Appointment) -> str:
    vis_id = appt.visiting_id or f"VIS-{appt.visit_date.strftime('%Y%m%d')}-{str(appt.id)[:6].upper()}"
    return (
        f"Upcoming Property Visit: {appt.customer_name} is scheduled to visit "
        f"{appt.property_name} on {appt.visit_date.isoformat()} at {appt.visit_time}. "
        f"Visiting ID: {vis_id}."
    )


def schedule_reminders_for_appointment(db: Session, appt: Appointment) -> List[AppointmentReminder]:
    """
    Creates or updates 24h and 1h scheduled reminders for an active appointment.
    Deduplicates by (appointment_id, reminder_type).
    """
    ensure_appointment_schema(db)
    if appt.booking_status in {"cancelled", "completed"}:
        return []

    visit_utc = parse_visit_slot_start(appt.visit_date, appt.visit_time, appt.timezone or "Asia/Kolkata")
    vis_id = appt.visiting_id or generate_visiting_id(appt.visit_date)
    if not appt.visiting_id:
        appt.visiting_id = vis_id
    msg = build_admin_reminder_message(appt)

    existing = {
        r.reminder_type: r
        for r in db.scalars(
            select(AppointmentReminder).where(AppointmentReminder.appointment_id == appt.id)
        ).all()
    }
    created_or_updated: List[AppointmentReminder] = []
    for r_type, delta in (("24h", timedelta(hours=24)), ("1h", timedelta(hours=1))):
        target_ts = visit_utc - delta
        if r_type in existing:
            rem = existing[r_type]
            rem.visiting_id = vis_id
            rem.scheduled_for = target_ts
            rem.message = msg
            rem.delivery_status = "scheduled"
            rem.delivered_at = None
            rem.failure_reason = None
        else:
            rem = AppointmentReminder(
                id=uuid.uuid4(),
                appointment_id=appt.id,
                visiting_id=vis_id,
                reminder_type=r_type,
                scheduled_for=target_ts,
                delivery_status="scheduled",
                message=msg,
            )
            db.add(rem)
        created_or_updated.append(rem)
    db.commit()
    for rem in created_or_updated:
        db.refresh(rem)
    return created_or_updated


def cancel_reminders_for_appointment(db: Session, appointment_id: uuid.UUID) -> int:
    ensure_appointment_schema(db)
    reminders = db.scalars(
        select(AppointmentReminder).where(
            AppointmentReminder.appointment_id == appointment_id,
            AppointmentReminder.delivery_status == "scheduled",
        )
    ).all()
    for rem in reminders:
        rem.delivery_status = "cancelled"
    if reminders:
        db.commit()
    return len(reminders)


def deliver_admin_reminder_notification(
    db: Session,
    rem: AppointmentReminder,
    appt: Appointment,
) -> tuple[bool, Optional[str]]:
    """
    Delivers an admin reminder through the configured authoritative notification channel
    (persisted Admin AuditLog notification sink). Returns (True, None) only on acknowledgement.
    """
    try:
        db.add(
            AuditLog(
                user_id=None,
                user_role="system",
                action="ADMIN_REMINDER_DELIVERED",
                resource_type="appointment_reminder",
                resource_id=rem.visiting_id,
                meta_info={
                    "appointment_id": str(appt.id),
                    "visiting_id": rem.visiting_id,
                    "reminder_type": rem.reminder_type,
                    "message": rem.message,
                },
            )
        )
        db.flush()
        return True, None
    except Exception as exc:
        return False, str(exc)


def dispatch_due_reminders(db: Session, now_utc: Optional[datetime] = None) -> Dict[str, Any]:
    """
    Evaluates scheduled reminders against `now_utc` (allowing controlled test time injection).
    Uses atomic claim / skip-locked semantics to prevent duplicate delivery across workers.
    - Never delivers reminders for cancelled or completed visits (cancels them instead).
    - Marks due active reminders as 'delivered' only after channel delivery acknowledgement.
    """
    ensure_appointment_schema(db)
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    bind = db.get_bind()
    is_pg = bool(bind and bind.dialect.name == "postgresql")
    stmt = select(AppointmentReminder).where(AppointmentReminder.delivery_status == "scheduled")
    if is_pg:
        stmt = stmt.with_for_update(skip_locked=True)
    scheduled = db.scalars(stmt).all()

    delivered: List[AppointmentReminder] = []
    cancelled: List[AppointmentReminder] = []
    failed: List[AppointmentReminder] = []

    for rem in scheduled:
        appt = db.get(Appointment, rem.appointment_id)
        if not appt:
            rem.delivery_status = "failed"
            rem.failure_reason = "Parent appointment record not found."
            failed.append(rem)
            continue
        if appt.booking_status in {"cancelled", "completed"}:
            rem.delivery_status = "cancelled"
            cancelled.append(rem)
            continue

        sched_dt = rem.scheduled_for
        if sched_dt.tzinfo is None:
            sched_dt = sched_dt.replace(tzinfo=timezone.utc)

        if sched_dt <= now:
            # Atomic claim guard so concurrent workers cannot double-deliver
            claim_res = db.execute(
                update(AppointmentReminder)
                .where(
                    AppointmentReminder.id == rem.id,
                    AppointmentReminder.delivery_status == "scheduled",
                )
                .values(delivery_status="processing")
            )
            if claim_res.rowcount == 0:
                continue
            ok, err_msg = deliver_admin_reminder_notification(db, rem, appt)
            if ok:
                rem.delivery_status = "delivered"
                rem.delivered_at = now
                rem.failure_reason = None
                delivered.append(rem)
            else:
                rem.delivery_status = "failed"
                rem.failure_reason = err_msg or "Notification delivery failed."
                failed.append(rem)

    db.commit()
    return {
        "evaluated_at": now.isoformat(),
        "delivered_count": len(delivered),
        "cancelled_count": len(cancelled),
        "failed_count": len(failed),
        "delivered_messages": [r.message for r in delivered],
    }


def book_appointment(
    db: Session,
    *,
    customer_name: str,
    property_name: str,
    visit_date: date,
    visit_time: str,
    project_id: Optional[str] = None,
    customer_id: Optional[uuid.UUID] = None,
    contact_number: Optional[str] = None,
    city: Optional[str] = None,
    property_address: Optional[str] = None,
    appointment_type: str = "In-Person Site Visit",
    booking_source: str = "AI Voice",
    conversation_id: Optional[str] = None,
    customer_notes: Optional[str] = None,
    assigned_agent: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Appointment:
    """
    Creates an Appointment in the authoritative database, prevents duplicate/concurrent bookings
    using DB-level partial unique constraints, supports idempotent retries,
    generates a unique Visiting ID, and schedules 24h & 1h admin reminders.
    """
    ensure_appointment_schema(db)
    clean_idem = str(idempotency_key).strip() if idempotency_key else None
    if clean_idem:
        existing_idem = db.scalars(
            select(Appointment).where(Appointment.idempotency_key == clean_idem)
        ).first()
        if existing_idem:
            return existing_idem
    demo_svc = DemoDatasetService.get_instance()
    ident = str(project_id or property_name or "").strip()
    details = demo_svc.get_property_details(ident) if ident else None

    resolved_pid = (details["project_id"] if details else None) or project_id or "PROJ_GEN"
    resolved_name = (details["project_name"] if details else None) or property_name
    resolved_city = city or (details.get("city") if details else None) or "Primary Location"
    resolved_addr = (
        property_address
        or (details.get("full_address") if details else None)
        or (f"{details.get('locality')}, {resolved_city}" if details and details.get("locality") else resolved_city)
    )
    resolved_agent = assigned_agent or (details.get("developer_name") if details and details.get("developer_name") else None) or "Senior Property Advisor"
    canon_time = normalize_visit_time_slot(visit_time)

    # Duplicate / double-booking prevention:
    # 1) Same project + date + slot already booked by any active customer
    # 2) Same customer + project + date already has an active visit
    slot_conflict = db.scalars(
        select(Appointment).where(
            or_(
                Appointment.project_id == resolved_pid,
                Appointment.property_name.ilike(f"%{resolved_name}%"),
            ),
            Appointment.visit_date == visit_date,
            Appointment.visit_time == canon_time,
            Appointment.booking_status.in_(["confirmed", "rescheduled"]),
        )
    ).first()
    if slot_conflict:
        raise ValueError(
            f"The time slot '{canon_time}' on {visit_date.isoformat()} for {resolved_name} is already booked."
        )

    if customer_id is not None:
        cust_dup = db.scalars(
            select(Appointment).where(
                Appointment.customer_id == customer_id,
                Appointment.project_id == resolved_pid,
                Appointment.visit_date == visit_date,
                Appointment.booking_status.in_(["confirmed", "rescheduled"]),
            )
        ).first()
        if cust_dup:
            raise ValueError(
                f"You already have an active visit for {resolved_name} on {visit_date.isoformat()} (Visiting ID: {cust_dup.visiting_id})."
            )

    visiting_id = generate_visiting_id(visit_date)
    appt = Appointment(
        id=uuid.uuid4(),
        visiting_id=visiting_id,
        idempotency_key=clean_idem,
        customer_id=customer_id,
        customer_name=customer_name,
        contact_number=contact_number,
        project_id=resolved_pid,
        property_name=resolved_name,
        property_address=resolved_addr,
        city=resolved_city,
        visit_date=visit_date,
        visit_time=canon_time,
        timezone="Asia/Kolkata",
        appointment_type=appointment_type or "In-Person Site Visit",
        booking_status="confirmed",
        conversation_id=conversation_id,
        booking_source=booking_source,
        customer_notes=customer_notes,
        assigned_agent=resolved_agent,
    )
    db.add(appt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if clean_idem:
            existing_idem = db.scalars(
                select(Appointment).where(Appointment.idempotency_key == clean_idem)
            ).first()
            if existing_idem:
                return existing_idem
        raise ValueError(
            f"The time slot '{canon_time}' on {visit_date.isoformat()} for {resolved_name} is already booked."
        )
    db.refresh(appt)

    schedule_reminders_for_appointment(db, appt)
    return appt


def find_appointment_by_identifier(db: Session, identifier: str) -> Optional[Appointment]:
    """Finds an Appointment by UUID string or Visiting ID (e.g. VIS-...)."""
    ensure_appointment_schema(db)
    ident = str(identifier or "").strip()
    if not ident:
        return None
    by_vis = db.scalars(select(Appointment).where(Appointment.visiting_id == ident)).first()
    if by_vis:
        return by_vis
    try:
        uid = uuid.UUID(ident)
        return db.get(Appointment, uid)
    except (ValueError, TypeError):
        return None


def reschedule_appointment_record(
    db: Session,
    *,
    identifier: str,
    new_visit_date: date,
    new_visit_time: str,
    customer_id: Optional[uuid.UUID] = None,
    reschedule_reason: Optional[str] = None,
) -> Appointment:
    """
    Reschedules an existing appointment, validates ownership when customer_id is given,
    preserves the original Visiting ID, updates history, and reschedules future reminders.
    """
    ensure_appointment_schema(db)
    appt = find_appointment_by_identifier(db, identifier)
    if not appt:
        raise ValueError(f"Appointment '{identifier}' not found.")
    if customer_id is not None and appt.customer_id is not None and appt.customer_id != customer_id:
        raise PermissionError("You can only reschedule your own appointments.")
    if appt.booking_status == "cancelled":
        raise ValueError("Cannot reschedule a cancelled appointment.")

    canon_time = normalize_visit_time_slot(new_visit_time)
    conflict = db.scalars(
        select(Appointment).where(
            Appointment.id != appt.id,
            or_(
                Appointment.project_id == appt.project_id,
                Appointment.property_name.ilike(f"%{appt.property_name}%"),
            ),
            Appointment.visit_date == new_visit_date,
            Appointment.visit_time == canon_time,
            Appointment.booking_status.in_(["confirmed", "rescheduled"]),
        )
    ).first()
    if conflict:
        raise ValueError(
            f"The slot '{canon_time}' on {new_visit_date.isoformat()} for {appt.property_name} is already reserved."
        )

    old_date = appt.visit_date
    old_time = appt.visit_time
    appt.visit_date = new_visit_date
    appt.visit_time = canon_time
    appt.booking_status = "rescheduled"
    if not appt.visiting_id:
        appt.visiting_id = generate_visiting_id(new_visit_date)

    note = f"\n[Rescheduled {appt.visiting_id} from {old_date} {old_time} to {new_visit_date} {canon_time}]"
    if reschedule_reason:
        note += f" Reason: {reschedule_reason}"
    appt.customer_notes = (appt.customer_notes or "") + note

    db.commit()
    db.refresh(appt)
    schedule_reminders_for_appointment(db, appt)
    return appt


def cancel_appointment_record(
    db: Session,
    *,
    identifier: str,
    customer_id: Optional[uuid.UUID] = None,
    reason: Optional[str] = None,
) -> Appointment:
    """
    Cancels an existing appointment, validates ownership when customer_id is given,
    preserves Visiting ID, updates history, and cancels future reminders.
    """
    ensure_appointment_schema(db)
    appt = find_appointment_by_identifier(db, identifier)
    if not appt:
        raise ValueError(f"Appointment '{identifier}' not found.")
    if customer_id is not None and appt.customer_id is not None and appt.customer_id != customer_id:
        raise PermissionError("You can only cancel your own appointments.")

    appt.booking_status = "cancelled"
    note = f"\n[Cancelled {appt.visiting_id or appt.id} on {datetime.now(timezone.utc).isoformat()}]"
    if reason:
        note += f" Reason: {reason}"
    appt.customer_notes = (appt.customer_notes or "") + note
    db.commit()
    db.refresh(appt)

    cancel_reminders_for_appointment(db, appt.id)
    return appt
