"""Synthetic tenant-owned request queue; no confirmed booking or external delivery."""
import uuid
from datetime import datetime, timezone, timedelta
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, func, create_engine, inspect
from sqlalchemy.orm import Session
from alembic.migration import MigrationContext
from alembic.operations import Operations
import importlib.util
from pathlib import Path
from app.api.v1 import company_visits
from app.core.config import settings
from app.db.session import get_db
from app.models import CompanyVisitRequest, DynamicDataset, DynamicDatasetRecord, Lead, Appointment
from test_phase14_company_advisor import accounts
from test_phase14_legacy_rest_boundary import customer_headers, staff_headers

ROOT='/api/v1/company-visits'

@pytest.fixture
def visit_portal(accounts):
    db, companies, users, customers=accounts
    datasets=[]
    for company, identifier in zip(companies, ['Alpha-101','Beta-101']):
        dataset=DynamicDataset(company_id=company.id,name='Synthetic', filename='synthetic.csv',file_hash='0'*64,
            is_active=True,status='active',approved_fields=['Name'],display_identifier='Name',domain_name='Real Estate',metadata_registry={})
        db.add(dataset); db.flush()
        rec=DynamicDatasetRecord(dataset_id=dataset.id,sheet_name='Primary_Dataset',row_index=1,
            record_identifier=identifier,raw_data={'Name':identifier,'Secret':'private fixture','Record_Type':'actual_project','Verification_Status':'verified','Publish_To_AI':True},normalized_search={},voice_summary='synthetic')
        db.add(rec); datasets.append((dataset,rec))
    db.commit()
    app=FastAPI(); app.include_router(company_visits.router,prefix='/api/v1'); app.dependency_overrides[get_db]=lambda:db
    with TestClient(app) as client: yield client,datasets


def payload(**extra):
    return dict(client_request_id=str(uuid.uuid4()),property_identifier='Alpha-101',preferred_date=(datetime.now(timezone.utc).date()+timedelta(days=3)).isoformat(),confirmed_request=True,**{}) | extra


def counts(db):
    return tuple(db.scalar(select(func.count(t.id))) for t in (CompanyVisitRequest,Appointment,Lead))


def test_customer_submit_staff_crm_and_cancel(accounts,visit_portal):
    db,companies,users,customers=accounts; client,datasets=visit_portal; h=customer_headers(customers[0]); body=payload()
    response=client.post(ROOT,headers=h,json=body); assert response.status_code==200,response.text
    item=response.json(); assert item['status']=='requested' and not item['booking_confirmed'] and not item['notification_sent']
    assert 'private fixture' not in response.text and 'dataset_id' not in item
    assert counts(db)==(1,0,1)
    assert client.post(ROOT,headers=h,json=body).json()['id']==item['id']
    assert client.get(ROOT,headers=h).json()==[item]
    assert client.get(ROOT+'/staff',headers=staff_headers(users[2])).json()==[item]
    assert client.get(ROOT+'/staff',headers=staff_headers(users[3])).json()==[]
    assert client.get(ROOT,headers=customer_headers(customers[1])).json()==[]
    assert client.post(ROOT+'/'+item['id']+'/cancel',headers=customer_headers(customers[1])).status_code==404
    assert client.post(ROOT+'/'+item['id']+'/cancel',headers=staff_headers(users[2])).status_code==403
    cancelled=client.post(ROOT+'/'+item['id']+'/cancel',headers=h).json(); assert cancelled['status']=='cancelled' and cancelled['cancelled_at']
    assert client.post(ROOT+'/'+item['id']+'/cancel',headers=h).json()==cancelled
    assert client.post(ROOT,headers=h,json=body).json()==cancelled
    assert counts(db)==(1,0,1)

@pytest.mark.parametrize('mode,expected', [('unverified',403),('inactive',403),('wrong_role',403),('platform',403),('no_confirm',422),('string_confirm',422),('spoof_company',422),('cross_property',404),('past',422),('too_far',422),('dry_run',409),('missing_catalogue',409),('ambiguous_catalogue',409),('private_identifier',409),('unpublished',404),('renamed',404),('duplicate',409),('wrong_domain',409)])
def test_rejected_requests(accounts,visit_portal,monkeypatch,mode,expected):
    db,companies,users,customers=accounts; client,datasets=visit_portal; ds,rec=datasets[0]; h=customer_headers(customers[0]); body=payload()
    if mode=='unverified': h=customer_headers(customers[0],verified=False)
    elif mode=='inactive': users[0].is_active=False
    elif mode=='wrong_role': users[0].role='admin'
    elif mode=='platform': users[0].company_id=None
    elif mode=='no_confirm': body['confirmed_request']=False
    elif mode=='string_confirm': body['confirmed_request']='true'
    elif mode=='spoof_company': body['company_id']=str(companies[1].id)
    elif mode=='cross_property': body['property_identifier']='Beta-101'
    elif mode=='past': body['preferred_date']='2000-01-01'
    elif mode=='too_far': body['preferred_date']='2099-01-01'
    elif mode=='dry_run': monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    elif mode=='missing_catalogue': ds.status='archived'
    elif mode=='ambiguous_catalogue':
        db.add(DynamicDataset(company_id=companies[0].id,name='Another',filename='s.csv',file_hash='1'*64,is_active=True,status='active',metadata_registry={}))
    elif mode=='private_identifier': ds.approved_fields=['Other']
    elif mode=='unpublished': rec.raw_data={**rec.raw_data,'Publish_To_AI':False}
    elif mode=='renamed': rec.raw_data={**rec.raw_data,'Name':'Renamed'}
    elif mode=='duplicate': db.add(DynamicDatasetRecord(dataset_id=ds.id,sheet_name='Other',row_index=2,record_identifier='Alpha-101',raw_data=rec.raw_data,normalized_search={},voice_summary='x'))
    elif mode=='wrong_domain': ds.domain_name='Automotive'
    db.commit()
    response=client.post(ROOT,headers=h,json=body); assert response.status_code==expected,response.text
    assert counts(db)==(0,0,1)


