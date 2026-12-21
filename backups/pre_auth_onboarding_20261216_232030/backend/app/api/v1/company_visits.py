"""Explicit authenticated visit requests and separate company reservations. No external delivery."""
import uuid
from datetime import date, datetime, timezone, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from app.api.deps import get_current_customer, require_role
from app.core.config import settings
from app.db.base import utc_now
from app.db.session import get_db
from app.models import Customer, User, CompanyVisitRequest, CompanyVisitReservation, CompanyVisitCRM, AuditLog, DynamicDataset, DynamicDatasetRecord
from app.services.dataset.retrieval import _is_public_actual_project

router = APIRouter(prefix='/company-visits', tags=['Company visit requests'])


class VisitInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    client_request_id: uuid.UUID
    property_identifier: str = Field(min_length=1, max_length=255)
    preferred_date: date
    confirmed_request: StrictBool

    @field_validator('property_identifier')
    @classmethod
    def validate_identifier(cls, value):
        if value != value.strip() or not value.isprintable():
            raise ValueError('Use the exact published property identifier.')
        return value


class VisitItem(BaseModel):
    id: uuid.UUID
    requester_user_id: uuid.UUID
    property_identifier: str
    preferred_date: date
    status: Literal['requested', 'confirmed', 'cancelled'] = Field(validation_alias='display_status')
    created_at: datetime
    cancelled_at: datetime | None
    booking_confirmed: bool = False
    scheduled_start: datetime | None = None
    reservation_revision: int | None = None
    notification_sent: Literal[False] = False

    model_config = ConfigDict(from_attributes=True)


def customer_scope(db, customer, *, lock=False):
    if not getattr(customer, 'is_verified', False):
        raise HTTPException(403, 'Verified company customer required.')
    stmt = select(User.id, User.company_id).join(Customer, Customer.user_id == User.id).where(
        Customer.id == customer.id, Customer.is_verified.is_(True),
        User.company_id.is_not(None), User.role == 'customer', User.is_active.is_(True))
    if lock:
        stmt = stmt.with_for_update()
    row = db.execute(stmt).one_or_none()
    if row is None:
        raise HTTPException(403, 'Verified company customer required.')
    return row.id, row.company_id


def current_staff_scope(db, user, *, lock=False):
    stmt = select(User.company_id).where(User.id == user.id, User.is_active.is_(True),
        User.role.in_(['admin','super_owner']), User.company_id.is_not(None))
    scope = db.scalar(stmt.with_for_update() if lock else stmt)
    if scope is None:
        raise HTTPException(403, 'Company-scoped staff required.')
    return scope


def visible(company_id):
    # Historical tenant snapshot plus current linked, verified, active requester.
    return select(CompanyVisitRequest).join(User, CompanyVisitRequest.requester_user_id == User.id).join(
        Customer, CompanyVisitRequest.customer_id == Customer.id).where(
        CompanyVisitRequest.company_id == company_id, User.company_id == company_id,
        User.role == 'customer', User.is_active.is_(True), Customer.user_id == User.id,
        Customer.is_verified.is_(True))


def own(db, customer, *, lock=False):
    user, company = customer_scope(db, customer, lock=lock)
    return user, company, visible(company).where(CompanyVisitRequest.requester_user_id == user,
        CompanyVisitRequest.customer_id == customer.id)


def require_write():
    if getattr(settings, 'DRY_RUN_TEST_MODE', False):
        raise HTTPException(409, 'Dry-run mode: no visit request changed.')


def published_record(db, company, identifier, *, lock=True):
    query=select(DynamicDataset).where(DynamicDataset.company_id == company,
        DynamicDataset.is_active.is_(True), DynamicDataset.status == 'active').limit(2)
    datasets = db.scalars(query.with_for_update() if lock else query).all()
    if len(datasets) != 1:
        raise HTTPException(409, 'A unique published company catalogue is required.')
    dataset = datasets[0]
    if ' '.join((dataset.domain_name or '').casefold().replace('-', ' ').split()) not in {'real estate', 'property', 'real estate property'}:
        raise HTTPException(409, 'This catalogue is not configured for property visit requests.')
    key = dataset.display_identifier
    if not key or key not in (dataset.approved_fields or []):
        raise HTTPException(409, 'Published property identifier is not approved.')
    # record_identifier is a derived index, not authority. Re-check exact raw approved field.
    rows = db.scalars(select(DynamicDatasetRecord).where(DynamicDatasetRecord.dataset_id == dataset.id,
        DynamicDatasetRecord.record_identifier == identifier).limit(2)).all()
    if len(rows) != 1:
        raise HTTPException(404 if not rows else 409, 'A unique published property is required.')
    row = rows[0]
    raw = row.raw_data or {}
    val = raw.get(key)
    if (not isinstance(val, (str, int)) or isinstance(val, bool) or str(val).strip() != identifier
            or not _is_public_actual_project(raw)):
        raise HTTPException(404, 'Published property not found.')
    return dataset.id, row.id


