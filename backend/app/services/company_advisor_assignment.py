"""Internal self-assignment and closure; no contact or notification claims."""
import uuid
import re
from datetime import datetime, timezone
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from app.core.config import settings
from app.models import User, AuditLog
from app.services.company_advisor import RESOURCE, _visible_requests, _ack_id, _valid_ack, AdvisorAcknowledgementError as Error

ASSIGN='COMPANY_ADVISOR_ASSIGNED'
CLOSE='COMPANY_ADVISOR_CLOSED'
NS=uuid.UUID('57254741-0677-4a21-9674-43755d7b53e8')

def event_id(request_id,action): return uuid.uuid5(NS,str(request_id)+':'+action)

def event(db, request_id, company, action):
    row=db.get(AuditLog,event_id(request_id,action))
    if row is None: return None
    if row.action!=action or row.resource_type!=RESOURCE or row.resource_id!=str(company) or (row.meta_info or {}).get('request_id')!=str(request_id) or row.user_role not in ('admin','super_owner'):
        raise Error(409,'Advisor event conflict.')
    return row

def current_staff(db,staff_id,company):
    if company is None: raise Error(403,'Company staff required.')
    role=db.scalar(select(User.role).where(User.id==staff_id,User.company_id==company,User.is_active.is_(True),User.role.in_(['admin','super_owner'])))
    if role is None: raise Error(403,'Company staff required.')
    return role

def request_row(db,ticket,company):
    m=re.fullmatch(r'COMPANY-HANDOFF-([0-9A-F]{32})',ticket)
    row=db.execute(_visible_requests(company).where(AuditLog.id==uuid.UUID(hex=m.group(1)))).one_or_none() if m else None
    if row is None: raise Error(404,'Advisor request not found.')
    return row

def view(db,row,company,staff_id):
    assigned=event(db,row.id,company,ASSIGN); closed=event(db,row.id,company,CLOSE)
    if closed and (not assigned or assigned.user_id!=closed.user_id): raise Error(409,'Advisor event conflict.')
    active=bool(assigned and assigned.user_id and db.scalar(select(User.id).where(User.id==assigned.user_id,User.company_id==company,User.is_active.is_(True),User.role.in_(['admin','super_owner']))))
    return {'ticket_id':'COMPANY-HANDOFF-'+row.id.hex.upper(),'state':'closed' if closed else 'assigned' if assigned else 'unassigned','assigned_to_me':bool(assigned and assigned.user_id==staff_id and active),'assignee_active':active,'notification_sent':False}

def list_assignments(db,staff_id,company,limit):
    current_staff(db,staff_id,company)
    rows=db.execute(_visible_requests(company).order_by(AuditLog.timestamp.desc(),AuditLog.id.desc()).limit(limit)).all()
    return [view(db,row,company,staff_id) for row in rows]

def change(db,*,staff_id,company,ticket,action):
    if settings.DRY_RUN_TEST_MODE: raise Error(409,'Dry-run mode: no advisor change.')
    if action not in (ASSIGN,CLOSE): raise Error(422,'Unknown advisor action.')
    try:
        role=current_staff(db,staff_id,company)
        # Acquire write locks with unchanged values. SQLite serializes writers; PostgreSQL locks the rows.
        staff_lock=db.execute(update(User).where(User.id==staff_id,User.company_id==company,User.is_active.is_(True),User.role==role).values(updated_at=User.updated_at))
        if staff_lock.rowcount!=1: raise Error(403,'Company staff required.')
        row=request_row(db,ticket,company)
        customer_lock=db.execute(update(User).where(User.id==row.user_id,User.company_id==company,User.is_active.is_(True),User.role=='customer').values(updated_at=User.updated_at))
        if customer_lock.rowcount!=1: raise Error(404,'Advisor request not found.')
        row=request_row(db,ticket,company)
        if not _valid_ack(db.get(AuditLog,_ack_id(row.id)),row.id,company): raise Error(409,'Acknowledge the request first.')
        assigned=event(db,row.id,company,ASSIGN); closed=event(db,row.id,company,CLOSE)
        if action==ASSIGN:
            if closed or (assigned and assigned.user_id!=staff_id): raise Error(409,'Request already assigned or closed.')
        elif not assigned or assigned.user_id!=staff_id: raise Error(403,'Only the assigned active advisor can close this request.')
        existing=assigned if action==ASSIGN else closed
        if existing is None:
            db.add(AuditLog(id=event_id(row.id,action),user_id=staff_id,user_role=role,action=action,resource_type=RESOURCE,resource_id=str(company),timestamp=datetime.now(timezone.utc),meta_info={'request_id':str(row.id),'notification_sent':False}))
            try: db.commit()
            except IntegrityError:
                db.rollback(); current_staff(db,staff_id,company); row=request_row(db,ticket,company)
                winner=event(db,row.id,company,action)
                if not winner or winner.user_id!=staff_id: raise Error(409,'Advisor operation conflict; refresh.')
        result=view(db,row,company,staff_id)
        if db.in_transaction(): db.commit()
        return result
    except Error:
        db.rollback(); raise
    except SQLAlchemyError as exc:
        db.rollback(); raise Error(503,'Advisor storage unavailable; refresh.') from exc
