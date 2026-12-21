"""Internal CRM stages, using synthetic accounts only."""
import uuid
from pathlib import Path
import importlib.util
import pytest
from sqlalchemy import select, create_engine, inspect
from sqlalchemy.exc import OperationalError
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models import Base, AuditLog, CompanyVisitCRM, CompanyVisitReservation
from app.api.v1 import company_visits as api
from app.core.config import settings
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal, ROOT
from test_phase14_company_visit_reservations import submit, confirm
from test_phase14_legacy_rest_boundary import staff_headers, customer_headers


def payload(**kw):
    return dict(operation_id=str(uuid.uuid4()), expected_revision=0, stage='reviewed', confirmed_update=True) | kw


def change(client, user, item, body):
    return client.post(f"{ROOT}/staff/{item['id']}/crm", headers=staff_headers(user), json=body)


def events(db):
    return db.scalars(select(AuditLog).where(AuditLog.action==api._CRM_ACTION)).all()


def test_lifecycle_replay_and_booking_unchanged(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal
    item,_=submit(client,customers[0]); actor=users[2]; h=staff_headers(actor)
    confirmed=confirm(client,actor,item).json()
    assert client.get(ROOT+'/staff/crm',headers=h).json()[0]['stage']=='new'
    body=payload(); r=change(client,actor,item,body); assert r.status_code==200,r.text
    assert r.json()['stage']=='reviewed' and r.json()['revision']==1 and r.json()['visit']==confirmed
    assert change(client,actor,item,body).json()==r.json()
    assert change(client,actor,item,payload(expected_revision=1,stage='follow_up')).json()['revision']==2
    assert change(client,actor,item,body).status_code==409
    assert change(client,actor,item,payload(expected_revision=2,stage='closed')).json()['stage']=='closed'
    assert change(client,actor,item,payload(expected_revision=3)).status_code==409
    assert len(events(db))==3 and all(e.meta_info['notification_sent'] is False for e in events(db))
    assert client.get(ROOT,headers=customer_headers(customers[0])).json()==[confirmed]
    assert client.get(ROOT+'/staff/crm',headers=staff_headers(users[3])).json()==[]
    assert client.post(f"{ROOT}/{item['id']}/cancel",headers=customer_headers(customers[0])).status_code==200
    assert client.get(ROOT+'/staff/crm',headers=h).json()[0]['stage']=='closed'

@pytest.mark.parametrize('mode,code',[('other_company',404),('platform',403),('customer',403),('inactive',403),('reassigned',404),('unverified',404),('no_confirm',422),('bool_revision',422),('spoof_company',422),('invalid_stage',422),('stale',409),('skip_review',409),('dry_run',409)])
def test_crm_rejections(accounts,visit_portal,monkeypatch,mode,code):
    db,companies,users,customers=accounts; client,_=visit_portal; item,_=submit(client,customers[0]); actor=users[2]; body=payload()
    if mode=='other_company': actor=users[3]
    elif mode=='platform': actor=users[4]
    elif mode=='customer': actor=users[0]
    elif mode=='inactive': actor.is_active=False
    elif mode=='reassigned': users[0].company_id=companies[1].id
    elif mode=='unverified': customers[0].is_verified=False
    elif mode=='no_confirm': body['confirmed_update']=False
    elif mode=='bool_revision': body['expected_revision']=True
    elif mode=='spoof_company': body['company_id']=str(companies[1].id)
    elif mode=='invalid_stage': body['stage']='sold'
    elif mode=='stale': body['expected_revision']=1
    elif mode=='skip_review': body['stage']='closed'
    elif mode=='dry_run': monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    db.commit(); r=change(client,actor,item,body); assert r.status_code==code,r.text
    assert not events(db) and db.get(CompanyVisitCRM,uuid.UUID(item['id'])) is None


def test_commit_rollback_and_payload_conflict(accounts,visit_portal,monkeypatch):
    db,_,users,customers=accounts; client,_=visit_portal; item,_=submit(client,customers[0]); actor=users[2]
    with monkeypatch.context() as m:
        def fail(): raise OperationalError('synthetic',{},Exception('synthetic'))
        m.setattr(db,'commit',fail)
        assert change(client,actor,item,payload()).status_code==503
    assert not events(db) and db.get(CompanyVisitCRM,uuid.UUID(item['id'])) is None
    body=payload(); assert change(client,actor,item,body).status_code==200
    assert change(client,actor,item,body|{'expected_revision':1,'stage':'follow_up'}).status_code==409
    assert len(events(db))==1


def test_cancelled_visit_independent_tracking(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal; item,_=submit(client,customers[0]); actor=users[2]
    assert client.post(f"{ROOT}/{item['id']}/cancel",headers=customer_headers(customers[0])).status_code==200
    r=change(client,actor,item,payload()); assert r.status_code==200,r.text
    assert r.json()['visit']['status']=='cancelled' and not r.json()['visit']['booking_confirmed']
    assert db.get(CompanyVisitReservation,uuid.UUID(item['id'])) is None
    assert client.get(ROOT+'/staff/crm',headers=customer_headers(customers[0])).status_code==403
    assert client.get(ROOT+'/staff/crm',headers=staff_headers(users[4])).status_code==403


def migration():
    path=Path(__file__).resolve().parents[1]/'alembic/versions/0011_company_visit_crm.py'
    spec=importlib.util.spec_from_file_location('synthetic_crm_migration',path); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def test_crm_migration_roundtrip():
    engine=create_engine('sqlite:///:memory:'); Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name!='company_visit_crm'])
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            m=migration(); m.upgrade(); assert {c['name'] for c in inspect(conn).get_columns('company_visit_crm')}=={c.name for c in CompanyVisitCRM.__table__.columns}; m.downgrade(); assert 'company_visit_crm' not in inspect(conn).get_table_names()
    engine.dispose()


def test_crm_nonempty_downgrade_guard(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal; item,_=submit(client,customers[0]); assert change(client,users[2],item,payload()).status_code==200
    with Operations.context(MigrationContext.configure(db.connection())):
        with pytest.raises(RuntimeError,match='preserve records'): migration().downgrade()
    assert len(events(db))==1


def test_parallel_stage_updates(accounts,visit_portal,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy.orm import Session
    from fastapi import HTTPException
    from app.models import User
    db,_,users,customers=accounts; client,_=visit_portal; item,_=submit(client,customers[0]); actor_id=users[2].id
    assert change(client,users[2],item,payload()).status_code==200
    target=create_engine('sqlite:///'+str(tmp_path/'crm.sqlite3'),connect_args={'timeout':10}); db.commit()
    with target.connect() as conn: db.connection().connection.driver_connection.backup(conn.connection.driver_connection)
    db.rollback(); barrier=Barrier(2)
    def worker(stage):
        with Session(target) as session:
            actor=session.get(User,actor_id); barrier.wait(timeout=10)
            try:
                result=api.update_crm(uuid.UUID(item['id']),api.CRMInput(**payload(expected_revision=1,stage=stage)),actor,session)
                assert result.revision==2; return 200
            except HTTPException as exc: return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: codes=list(pool.map(worker,['follow_up','closed']))
    assert sorted(codes) in ([200,409],[200,503]),codes
    with Session(target) as session:
        assert session.get(CompanyVisitCRM,uuid.UUID(item['id'])).revision==2 and len(events(session))==2
    target.dispose()
