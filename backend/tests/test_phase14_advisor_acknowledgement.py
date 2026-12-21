"""Internal staff acknowledgement; no delivery claim, no schema change."""
import uuid
from unittest.mock import patch
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from app.core.config import settings
from app.core.security import create_access_token
from app.db.session import get_db
from app.models import AuditLog
from app.api.v1.admin import router
from app.services import company_advisor as service
from test_phase14_company_advisor import accounts, record


def ack_rows(db):
    return db.scalars(select(AuditLog).where(AuditLog.action==service.ACK_ACTION)).all()


def headers(user):
    return {'Authorization':'Bearer '+create_access_token({'sub':str(user.id),'role':user.role})}


@pytest.fixture
def client(accounts):
    app=FastAPI(); app.include_router(router,prefix='/api/v1')
    app.dependency_overrides[get_db]=lambda: accounts[0]
    with TestClient(app) as c: yield c


PATH='/api/v1/admin/company-advisor-requests'


def test_acknowledge_http_and_list_idempotent(accounts,client):
    db, companies, users, _=accounts
    ticket=record(accounts).data['handoff_ticket_id']
    second=record(accounts).data['handoff_ticket_id']
    original=db.get(AuditLog,uuid.UUID(hex=ticket.removeprefix('COMPANY-HANDOFF-')))
    before=dict(original.meta_info)
    path=f'{PATH}/{ticket}/acknowledge'
    assert client.get(PATH,headers=headers(users[2])).json()[0]['status']=='recorded'
    for _ in range(2):
        result=client.post(path,headers=headers(users[2]))
        assert result.status_code==200, result.text
        assert result.json()['status']=='acknowledged' and result.json()['notification_sent'] is False
    listed={x['ticket_id']:x for x in client.get(PATH,headers=headers(users[2])).json()}
    assert listed[ticket]['status']=='acknowledged' and listed[second]['status']=='recorded'
    events=ack_rows(db); assert len(events)==1 and events[0].user_id==users[2].id
    assert original.meta_info==before and original.action==service.ACTION
    assert events[0].meta_info['notification_sent'] is False


@pytest.mark.parametrize('actor,status',[(None,401),(0,403),(3,404),(4,403),(5,403)])
def test_ack_rejects_unauthorized_actor(accounts,client,actor,status):
    db, companies, users, _=accounts
    ticket=record(accounts).data['handoff_ticket_id']
    result=client.post(f'{PATH}/{ticket}/acknowledge',headers={} if actor is None else headers(users[actor]),json={'company_id':str(companies[0].id)})
    assert result.status_code==status, result.text
    assert not ack_rows(db)


@pytest.mark.parametrize('mode,status',[('moved',404),('inactive_requester',404),('inactive_staff',403),('dry_run',409),('malformed',404)])
def test_ack_current_membership_and_dry_run(accounts,client,monkeypatch,mode,status):
    db, companies, users, _=accounts
    ticket=record(accounts).data['handoff_ticket_id']
    if mode=='moved': users[0].company_id=companies[1].id
    if mode=='inactive_requester': users[0].is_active=False
    if mode=='inactive_staff': users[2].is_active=False
    if mode=='dry_run': monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    if mode=='malformed': ticket='invalid'
    db.commit()
    result=client.post(f'{PATH}/{ticket}/acknowledge',headers=headers(users[2]))
    assert result.status_code==status, result.text
    assert not ack_rows(db)


def test_ack_commit_failure_rollback(accounts,client):
    db,_,users,_=accounts
    ticket=record(accounts).data['handoff_ticket_id']
    with patch.object(db,'commit',side_effect=OperationalError('synthetic',{},Exception('failure'))):
        result=client.post(f'{PATH}/{ticket}/acknowledge',headers=headers(users[2]))
    assert result.status_code==503 and not ack_rows(db)
    assert client.get(PATH,headers=headers(users[2])).json()[0]['status']=='recorded'
    assert client.post(f'{PATH}/{ticket}/acknowledge',headers=headers(users[2])).status_code==200


def test_ack_conflicting_event_never_claims_success(accounts,client):
    db,companies,users,_=accounts
    ticket=record(accounts).data['handoff_ticket_id']
    request_id=uuid.UUID(hex=ticket.removeprefix('COMPANY-HANDOFF-'))
    db.add(AuditLog(id=service._ack_id(request_id), user_id=users[3].id,
        user_role='admin', action=service.ACK_ACTION, resource_type=service.RESOURCE,
        resource_id=str(companies[1].id), meta_info={'request_id':str(request_id)}))
    db.commit()
    assert client.post(f'{PATH}/{ticket}/acknowledge',headers=headers(users[2])).status_code==409
    assert client.get(PATH,headers=headers(users[2])).json()[0]['status']=='recorded'
    assert len(ack_rows(db))==1
