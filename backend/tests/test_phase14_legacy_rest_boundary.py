"""Company accounts cannot access unnamespaced legacy business operations."""
import uuid
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from app.api.v1 import admin, appointments, customer, dataset_admin, ingestion, super_owner
from app.core.security import create_access_token
from app.db.session import get_db
from app.models import AuditLog, Customer, Lead, User
from app.models.appointment import Appointment
from app.api.deps import LEGACY_SCOPE_DENIED
from test_phase14_company_advisor import accounts

@pytest.fixture
def portal(accounts):
    db, companies, users, customers = accounts
    owner = User(email='synthetic-scoped-owner@example.invalid', hashed_password='unused', role='super_owner', company_id=companies[0].id, is_active=True)
    db.add(owner); db.commit()
    app = FastAPI()
    for module in (admin, appointments, customer, dataset_admin, ingestion, super_owner):
        app.include_router(module.router, prefix='/api/v1')
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client, owner

def staff_headers(user, **extra):
    return {'Authorization': 'Bearer '+create_access_token({'sub':str(user.id), 'role':user.role, **extra})}

def customer_headers(customer, *, verified=True, **extra):
    return {'Authorization': 'Bearer '+create_access_token({'sub':str(customer.id), 'customer_id':str(customer.id), 'role':'customer', 'is_verified':verified, **extra})}

ID = str(uuid.UUID(int=123))
STAFF_ROUTES = [
    ('GET','/admin/dashboard-summary'), ('GET','/admin/conversations'),
    ('GET','/admin/customers'), ('GET','/admin/customers/registered'),
    ('GET','/admin/customers/priority-ranking'), ('GET',f'/admin/customers/{ID}/details'),
    ('GET','/admin/offers'), ('POST','/admin/offers'),
    ('GET','/appointments'), ('GET','/appointments/reminders'),
    ('POST','/appointments/reminders/dispatch'), ('GET','/appointments/slots'),
    ('POST','/appointments'), ('GET',f'/appointments/{ID}'),
    ('PUT',f'/appointments/{ID}/reschedule'), ('DELETE',f'/appointments/{ID}'),
    ('PATCH',f'/appointments/{ID}/status'), ('GET','/ingestion/batches'),
    ('POST','/ingestion/preview'), ('POST','/ingestion/execute'),
    ('POST',f'/ingestion/rollback/{ID}'),
    ('GET','/super-owner/conversations/synthetic/transcript'),
    ('GET','/super-owner/conversations/synthetic/audio'), ('GET','/super-owner/audit-logs'),
]
@pytest.mark.parametrize('method,path', STAFF_ROUTES)
def test_company_staff_cannot_reach_legacy_route(accounts, portal, method, path):
    client, owner = portal; db=accounts[0]
    before = db.scalar(select(func.count(AuditLog.id)))
    result = client.request(method, '/api/v1'+path, headers=staff_headers(owner,company_id=None),
        params={'project_identifier':'synthetic','target_date':'2030-01-01'})
    assert result.status_code==403, result.text
    assert result.json()['detail']==LEGACY_SCOPE_DENIED
    assert db.scalar(select(func.count(AuditLog.id)))==before
    assert db.scalar(select(func.count(Appointment.id)))==0

CUSTOMER_ROUTES = [
    ('GET','/customer/leads'), ('GET','/customer/requirements'),
    ('PUT','/customer/requirements'), ('GET','/customer/site-visits'),
    ('GET','/customer/appointments'), ('GET','/appointments/slots'),
    ('POST','/appointments'), ('GET',f'/appointments/{ID}'),
    ('PUT',f'/appointments/{ID}/reschedule'), ('DELETE',f'/appointments/{ID}'),
]
@pytest.mark.parametrize('method,path', CUSTOMER_ROUTES)
def test_company_customer_cannot_access_legacy_business_records(accounts, portal, method, path):
    db, companies, users, customers=accounts; client,_=portal
    result=client.request(method,'/api/v1'+path,headers=customer_headers(customers[0],company_id=None),
        params={'project_identifier':'synthetic','target_date':'2030-01-01'},json={})
    assert result.status_code==403, result.text
    assert result.json()['detail']==LEGACY_SCOPE_DENIED
    assert db.scalar(select(func.count(Lead.id)))==1
    assert db.scalar(select(func.count(Appointment.id)))==0

def test_company_admin_scope_and_platform_admin_compatibility(accounts, portal):
    client,_=portal; db,_,users,_=accounts; path='/api/v1/admin/customers'
    assert client.get(path,headers=staff_headers(users[2])).status_code==403
    assert client.get(path,headers=staff_headers(users[4])).status_code==200
    assert client.get(path).status_code==401
    token=staff_headers(users[4]); users[4].company_id=accounts[1][0].id; db.commit()
    assert client.get(path,headers=token).status_code==403
    assert client.get('/api/v1/admin/company-advisor-requests',headers=token).status_code==200

def test_company_super_owner_dataset_scope(accounts,portal):
    client,owner=portal; _,companies,users,_=accounts; root='/api/v1/datasets'
    own=str(companies[0].id); other=str(companies[1].id); h=staff_headers(owner,company_id=other)
    assert [c['id'] for c in client.get(root+'/companies',headers=h).json()]==[own]
    assert client.get(root,headers=h).status_code==200
    assert client.get(root+'/active',headers=h,params={'company_id':own}).status_code==200
    for path in ('','/active',f'/{ID}'):
        assert client.get(root+path,headers=h,params={'company_id':other}).status_code==403
    assert client.get(root+'/companies',headers=staff_headers(users[5])).status_code==200
    assert client.get(root,headers=staff_headers(users[5]),params={'company_id':other}).status_code==200
    assert client.get('/api/v1/admin/company-advisor-requests',headers=h).status_code==200

def test_unverified_customer_requirements_cannot_write(accounts,portal):
    client,_=portal; db,_,_,customers=accounts
    resp=client.put('/api/v1/customer/requirements',headers=customer_headers(customers[0],verified=False),json={'preferred_location':'synthetic'})
    assert resp.status_code==403
    assert db.scalar(select(Lead.preferred_location)) is None
    assert client.get('/api/v1/customer/leads',headers=customer_headers(customers[0],verified=False)).json()==[]

def test_current_linked_customer_state_blocks_old_session(accounts,portal):
    client,_=portal; db,companies,_,_=accounts
    user=User(email='synthetic-platform-customer@example.invalid', hashed_password='unused', role='customer', is_active=True)
    db.add(user); db.flush()
    customer=Customer(user_id=user.id, full_name='Synthetic platform customer', phone='5550000099', is_verified=True)
    db.add(customer); db.commit()
    h=customer_headers(customer)
    assert client.get('/api/v1/customer/leads',headers=h).status_code==200
    user.is_active=False; db.commit()
    assert client.get('/api/v1/customer/leads',headers=h).status_code==403
    user.is_active=True; user.role='admin'; db.commit()
    assert client.get('/api/v1/customer/leads',headers=h).status_code==403
    user.role='customer'; user.company_id=companies[0].id; db.commit()
    assert client.get('/api/v1/customer/leads',headers=h).json()['detail']==LEGACY_SCOPE_DENIED

def test_platform_super_owner_audit_route_preserved(accounts,portal):
    client,_=portal
    assert client.get('/api/v1/super-owner/audit-logs',headers=staff_headers(accounts[2][5])).status_code==200