def existing_response(row, req):
    if row.property_identifier != req.property_identifier or row.preferred_date != req.preferred_date:
        raise HTTPException(409, 'Request identifier already used with different details.')
    return row


@router.post('', response_model=VisitItem)
def create_visit(req: VisitInput, customer=Depends(get_current_customer), db: Session=Depends(get_db)):
    return persist_visit(req, customer, db)


def persist_visit(req, customer, db, *, expected_scope=None):
    """Shared REST/voice request write; optional trusted session identity fence."""
    require_write()
    if not req.confirmed_request:
        raise HTTPException(422, 'Explicit visit request confirmation required.')
    try:
        user, company, query = own(db, customer, lock=True)
        if expected_scope is not None and (user, company) != expected_scope:
            raise HTTPException(403, 'Company session is no longer authorized.')
        replay = query.where(CompanyVisitRequest.client_request_id == req.client_request_id)
        row = db.scalar(replay)
        if row is not None:
            return existing_response(row, req)
        today = datetime.now(timezone.utc).date()
        if not today <= req.preferred_date <= today + timedelta(days=180):
            raise HTTPException(422, 'Preferred date must be within the next 180 days (UTC calendar).')
        dataset_id, record_id = published_record(db, company, req.property_identifier)
        row = CompanyVisitRequest(company_id=company, requester_user_id=user, customer_id=customer.id,
            client_request_id=req.client_request_id, dataset_id=dataset_id, record_id=record_id,
            property_identifier=req.property_identifier, preferred_date=req.preferred_date, status='requested')
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            user, company, query = own(db, customer)
            if expected_scope is not None and (user, company) != expected_scope:
                raise HTTPException(403, 'Company session is no longer authorized.')
            saved = db.scalar(query.where(CompanyVisitRequest.client_request_id == req.client_request_id))
            if saved is None:
                raise HTTPException(409, 'Visit request conflict.')
            return existing_response(saved, req)
        db.refresh(row)
        return row
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, 'Visit request storage unavailable.') from exc


@router.get('', response_model=list[VisitItem])
def customer_visits(limit: int=Query(50, ge=1, le=100), customer=Depends(get_current_customer), db: Session=Depends(get_db)):
    _, _, query = own(db, customer)
    try:
        return db.scalars(query.order_by(CompanyVisitRequest.created_at.desc(), CompanyVisitRequest.id.desc()).limit(limit)).all()
    except SQLAlchemyError as exc:
        raise HTTPException(503, 'Visit request storage unavailable.') from exc


@router.get('/staff', response_model=list[VisitItem])
def staff_visits(limit: int=Query(50, ge=1, le=100), user: User=Depends(require_role(['admin','super_owner'])), db: Session=Depends(get_db)):
    company = current_staff_scope(db, user)
    try:
        return db.scalars(visible(company).order_by(CompanyVisitRequest.created_at.desc(), CompanyVisitRequest.id.desc()).limit(limit)).all()
    except SQLAlchemyError as exc:
        raise HTTPException(503, 'Visit request storage unavailable.') from exc


@router.post('/{request_id}/cancel', response_model=VisitItem)
def cancel_visit(request_id: uuid.UUID, customer=Depends(get_current_customer), db: Session=Depends(get_db)):
    require_write()
    try:
        user, company, query = own(db, customer, lock=True)
        row = db.scalar(query.where(CompanyVisitRequest.id == request_id).with_for_update())
        if row is None:
            raise HTTPException(404, 'Visit request not found.')
        if row.status == 'requested':
            db.execute(update(CompanyVisitRequest).where(CompanyVisitRequest.id == request_id,
                CompanyVisitRequest.company_id == company, CompanyVisitRequest.customer_id == customer.id,
                CompanyVisitRequest.requester_user_id == user, CompanyVisitRequest.status == 'requested').values(
                    status='cancelled', cancelled_at=utc_now()))
            db.execute(update(CompanyVisitReservation).where(CompanyVisitReservation.request_id == request_id,
                CompanyVisitReservation.company_id == company, CompanyVisitReservation.active_minute.is_not(None)).values(
                    active_minute=None, released_at=utc_now()))
            db.commit()
            db.refresh(row)
        return row
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, 'Visit request cancellation unavailable.') from exc


class ConfirmVisitInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slot_minute: StrictInt = Field(ge=0, le=1410)
    confirmed_appointment: StrictBool


@router.post('/staff/{request_id}/confirm', response_model=VisitItem)
def confirm_visit(request_id: uuid.UUID, req: ConfirmVisitInput,
                  user: User=Depends(require_role(['admin','super_owner'])), db: Session=Depends(get_db)):
    """Reserve one future 30-minute UTC slot on the requested date. No notification."""
    require_write()
    if not req.confirmed_appointment or req.slot_minute % 30:
        raise HTTPException(422, 'Explicit confirmation and a half-hour UTC start are required.')
    try:
        company = current_staff_scope(db, user)
        # Conditional no-op update locks the request before inspecting slot state. SQLite
        # serializes writers; PostgreSQL locks the row. Never write through a stale read.
        query = visible(company).where(CompanyVisitRequest.id == request_id)
        row = db.scalar(query)
        if row is None:
            raise HTTPException(404, 'Visit request not found.')
        locked = db.execute(update(CompanyVisitRequest).where(CompanyVisitRequest.id == request_id,
            CompanyVisitRequest.company_id == company, CompanyVisitRequest.status == 'requested').values(status='requested'))
        if locked.rowcount != 1:
            raise HTTPException(409, 'Visit request is no longer active.')
        if current_staff_scope(db, user, lock=True) != company:
            raise HTTPException(403, 'Company session is no longer authorized.')
        row = db.scalar(query.execution_options(populate_existing=True).with_for_update())
        if row is None:
            raise HTTPException(404, 'Visit request not found.')
        saved = db.get(CompanyVisitReservation, request_id, populate_existing=True)
        if saved is not None:
            if saved.active_minute != req.slot_minute or saved.company_id != company or saved.slot_date != row.preferred_date:
                raise HTTPException(409, 'An existing reservation cannot be changed here.')
            db.commit()
            db.refresh(row)
            return row
        start = datetime.combine(row.preferred_date, datetime.min.time(), timezone.utc) + timedelta(minutes=req.slot_minute)
        if start <= datetime.now(timezone.utc):
            raise HTTPException(422, 'The allocated slot must be in the future.')
        # Do not silently bind an old request to a different publication or reused identifier.
        if published_record(db, company, row.property_identifier) != (row.dataset_id, row.record_id):
            raise HTTPException(409, 'Catalogue changed; a fresh visit request is required.')
        db.add(CompanyVisitReservation(request_id=row.id, company_id=company, confirmed_by=user.id,
            slot_date=row.preferred_date, slot_minute=req.slot_minute, active_minute=req.slot_minute))
        db.commit()
        db.refresh(row)
        return row
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Slot unavailable. Refresh the request queue before retrying.') from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, 'Appointment confirmation storage unavailable.') from exc


class RescheduleVisitInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    operation_id: uuid.UUID
    expected_revision: StrictInt = Field(ge=0, le=2147483646)
    slot_date: date
    slot_minute: StrictInt = Field(ge=0, le=1410)
    confirmed_reschedule: StrictBool


_RESCHEDULE_NAMESPACE = uuid.UUID('a9b9be72-bba8-4a3b-b0db-01a433df9291')
_RESCHEDULE_ACTION = 'COMPANY_VISIT_RESCHEDULED'


def slot_start(day, minute):
    return datetime.combine(day, datetime.min.time(), timezone.utc) + timedelta(minutes=minute)