def test_reassignment_and_idempotency_conflict(accounts,visit_portal):
    db,companies,users,customers=accounts; client,_=visit_portal; h=customer_headers(customers[0],company_id=str(companies[1].id)); body=payload()
    r=client.post(ROOT,headers=h,json=body); assert r.status_code==200,r.text; item=r.json()
    assert client.post(ROOT,headers=h,json={**body,'property_identifier':'Beta-101'}).status_code==409
    users[0].company_id=companies[1].id; db.commit()
    assert client.get(ROOT,headers=h).json()==[]
    assert client.get(ROOT+'/staff',headers=staff_headers(users[2])).json()==[]
    assert client.get(ROOT+'/staff',headers=staff_headers(users[3])).json()==[]
    assert client.post(ROOT+'/'+item['id']+'/cancel',headers=h).status_code==404
    assert client.get(ROOT+'/staff',headers=staff_headers(users[4])).status_code==403
    assert client.get(ROOT+'/staff',headers=h).status_code==403
    assert client.get(ROOT+'/staff').status_code==401
    assert counts(db)==(1,0,1)


def test_missing_schema_fails_closed(accounts,visit_portal):
    db,_,_,customers=accounts; client,_=visit_portal
    CompanyVisitRequest.__table__.drop(db.bind); db.rollback()
    h=customer_headers(customers[0]); assert client.get(ROOT,headers=h).status_code==503
    assert client.post(ROOT,headers=h,json=payload()).status_code==503


def test_migration_roundtrip_disposable_only():
    engine=create_engine('sqlite:///:memory:')
    from app.models import Base
    Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name!='company_visit_requests'])
    path=Path(__file__).resolve().parents[1]/'alembic/versions/0008_company_visit_requests.py'
    spec=importlib.util.spec_from_file_location('synthetic_visit_migration',path); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade(); assert 'company_visit_requests' in inspect(conn).get_table_names()
            assert {c['name'] for c in inspect(conn).get_columns('company_visit_requests')}=={c.name for c in CompanyVisitRequest.__table__.columns}
            mod.downgrade(); assert 'company_visit_requests' not in inspect(conn).get_table_names()
    engine.dispose()


def test_same_company_customer_cannot_read_or_cancel(accounts,visit_portal):
    from app.models import User,Customer
    db,companies,users,customers=accounts; client,_=visit_portal
    response=client.post(ROOT,headers=customer_headers(customers[0]),json=payload()); assert response.status_code==200
    other=User(email='other-customer@example.invalid',hashed_password='unused',role='customer',company_id=companies[0].id,is_active=True)
    db.add(other); db.flush(); customer=Customer(user_id=other.id,full_name='Other synthetic',phone='5550000010',is_verified=True); db.add(customer); db.commit()
    h=customer_headers(customer); assert client.get(ROOT,headers=h).json()==[]
    assert client.post(ROOT+'/'+response.json()['id']+'/cancel',headers=h).status_code==404
    assert client.post(ROOT,headers=h,json=payload()).status_code==200
    assert len(client.get(ROOT+'/staff',headers=staff_headers(users[2])).json())==2


def test_dry_run_cancel_and_failed_commit(accounts,visit_portal,monkeypatch):
    from sqlalchemy.exc import OperationalError
    db,_,_,customers=accounts; client,_=visit_portal; h=customer_headers(customers[0]); body=payload()
    with monkeypatch.context() as m:
        def failure(): raise OperationalError('synthetic',{},Exception('synthetic'))
        m.setattr(db,'commit',failure)
        assert client.post(ROOT,headers=h,json=body).status_code==503
    assert counts(db)==(0,0,1)
    response=client.post(ROOT,headers=h,json=body); assert response.status_code==200
    path=ROOT+'/'+response.json()['id']+'/cancel'
    with monkeypatch.context() as m:
        m.setattr(settings,'DRY_RUN_TEST_MODE',True)
        assert client.post(path,headers=h).status_code==409
    with monkeypatch.context() as m:
        m.setattr(db,'commit',failure)
        assert client.post(path,headers=h).status_code==503
    assert client.get(ROOT,headers=h).json()[0]['status']=='requested'


def test_nonempty_migration_downgrade_refused(accounts,visit_portal):
    db,_,_,customers=accounts; client,_=visit_portal
    assert client.post(ROOT,headers=customer_headers(customers[0]),json=payload()).status_code==200
    path=Path(__file__).resolve().parents[1]/'alembic/versions/0008_company_visit_requests.py'
    spec=importlib.util.spec_from_file_location('synthetic_visit_migration_guard',path); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    with Operations.context(MigrationContext.configure(db.connection())):
        with pytest.raises(RuntimeError,match='preserve records'):
            mod.downgrade()
    assert counts(db)==(1,0,1)
