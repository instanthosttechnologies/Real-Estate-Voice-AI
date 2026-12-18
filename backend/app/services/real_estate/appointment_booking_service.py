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
    """Preserve the requested start time and use a one-hour visit."""
    value = str(raw_time or "").strip().lower()

    # Retain compatibility with historical Hindi time normalization callers.
    # The active customer voice session remains English-only.
    hindi_digits = str.maketrans("०१२३४५६७८९", "0123456789")
    value = value.translate(hindi_digits)
    value = re.sub(
        r"(?:दोपहर|शाम)\s*(\d{1,2}(?::\d{2})?)(?:\s*बजे)?",
        r"\1 pm",
        value,
    )
    value = re.sub(r"सुबह\s*(\d{1,2}(?::\d{2})?)(?:\s*बजे)?", r"\1 am", value)
    value = value.replace("बजे", " ")

    if not value:
        raise ValueError("Please provide a preferred appointment time.")

    words = {
        "one": "1", "two": "2", "three": "3",
        "four": "4", "five": "5", "six": "6",
        "seven": "7", "eight": "8", "nine": "9",
        "ten": "10", "eleven": "11", "twelve": "12",
    }

    for word, number in words.items():
        value = re.sub(r"\b" + word + r"\b", number, value)

    value = re.sub(r"\ba\s*\.?\s*m\.?\b", "am", value)
    value = re.sub(r"\bp\s*\.?\s*m\.?\b", "pm", value)

    value = re.sub(
        r"\b(\d{1,2})\s+thirty\b",
        r"\1:30",
        value
    )

    value = re.sub(
        r"\b(\d{1,2})\s+fifteen\b",
        r"\1:15",
        value
    )

    value = re.sub(
        r"\b(\d{1,2})\s+forty five\b",
        r"\1:45",
        value
    )

    start_text = re.split(r"[-??]", value, maxsplit=1)[0].strip()

    match = re.fullmatch(
        r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?",
        start_text
    )

    if not match:
        raise ValueError(
            "Please provide an exact appointment time."
        )

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    period = match.group(3)

    if minute > 59:
        raise ValueError("Invalid appointment minute.")

    if period:
        if not 1 <= hour <= 12:
            raise ValueError("Invalid appointment hour.")

        hour = hour % 12

        if period == "pm":
            hour += 12

    elif 1 <= hour <= 6:
        hour += 12

    if not 0 <= hour <= 23:
        raise ValueError("Invalid appointment hour.")

    start_minutes = hour * 60 + minute
    end_minutes = start_minutes + 60

    if start_minutes < 9 * 60 or end_minutes > 18 * 60:
        raise ValueError(
            "Please choose a one-hour appointment between "
            "9 AM and 6 PM."
        )

    start_dt = datetime(2000, 1, 1, hour, minute)
    end_dt = start_dt + timedelta(hours=1)

    return (
        start_dt.strftime("%I:%M %p")
        + " - "
        + end_dt.strftime("%I:%M %p")
    )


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



def appointment_time_bounds(raw_time: str):
    """Return the actual start and end minutes of a visit."""
    parts = re.split(
        r"[-\u2013\u2014]",
        str(raw_time or "").strip(),
        maxsplit=1,
    )

    start = datetime.strptime(
        normalize_visit_time_slot(parts[0]).split(" - ")[0],
        "%I:%M %p",
    )

    start_minutes = start.hour * 60 + start.minute

    if len(parts) == 2:
        end = datetime.strptime(
            parts[1].strip().upper(),
            "%I:%M %p",
        )
        end_minutes = end.hour * 60 + end.minute
    else:
        end_minutes = start_minutes + 60

    if end_minutes <= start_minutes:
        raise ValueError("Invalid appointment interval.")

    return start_minutes, end_minutes


def appointment_times_overlap(first: str, second: str) -> bool:
    first_start, first_end = appointment_time_bounds(first)
    second_start, second_end = appointment_time_bounds(second)

    return (
        first_start < second_end
        and second_start < first_end
    )


