from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import re
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_platform_role
from app.core.security import decrypt_transcript, hash_password, verify_password
from app.db.session import get_db
from app.models.appointment import Appointment
from app.models.audit_log import AuditLog
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.lead import Lead
from app.models.project import Project
from app.models.user import User
from app.schemas.super_owner import (
    AuditLogResponse,
    SuperOwnerAudioStreamResponse,
    SuperOwnerTranscriptResponse,
)

router = APIRouter(prefix="/super-owner", tags=["Platform Super Owner"])


@router.get("/conversations/{session_id}/transcript", response_model=SuperOwnerTranscriptResponse)
def read_private_transcript(
    session_id: str,
    request: Request,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    """
    Accesses and decrypts a private conversation transcript.
    
    CRITICAL SECURITY & AUDIT CONTROLS:
    - Strictly restricted to Platform Super Owner role.
    - Decrypts AES-256-GCM ciphertext using backend master key.
    - Synchronously logs an immutable audit event with IP, timestamp, and user ID.
    """
    conv = db.execute(
        select(Conversation).where(Conversation.session_id == session_id)
    ).scalar_one_or_none()

    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation session not found.")

    decrypted = ""
    if conv.encrypted_transcript:
        try:
            decrypted = decrypt_transcript(conv.encrypted_transcript)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Cryptographic failure decrypting transcript: {exc}"
            )

    now = datetime.now(timezone.utc)
    # Record non-repudiable audit log
    audit_entry = AuditLog(
        user_id=current_user.id,
        user_role=current_user.role,
        action="ACCESS_PRIVATE_TRANSCRIPT",
        resource_type="conversation",
        resource_id=session_id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        meta_info={"duration_seconds": conv.duration_seconds},
        timestamp=now,
    )
    db.add(audit_entry)
    db.commit()

    return SuperOwnerTranscriptResponse(
        session_id=conv.session_id,
        decrypted_transcript=decrypted,
        duration_seconds=conv.duration_seconds,
        conversation_priority=conv.conversation_priority,
        access_audited=True,
        accessed_at=now,
    )


@router.get("/conversations/{session_id}/audio", response_model=SuperOwnerAudioStreamResponse)
def stream_private_audio(
    session_id: str,
    request: Request,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    """
    Accesses private audio stream reference.
    Strictly restricted to Platform Super Owner with mandatory audit logging.
    """
    conv = db.execute(
        select(Conversation).where(Conversation.session_id == session_id)
    ).scalar_one_or_none()

    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation session not found.")

    now = datetime.now(timezone.utc)
    # Audit log
    audit_entry = AuditLog(
        user_id=current_user.id,
        user_role=current_user.role,
        action="STREAM_PRIVATE_AUDIO",
        resource_type="conversation",
        resource_id=session_id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        timestamp=now,
    )
    db.add(audit_entry)
    db.commit()

    audio_path = (conv.audio_storage_path or "").strip() or None
    return SuperOwnerAudioStreamResponse(
        session_id=session_id,
        audio_available=bool(audio_path),
        audio_stream_url=audio_path,
        message=(
            None
            if audio_path
            else "Audio recording is not available for this conversation."
        ),
        access_audited=True,
        expires_in_seconds=60,
    )


@router.get("/audit-logs", response_model=List[AuditLogResponse])
def list_system_audit_logs(
    action: Optional[str] = None,
    user_id: Optional[uuid.UUID] = None,
    resource_type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    """
    Read-only paginated and filtered inspection of the tamper-evident system audit trail.
    Strictly restricted to Platform Super Owner role.
    """
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip())
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type.strip())

    stmt = stmt.order_by(AuditLog.timestamp.desc()).limit(limit).offset(offset)
    logs = db.execute(stmt).scalars().all()
    return logs