@router.post('/staff/{request_id}/reschedule', response_model=VisitItem)
def reschedule_visit(request_id: uuid.UUID, req: RescheduleVisitInput,
                     user: User=Depends(require_role(['admin','super_owner'])), db: Session=Depends(get_db)):
    """Atomically replace a future reservation and append immutable history; never release first."""
    require_write()
    if not req.confirmed_reschedule or req.slot_minute % 30:
        raise HTTPException(422, 'Explicit rescheduling confirmation and a half-hour UTC start are required.')
    try:
        company = current_staff_scope(db, user)
        query = visible(company).where(CompanyVisitRequest.id == request_id)
        if db.scalar(query) is None:
            raise HTTPException(404, 'Visit request not found.')
        locked = db.execute(update(CompanyVisitRequest).where(CompanyVisitRequest.id == request_id,
            CompanyVisitRequest.company_id == company, CompanyVisitRequest.status == 'requested').values(status='requested'))
        if locked.rowcount != 1:
            raise HTTPException(409, 'Visit request is no longer active.')
        if current_staff_scope(db, user, lock=True) != company:
            raise HTTPException(403, 'Company session is no longer authorized.')
        row = db.scalar(query.execution_options(populate_existing=True).with_for_update())
        if row is None:
            raise HTTPException(404, 'Visit request not found.')
        saved = db.get(CompanyVisitReservation, request_id, populate_existing=True)
        if saved is None or saved.company_id != company or saved.active_minute is None:
            raise HTTPException(409, 'An active reservation is required.')
        event_id = uuid.uuid5(_RESCHEDULE_NAMESPACE, f'{company}:{request_id}:{req.operation_id}')
        event = db.get(AuditLog, event_id)
        requested = {'request_id': str(request_id), 'expected_revision': req.expected_revision,
            'new_date': req.slot_date.isoformat(), 'new_minute': req.slot_minute,
            'result_revision': req.expected_revision + 1, 'notification_sent': False}
        if event is not None:
            meta = event.meta_info or {}
            if (event.action != _RESCHEDULE_ACTION or event.resource_type != 'company_visit_reservation'
                or event.resource_id != str(company) or event.user_role not in ('admin','super_owner')
                or any(meta.get(k) != v for k,v in requested.items())
                or saved.revision != req.expected_revision + 1 or saved.slot_date != req.slot_date
                or saved.active_minute != req.slot_minute):
                raise HTTPException(409, 'Rescheduling operation conflicts with current reservation. Refresh.')
            db.commit()
            db.refresh(row)
            return row
        if saved.revision != req.expected_revision:
            raise HTTPException(409, 'Reservation changed. Refresh before rescheduling.')
        now = datetime.now(timezone.utc)
        if slot_start(saved.slot_date, saved.slot_minute) <= now:
            raise HTTPException(409, 'Only future appointments can be rescheduled.')
        if not now.date() <= req.slot_date <= now.date() + timedelta(days=180) or slot_start(req.slot_date,req.slot_minute) <= now:
            raise HTTPException(422, 'New slot must be in the future within 180 days (UTC).')
        if (saved.slot_date, saved.slot_minute) == (req.slot_date, req.slot_minute):
            raise HTTPException(422, 'Select a different appointment slot.')
        if published_record(db, company, row.property_identifier) != (row.dataset_id, row.record_id):
            raise HTTPException(409, 'Catalogue changed; a fresh visit request is required.')
        previous_date, previous_minute = saved.slot_date, saved.slot_minute
        changed = db.execute(update(CompanyVisitReservation).where(
            CompanyVisitReservation.request_id == request_id, CompanyVisitReservation.company_id == company,
            CompanyVisitReservation.revision == req.expected_revision, CompanyVisitReservation.active_minute.is_not(None)
        ).values(slot_date=req.slot_date, slot_minute=req.slot_minute, active_minute=req.slot_minute,
                 revision=req.expected_revision+1))
        if changed.rowcount != 1:
            raise HTTPException(409, 'Reservation changed. Refresh before rescheduling.')
        db.add(AuditLog(id=event_id, user_id=user.id, user_role=user.role, action=_RESCHEDULE_ACTION,
            resource_type='company_visit_reservation', resource_id=str(company),
            meta_info={**requested, 'previous_date': previous_date.isoformat(), 'previous_minute': previous_minute}))
        db.commit()
        db.refresh(row)
        return row
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'New slot unavailable. Refresh to check the existing reservation.') from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, 'Rescheduling storage unavailable. Refresh to check current status.') from exc


# Internal CRM states do not authorize contact, alter a booking, or imply a sale.
_CRM_ACTION = 'COMPANY_VISIT_CRM_STAGE_CHANGED'
_CRM_NAMESPACE = uuid.UUID('823f9125-5420-4e70-a91d-b6801731ff4d')
_CRM_TRANSITIONS = {'new': {'reviewed'}, 'reviewed': {'follow_up', 'closed'},
                    'follow_up': {'reviewed', 'closed'}, 'closed': set()}


class CRMItem(BaseModel):
    visit: VisitItem
    stage: Literal['new', 'reviewed', 'follow_up', 'closed']
    revision: int
    updated_at: datetime | None


class CRMInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    operation_id: uuid.UUID
    expected_revision: StrictInt = Field(ge=0, le=2147483646)
    stage: Literal['reviewed', 'follow_up', 'closed']
    confirmed_update: StrictBool


def crm_item(row, state):
    if state is not None and state.company_id != row.company_id:
        raise HTTPException(409, 'CRM scope mismatch.')
    return CRMItem(visit=VisitItem.model_validate(row), stage=state.stage if state else 'new',
                   revision=state.revision if state else 0, updated_at=state.updated_at if state else None)


@router.get('/staff/crm', response_model=list[CRMItem])
def staff_crm(limit: int=Query(50, ge=1, le=100), user: User=Depends(require_role(['admin','super_owner'])), db: Session=Depends(get_db)):
    try:
        company = current_staff_scope(db, user)
        rows = db.scalars(visible(company).order_by(CompanyVisitRequest.created_at.desc(), CompanyVisitRequest.id.desc()).limit(limit)).all()
        states = {s.request_id:s for s in db.scalars(select(CompanyVisitCRM).where(CompanyVisitCRM.request_id.in_([r.id for r in rows]))).all()} if rows else {}
        return [crm_item(row, states.get(row.id)) for row in rows]
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, 'CRM storage unavailable.') from exc


@router.post('/staff/{request_id}/crm', response_model=CRMItem)
def update_crm(request_id: uuid.UUID, req: CRMInput, user: User=Depends(require_role(['admin','super_owner'])), db: Session=Depends(get_db)):
    require_write()
    if not req.confirmed_update:
        raise HTTPException(422, 'Explicit internal CRM update confirmation required.')
    try:
        company = current_staff_scope(db, user)
        query = visible(company).where(CompanyVisitRequest.id == request_id)
        if db.scalar(query) is None:
            raise HTTPException(404, 'Visit request not found.')
        # Serialize even cancelled visits; CRM is independent from appointment status.
        locked = db.execute(update(CompanyVisitRequest).where(CompanyVisitRequest.id == request_id,
            CompanyVisitRequest.company_id == company).values(status=CompanyVisitRequest.status))
        if locked.rowcount != 1 or current_staff_scope(db, user, lock=True) != company:
            raise HTTPException(403, 'Company session is no longer authorized.')
        row = db.scalar(query.execution_options(populate_existing=True).with_for_update())
        if row is None:
            raise HTTPException(404, 'Visit request not found.')
        state = db.get(CompanyVisitCRM, request_id, populate_existing=True)
        old = crm_item(row, state)
        event_id = uuid.uuid5(_CRM_NAMESPACE, f'{company}:{request_id}:{req.operation_id}')
        event = db.get(AuditLog, event_id)
        meta = {'request_id':str(request_id), 'expected_revision':req.expected_revision,
                'stage':req.stage, 'result_revision':req.expected_revision+1, 'notification_sent':False}
        if event is not None:
            if (event.action != _CRM_ACTION or event.resource_type != 'company_visit_crm' or event.resource_id != str(company)
                or event.user_id != user.id or any((event.meta_info or {}).get(k) != v for k,v in meta.items())
                or old.stage != req.stage or old.revision != req.expected_revision+1):
                raise HTTPException(409, 'CRM operation conflicts with current state. Refresh.')
            db.commit()
            return old
        if old.revision != req.expected_revision or req.stage not in _CRM_TRANSITIONS[old.stage]:
            raise HTTPException(409, 'CRM state changed or transition unavailable. Refresh.')
        now = utc_now()
        if state is None:
            state = CompanyVisitCRM(request_id=request_id, company_id=company, stage=req.stage,
                revision=1, updated_by=user.id, updated_at=now)
            db.add(state)
        else:
            changed = db.execute(update(CompanyVisitCRM).where(CompanyVisitCRM.request_id == request_id,
                CompanyVisitCRM.company_id == company, CompanyVisitCRM.revision == req.expected_revision).values(
                    stage=req.stage, revision=req.expected_revision+1, updated_by=user.id, updated_at=now))
            if changed.rowcount != 1:
                raise HTTPException(409, 'CRM state changed. Refresh.')
        db.add(AuditLog(id=event_id, user_id=user.id, user_role=user.role, action=_CRM_ACTION,
            resource_type='company_visit_crm', resource_id=str(company), meta_info={**meta,'previous_stage':old.stage}))
        db.commit()
        db.refresh(state)
        db.refresh(row)
        return crm_item(row, state)
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'CRM operation conflicted. Refresh.') from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, 'CRM storage unavailable. Refresh before retrying.') from exc