def lock_appointment_calendar(db: Session, project_id: str):
    """Serialize booking writes for the same project."""
    bind = db.get_bind()

    if bind.dialect.name == "sqlite":
        # Acquire a SQLite write lock before checking availability.
        db.connection().exec_driver_sql(
            "UPDATE appointments SET visit_time = visit_time WHERE 1 = 0"
        )

    elif bind.dialect.name == "postgresql":
        from sqlalchemy import text

        db.execute(
            text(
                "SELECT pg_advisory_xact_lock(hashtext(:project_id))"
            ),
            {"project_id": str(project_id)},
        )

    else:
        raise RuntimeError(
            "Unsupported appointment database locking mode."
        )


def find_overlapping_appointment(
    db: Session,
    project_id: str,
    visit_date: date,
    visit_time: str,
    exclude_id=None,
):
    """Check active visits for the exact project and date."""
    stmt = select(Appointment).where(
        Appointment.project_id == str(project_id),
        Appointment.visit_date == visit_date,
        Appointment.booking_status.in_(
            ["confirmed", "rescheduled"]
        ),
    )

    if exclude_id is not None:
        stmt = stmt.where(Appointment.id != exclude_id)

    for appointment in db.scalars(stmt).all():
        if appointment_times_overlap(
            appointment.visit_time,
            visit_time,
        ):
            return appointment

    return None


def get_calendar_availability(
    db: Session,
    project_id: str,
    visit_date: date,
    requested_time=None,
):
    """Shared availability for voice AI and admin calendar."""
    active_slots = db.scalars(
        select(Appointment.visit_time).where(
            Appointment.project_id == str(project_id),
            Appointment.visit_date == visit_date,
            Appointment.booking_status.in_(
                ["confirmed", "rescheduled"]
            ),
        )
    ).all()

    candidates = set(STANDARD_SLOTS)

    # Offer available starts every 30 minutes.
    for minute in range(9 * 60, 17 * 60 + 1, 30):
        start = datetime(
            2000, 1, 1,
            minute // 60,
            minute % 60,
        )

        candidates.add(
            normalize_visit_time_slot(
                start.strftime("%I:%M %p")
            )
        )

    requested_slot = None

    if requested_time:
        requested_slot = normalize_visit_time_slot(
            requested_time
        )
        candidates.add(requested_slot)

    candidates = sorted(
        candidates,
        key=lambda item: appointment_time_bounds(item)[0],
    )

    available = []
    unavailable = []

    now = datetime.now(timezone.utc)

    for candidate in candidates:
        occupied = any(
            appointment_times_overlap(candidate, booked)
            for booked in active_slots
        )

        in_past = (
            parse_visit_slot_start(
                visit_date, candidate
            ) <= now
        )

        if occupied or in_past:
            unavailable.append(candidate)
        else:
            available.append(candidate)

    return {
        "all_slots": candidates,
        "available_slots": available,
        "booked_slots": sorted(set(active_slots)),
        "unavailable_slots": unavailable,
        "requested_slot": requested_slot,
        "requested_slot_available": (
            requested_slot in available
            if requested_slot else None
        ),
    }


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