def _parse_date_bounds(start_date: Optional[str], end_date: Optional[str]) -> tuple[Optional[datetime], Optional[datetime]]:
    start_dt = None
    end_dt = None
    if start_date:
        try:
            d = date.fromisoformat(start_date.strip())
            start_dt = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date format (expected YYYY-MM-DD).")
    if end_date:
        try:
            d = date.fromisoformat(end_date.strip())
            end_dt = datetime(d.year, d.month, d.day, 23, 59, 59, 999999, tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date format (expected YYYY-MM-DD).")
    return start_dt, end_dt


@router.get("/overview")
def get_super_owner_overview(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    """Database-backed Super Owner dashboard statistics with optional date-range filtering."""
    start_dt, end_dt = _parse_date_bounds(start_date, end_date)
    today = datetime.now(timezone.utc).date()
    today_start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)

    cust_q = select(func.count(Customer.id))
    conv_q = select(func.count(Conversation.id))
    dur_q = select(func.coalesce(func.sum(Conversation.duration_seconds), 0))
    appt_q = select(Appointment)

    if start_dt:
        cust_q = cust_q.where(Customer.created_at >= start_dt)
        conv_q = conv_q.where(Conversation.created_at >= start_dt)
        dur_q = dur_q.where(Conversation.created_at >= start_dt)
        appt_q = appt_q.where(Appointment.created_at >= start_dt)
    if end_dt:
        cust_q = cust_q.where(Customer.created_at <= end_dt)
        conv_q = conv_q.where(Conversation.created_at <= end_dt)
        dur_q = dur_q.where(Conversation.created_at <= end_dt)
        appt_q = appt_q.where(Appointment.created_at <= end_dt)

    total_customers = int(db.execute(cust_q).scalar() or 0)
    today_customers = int(db.execute(select(func.count(Customer.id)).where(Customer.created_at >= today_start)).scalar() or 0)
    total_conversations = int(db.execute(conv_q).scalar() or 0)
    today_conversations = int(db.execute(select(func.count(Conversation.id)).where(Conversation.created_at >= today_start)).scalar() or 0)
    total_duration_seconds = int(db.execute(dur_q).scalar() or 0)

    appts = db.execute(appt_q).scalars().all()
    total_bookings = len(appts)
    confirmed_appts = sum(1 for a in appts if (a.booking_status or "").lower() == "confirmed")
    pending_appts = sum(1 for a in appts if (a.booking_status or "").lower() in {"pending", "scheduled"})
    cancelled_appts = sum(1 for a in appts if (a.booking_status or "").lower() == "cancelled")
    upcoming_appts = sum(
        1
        for a in appts
        if (a.booking_status or "").lower() in {"confirmed", "scheduled", "rescheduled"}
        and a.visit_date >= today
    )

    projects = db.execute(select(Project)).scalars().all()
    total_properties = len(projects)
    available_properties = sum(
        1 for p in projects if str(getattr(p, "status", "") or "").lower() not in {"sold out", "inactive", "closed"}
    )

    advisor_names = {
        (a.assigned_agent or "").strip()
        for a in db.execute(select(Appointment)).scalars().all()
        if (a.assigned_agent or "").strip()
    }
    advisor_users = db.execute(select(User).where(User.role == "advisor", User.is_active == True)).scalars().all()
    total_advisors = len(advisor_names | {u.email for u in advisor_users})

    recent_convs = db.execute(
        select(Conversation, Customer)
        .outerjoin(Customer, Conversation.customer_id == Customer.id)
        .order_by(Conversation.created_at.desc())
        .limit(8)
    ).all()
    recent_activity = [
        {
            "session_id": conv.session_id,
            "customer_id": str(conv.customer_id) if conv.customer_id else None,
            "customer_name": cust.full_name if cust else "Guest Session",
            "duration_seconds": conv.duration_seconds,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
        }
        for conv, cust in recent_convs
    ]

    return {
        "total_customers": total_customers,
        "today_new_customers": today_customers,
        "total_conversations": total_conversations,
        "today_conversations": today_conversations,
        "total_duration_seconds": total_duration_seconds,
        "total_bookings": total_bookings,
        "confirmed_appointments": confirmed_appts,
        "pending_appointments": pending_appts,
        "cancelled_appointments": cancelled_appts,
        "upcoming_appointments": upcoming_appts,
        "total_properties": total_properties,
        "available_properties": available_properties,
        "total_advisors": total_advisors,
        "recent_activity": recent_activity,
    }


@router.get("/customers")
def list_super_owner_customers(
    search: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    start_dt, end_dt = _parse_date_bounds(start_date, end_date)
    stmt = select(Customer)
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.full_name.ilike(q),
                Customer.email.ilike(q),
                Customer.phone.ilike(q),
            )
        )
    if start_dt:
        stmt = stmt.where(Customer.created_at >= start_dt)
    if end_dt:
        stmt = stmt.where(Customer.created_at <= end_dt)

    customers = db.execute(stmt).scalars().all()
    conv_counts = dict(
        db.execute(select(Conversation.customer_id, func.count(Conversation.id)).group_by(Conversation.customer_id)).all()
    )
    last_conv_map = dict(
        db.execute(select(Conversation.customer_id, func.max(Conversation.created_at)).group_by(Conversation.customer_id)).all()
    )
    appt_counts = dict(
        db.execute(select(Appointment.customer_id, func.count(Appointment.id)).group_by(Appointment.customer_id)).all()
    )

    items = []
    for c in customers:
        last_act = last_conv_map.get(c.id) or c.updated_at or c.created_at
        items.append({
            "customer_id": str(c.id),
            "full_name": c.full_name,
            "phone": c.phone,
            "email": c.email,
            "is_verified": bool(c.is_verified),
            "registration_date": c.created_at.isoformat() if c.created_at else None,
            "last_activity": last_act.isoformat() if last_act else None,
            "total_conversations": int(conv_counts.get(c.id, 0) or 0),
            "total_bookings": int(appt_counts.get(c.id, 0) or 0),
        })

    reverse = sort_dir.lower() != "asc"
    if sort_by == "full_name":
        items.sort(key=lambda x: (x["full_name"] or "").lower(), reverse=reverse)
    elif sort_by == "total_conversations":
        items.sort(key=lambda x: x["total_conversations"], reverse=reverse)
    elif sort_by == "total_bookings":
        items.sort(key=lambda x: x["total_bookings"], reverse=reverse)
    else:
        items.sort(key=lambda x: x["registration_date"] or "", reverse=reverse)

    total = len(items)
    return {"items": items[offset: offset + limit], "total": total, "limit": limit, "offset": offset}


@router.get("/customers/{customer_id}")
def get_super_owner_customer_detail(
    customer_id: uuid.UUID,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    c = db.execute(select(Customer).where(Customer.id == customer_id)).scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found.")

    convs = db.execute(
        select(Conversation).where(Conversation.customer_id == c.id).order_by(Conversation.created_at.desc())
    ).scalars().all()
    appts = db.execute(
        select(Appointment).where(Appointment.customer_id == c.id).order_by(Appointment.visit_date.desc(), Appointment.created_at.desc())
    ).scalars().all()
    leads = db.execute(select(Lead).where(Lead.customer_id == c.id).order_by(Lead.created_at.desc())).scalars().all()

    latest_lead = leads[0] if leads else None
    requirements = {
        "preferred_location": latest_lead.preferred_location if latest_lead else None,
        "property_type": latest_lead.property_type if latest_lead else None,
        "budget_min": float(latest_lead.budget_min) if latest_lead and latest_lead.budget_min is not None else None,
        "budget_max": float(latest_lead.budget_max) if latest_lead and latest_lead.budget_max is not None else None,
        "bhk": getattr(latest_lead, "preferred_configuration", None) if latest_lead else None,
        "amenities": [],
        "intent_type": "buy" if latest_lead else None,
        "recommended_properties": [],
    }

    conv_items = []
    recordings = []
    for conv in convs:
        start_dt = conv.created_at
        end_dt = (start_dt + timedelta(seconds=int(conv.duration_seconds or 0))) if start_dt else None
        has_audio = bool((conv.audio_storage_path or "").strip())
        row = {
            "session_id": conv.session_id,
            "date": start_dt.date().isoformat() if start_dt else None,
            "start_time": start_dt.isoformat() if start_dt else None,
            "end_time": end_dt.isoformat() if end_dt else None,
            "duration_seconds": conv.duration_seconds,
            "audio_available": has_audio,
            "audio_message": None if has_audio else "Audio recording is not available for this conversation.",
        }
        conv_items.append(row)
        recordings.append(row)

    bookings = [
        {
            "id": str(a.id),
            "visiting_id": a.visiting_id,
            "project_id": a.project_id,
            "property_name": a.property_name,
            "city": a.city,
            "property_address": a.property_address,
            "visit_date": a.visit_date.isoformat() if a.visit_date else None,
            "visit_time": a.visit_time,
            "assigned_agent": a.assigned_agent,
            "booking_status": a.booking_status,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in appts
    ]

    return {
        "profile": {
            "customer_id": str(c.id),
            "full_name": c.full_name,
            "phone": c.phone,
            "email": c.email,
            "is_verified": bool(c.is_verified),
            "registration_date": c.created_at.isoformat() if c.created_at else None,
            "last_activity": (convs[0].created_at.isoformat() if convs and convs[0].created_at else (c.updated_at.isoformat() if c.updated_at else None)),
        },
        "requirements": requirements,
        "conversations": conv_items,
        "recordings": recordings,
        "bookings": bookings,
        "visitor_passes": [b for b in bookings if b["booking_status"] != "cancelled"],
    }


@router.get("/conversations")
def list_super_owner_conversations(
    customer_id: Optional[uuid.UUID] = None,
    search: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = Query(30, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    start_dt, end_dt = _parse_date_bounds(start_date, end_date)
    stmt = select(Conversation, Customer).outerjoin(Customer, Conversation.customer_id == Customer.id)
    if customer_id:
        stmt = stmt.where(Conversation.customer_id == customer_id)
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Conversation.session_id.ilike(q),
                Customer.full_name.ilike(q),
                Customer.email.ilike(q),
                Customer.phone.ilike(q),
            )
        )
    if start_dt:
        stmt = stmt.where(Conversation.created_at >= start_dt)
    if end_dt:
        stmt = stmt.where(Conversation.created_at <= end_dt)

    rows = db.execute(stmt.order_by(Conversation.created_at.desc())).all()
    items = []
    for conv, cust in rows:
        start_val = conv.created_at
        end_val = (start_val + timedelta(seconds=int(conv.duration_seconds or 0))) if start_val else None
        has_audio = bool((conv.audio_storage_path or "").strip())
        items.append({
            "session_id": conv.session_id,
            "customer_id": str(cust.id) if cust else None,
            "customer_name": cust.full_name if cust else "Guest Session",
            "customer_email": cust.email if cust else None,
            "date": start_val.date().isoformat() if start_val else None,
            "start_time": start_val.isoformat() if start_val else None,
            "end_time": end_val.isoformat() if end_val else None,
            "duration_seconds": conv.duration_seconds,
            "audio_available": has_audio,
            "audio_message": None if has_audio else "Audio recording is not available for this conversation.",
        })
    return {"items": items[offset: offset + limit], "total": len(items), "limit": limit, "offset": offset}


@router.post("/conversations/{session_id}/audit-pdf")
def audit_super_owner_pdf_download(
    session_id: str,
    request: Request,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    db.add(
        AuditLog(
            user_id=current_user.id,
            user_role=current_user.role,
            action="CONVERSATION_PDF_DOWNLOADED",
            resource_type="conversation",
            resource_id=session_id,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            timestamp=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return {"audited": True}


@router.get("/bookings")
def list_super_owner_bookings(
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    stmt = select(Appointment, Customer).outerjoin(Customer, Appointment.customer_id == Customer.id)
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Appointment.visiting_id.ilike(q),
                Appointment.customer_name.ilike(q),
                Appointment.contact_number.ilike(q),
                Appointment.property_name.ilike(q),
                Customer.email.ilike(q),
            )
        )
    if status_filter and status_filter.strip():
        stmt = stmt.where(func.lower(Appointment.booking_status) == status_filter.strip().lower())
    if start_date:
        stmt = stmt.where(Appointment.visit_date >= date.fromisoformat(start_date.strip()))
    if end_date:
        stmt = stmt.where(Appointment.visit_date <= date.fromisoformat(end_date.strip()))

    rows = db.execute(stmt.order_by(Appointment.visit_date.desc(), Appointment.created_at.desc())).all()
    items = [
        {
            "id": str(a.id),
            "visiting_id": a.visiting_id,
            "customer_id": str(a.customer_id) if a.customer_id else None,
            "customer_name": a.customer_name,
            "phone": a.contact_number,
            "email": cust.email if cust else None,
            "project_id": a.project_id,
            "property_name": a.property_name,
            "property_address": a.property_address,
            "city": a.city,
            "visit_date": a.visit_date.isoformat() if a.visit_date else None,
            "visit_time": a.visit_time,
            "assigned_agent": a.assigned_agent,
            "booking_status": a.booking_status,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a, cust in rows
    ]
    return {"items": items[offset: offset + limit], "total": len(items), "limit": limit, "offset": offset}


@router.get("/properties-advisors")
def get_super_owner_properties_and_advisors(
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    projects = db.execute(select(Project).order_by(Project.name.asc())).scalars().all()
    appts = db.execute(select(Appointment)).scalars().all()
    today = datetime.now(timezone.utc).date()

    properties = [
        {
            "id": str(p.id),
            "project_code": getattr(p, "project_code", None) or getattr(p, "external_id", None) or str(p.id)[:8],
            "name": p.name,
            "city": getattr(p, "city", None),
            "property_type": getattr(p, "property_type", None),
            "price_range": getattr(p, "price_range", None),
            "status": getattr(p, "status", "Available"),
        }
        for p in projects
    ]

    advisor_map: Dict[str, Dict[str, Any]] = {}
    for a in appts:
        name = (a.assigned_agent or "").strip() or "Unassigned"
        if name not in advisor_map:
            advisor_map[name] = {"advisor_name": name, "total_assigned": 0, "upcoming_visits": 0, "completed_visits": 0, "cancelled_visits": 0}
        advisor_map[name]["total_assigned"] += 1
        st = (a.booking_status or "").lower()
        if st == "cancelled":
            advisor_map[name]["cancelled_visits"] += 1
        elif st == "completed":
            advisor_map[name]["completed_visits"] += 1
        elif a.visit_date >= today:
            advisor_map[name]["upcoming_visits"] += 1

    return {"properties": properties, "advisors": list(advisor_map.values())}


class CreateUserPayload(BaseModel):
    email: str
    password: str = Field(..., min_length=8)
    role: str = Field(..., pattern="^(admin|advisor)$")
    reauth_password: str = Field(..., min_length=1)


class UpdateUserStatusPayload(BaseModel):
    is_active: bool
    reauth_password: str = Field(..., min_length=1)


class TriggerRecoveryPayload(BaseModel):
    reauth_password: str = Field(..., min_length=1)


@router.get("/users")
def list_super_owner_users(
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    users = db.execute(select(User).order_by(User.created_at.desc())).scalars().all()
    return [
        {
            "id": str(u.id),
            "email": u.email,
            "role": u.role,
            "is_active": bool(u.is_active),
            "created_at": u.created_at.isoformat() if u.created_at else None,
        }
        for u in users
    ]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_operational_user(
    payload: CreateUserPayload,
    request: Request,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.reauth_password, current_user.hashed_password):
        raise HTTPException(status_code=403, detail="Super Owner reauthentication failed.")
    email = payload.email.strip().lower()
    if db.execute(select(User).where(func.lower(func.trim(User.email)) == email)).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    if not (re.search(r"[A-Z]", payload.password) and re.search(r"[a-z]", payload.password) and re.search(r"\d", payload.password) and re.search(r"[!@#$%^&*(),.?\":{}|<>_\-+=/\\\[\]]", payload.password)):
        raise HTTPException(status_code=400, detail="Password must contain upper, lower, digit, and special character.")

    user = User(id=uuid.uuid4(), email=email, hashed_password=hash_password(payload.password), role=payload.role, is_active=True)
    db.add(user)
    db.flush()
    db.add(
        AuditLog(
            user_id=current_user.id,
            user_role=current_user.role,
            action="USER_CREATED",
            resource_type="user",
            resource_id=str(user.id),
            ip_address=request.client.host if request.client else None,
            meta_info={"created_role": payload.role},
            timestamp=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return {"id": str(user.id), "email": user.email, "role": user.role, "is_active": user.is_active}


@router.patch("/users/{user_id}/status")
def update_user_active_status(
    user_id: uuid.UUID,
    payload: UpdateUserStatusPayload,
    request: Request,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.reauth_password, current_user.hashed_password):
        raise HTTPException(status_code=403, detail="Super Owner reauthentication failed.")
    target = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    if target.role == "super_owner" and not payload.is_active:
        active_owners = int(
            db.execute(select(func.count(User.id)).where(User.role == "super_owner", User.is_active == True)).scalar() or 0
        )
        if active_owners <= 1:
            raise HTTPException(status_code=400, detail="Cannot deactivate the last active Super Owner account.")
    target.is_active = payload.is_active
    db.add(
        AuditLog(
            user_id=current_user.id,
            user_role=current_user.role,
            action="USER_STATUS_UPDATED",
            resource_type="user",
            resource_id=str(target.id),
            ip_address=request.client.host if request.client else None,
            meta_info={"is_active": payload.is_active},
            timestamp=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return {"id": str(target.id), "is_active": target.is_active}


@router.post("/users/{user_id}/trigger-recovery")
def trigger_user_password_recovery(
    user_id: uuid.UUID,
    payload: TriggerRecoveryPayload,
    request: Request,
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.reauth_password, current_user.hashed_password):
        raise HTTPException(status_code=403, detail="Super Owner reauthentication failed.")
    target = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    db.add(
        AuditLog(
            user_id=current_user.id,
            user_role=current_user.role,
            action="USER_RECOVERY_INITIATED",
            resource_type="user",
            resource_id=str(target.id),
            ip_address=request.client.host if request.client else None,
            timestamp=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return {"message": f"Password recovery logged for {target.email}. User may complete OTP reset on their portal."}


@router.get("/usage")
def get_super_owner_usage_monitoring(
    current_user: User = Depends(require_platform_role(["super_owner"])),
    db: Session = Depends(get_db),
):
    convs = db.execute(select(Conversation).order_by(Conversation.created_at.desc())).scalars().all()
    total_sessions = len(convs)
    total_duration = sum(int(c.duration_seconds or 0) for c in convs)
    avg_duration = round(total_duration / total_sessions, 1) if total_sessions else 0.0
    successful_sessions = sum(1 for c in convs if (c.duration_seconds or 0) > 0 or bool(c.encrypted_transcript))
    failed_sessions = total_sessions - successful_sessions

    daily_counts: Dict[str, Dict[str, int]] = {}
    for c in convs:
        day_key = c.created_at.date().isoformat() if c.created_at else "unknown"
        if day_key not in daily_counts:
            daily_counts[day_key] = {"date": day_key, "sessions": 0, "duration_seconds": 0}
        daily_counts[day_key]["sessions"] += 1
        daily_counts[day_key]["duration_seconds"] += int(c.duration_seconds or 0)

    recovery_events = int(
        db.execute(
            select(func.count(AuditLog.id)).where(
                AuditLog.action.in_(["VOICE_SESSION_RECOVERED", "VOICE_STREAM_RENEWED"])
            )
        ).scalar() or 0
    )

    return {
        "total_sessions": total_sessions,
        "total_duration_seconds": total_duration,
        "average_duration_seconds": avg_duration,
        "successful_sessions": successful_sessions,
        "failed_sessions": failed_sessions,
        "connection_recovery_events": recovery_events,
        "daily_usage": sorted(daily_counts.values(), key=lambda x: x["date"], reverse=True)[:14],
        "aws_billing_status": "pending_aws_permissions",
        "aws_billing_note": "Live AWS Cost Explorer / Bedrock billing metrics require explicit AWS IAM billing permissions (pending approval).",
    }