def _schedule_reminders_best_effort(db: Session, appt: Appointment) -> None:
    """Reminder persistence must not turn an already committed appointment into a false failure."""
    try:
        schedule_reminders_for_appointment(db, appt)
    except Exception as exc:
        db.rollback()
        logger.warning(
            "Appointment was persisted but reminder scheduling failed (%s)",
            type(exc).__name__,
        )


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
    raw_agent = str(assigned_agent or "").strip()
    if raw_agent.lower() in {"", "senior sales advisor", "senior property advisor", "unassigned", "none", "null"}:
        resolved_agent = None
    else:
        resolved_agent = raw_agent
    canon_time = normalize_visit_time_slot(visit_time)

    # Serialize check and write operations.
    lock_appointment_calendar(db, resolved_pid)

    if parse_visit_slot_start(
        visit_date, canon_time
    ) <= datetime.now(timezone.utc):
        db.rollback()
        raise ValueError(
            "Please choose a future appointment date and time."
        )

    # One active appointment per customer and property.
    if customer_id is not None:
        cust_dup = db.scalars(
            select(Appointment).where(
                Appointment.customer_id == customer_id,
                Appointment.project_id == resolved_pid,
                Appointment.booking_status.in_(
                    ["confirmed", "rescheduled"]
                ),
            ).order_by(Appointment.visit_date.asc())
        ).first()

        if cust_dup:
            existing_id = cust_dup.visiting_id
            existing_date = cust_dup.visit_date
            existing_time = cust_dup.visit_time

            same_slot = (
                existing_date == visit_date
                and normalize_visit_time_slot(existing_time)
                == canon_time
            )

            db.rollback()

            if same_slot:
                raise ValueError(
                    f"You already have a confirmed visit "
                    f"for {resolved_name} on "
                    f"{existing_date.isoformat()} at "
                    f"{existing_time}. "
                    f"Your Visiting ID is {existing_id}. "
                    "A duplicate appointment cannot be created."
                )

            raise ValueError(
                f"You already have a visit for "
                f"{resolved_name} on "
                f"{existing_date.isoformat()} at "
                f"{existing_time}. "
                f"Visiting ID: {existing_id}. "
                "Would you like to reschedule your existing visit?"
            )

    # Check whether another active appointment occupies
    # the requested interval for this exact property.
    slot_conflict = find_overlapping_appointment(
        db,
        resolved_pid,
        visit_date,
        canon_time,
    )

    if slot_conflict:
        db.rollback()

        raise ValueError(
            f"The requested time {canon_time} on "
            f"{visit_date.isoformat()} for "
            f"{resolved_name} is already occupied. "
            "Please choose another available time."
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

    _schedule_reminders_best_effort(db, appt)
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
    lock_appointment_calendar(db, appt.project_id)

    if parse_visit_slot_start(
        new_visit_date, canon_time
    ) <= datetime.now(timezone.utc):
        db.rollback()
        raise ValueError(
            "Please choose a future appointment date and time."
        )

    if appt.customer_id is not None:
        duplicate = db.scalars(
            select(Appointment).where(
                Appointment.customer_id == appt.customer_id,
                Appointment.project_id == appt.project_id,
                Appointment.booking_status.in_(["confirmed", "rescheduled"]),
                Appointment.id != appt.id,
            )
        ).first()
        if duplicate:
            db.rollback()
            raise ValueError(
                "This customer already has an active visit for this property. "
                "Reschedule the existing appointment instead of creating another."
            )

    conflict = find_overlapping_appointment(
        db,
        appt.project_id,
        new_visit_date,
        canon_time,
        exclude_id=appt.id,
    )
    if conflict:
        property_name = appt.property_name
        db.rollback()
        raise ValueError(
            f"The slot '{canon_time}' on {new_visit_date.isoformat()} for {property_name} is already reserved."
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
    _schedule_reminders_best_effort(db, appt)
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


def update_appointment_status_record(
    db: Session,
    *,
    appointment_id: uuid.UUID,
    booking_status: str,
) -> Appointment:
    """Changes admin status, revalidating calendar rules before reactivation."""
    ensure_appointment_schema(db)
    appt = db.get(Appointment, appointment_id)
    if appt is None:
        raise ValueError("Appointment not found.")

    if booking_status in {"confirmed", "rescheduled"}:
        lock_appointment_calendar(db, appt.project_id)
        db.refresh(appt)
        if appt.customer_id is not None:
            duplicate = db.scalars(
                select(Appointment).where(
                    Appointment.customer_id == appt.customer_id,
                    Appointment.project_id == appt.project_id,
                    Appointment.booking_status.in_(["confirmed", "rescheduled"]),
                    Appointment.id != appt.id,
                )
            ).first()
            if duplicate:
                db.rollback()
                raise ValueError("Cannot reactivate: this customer already has an active visit for the property.")
        conflict = find_overlapping_appointment(
            db,
            appt.project_id,
            appt.visit_date,
            appt.visit_time,
            exclude_id=appt.id,
        )
        if conflict:
            db.rollback()
            raise ValueError("Cannot reactivate: this property time overlaps another active appointment.")

    appt.booking_status = booking_status
    db.commit()
    db.refresh(appt)
    if booking_status in {"confirmed", "rescheduled"}:
        _schedule_reminders_best_effort(db, appt)
    else:
        cancel_reminders_for_appointment(db, appt.id)
    return appt
