"""Isolated tenant slot tests; no real appointments, notifications or databases."""
import importlib.util
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from threading import Barrier
import uuid
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select, func, inspect
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models import Base, CompanyVisitRequest, CompanyVisitReservation, User, Appointment
from app.api.v1 import company_visits as api
from app.core.config import settings
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal, payload, ROOT
from test_phase14_legacy_rest_boundary import customer_headers, staff_headers


def submit(client, customer, **extra):
    body=payload(**extra)
    r=client.post(ROOT,headers=customer_headers(customer),json=body)
    assert r.status_code==200,r.text
    return r.json(),body


def confirm(client, user, item, **extra):
    return client.post(f"{ROOT}/staff/{item['id']}/confirm",headers=staff_headers(user),json={"slot_minute":570,"confirmed_appointment":True,**extra})


def reservations(db):
    return db.scalars(select(CompanyVisitReservation)).all()


def test_allocate_replay_cancel_release_and_reuse(accounts,visit_portal):
    db,companies,users,customers=accounts; client,_=visit_portal
    item,body=submit(client,customers[0]); second,_=submit(client,customers[0])
    r=confirm(client,users[2],item); assert r.status_code==200,r.text
    confirmed=r.json(); assert confirmed['status']=='confirmed' and confirmed['booking_confirmed'] and not confirmed['notification_sent']
    assert confirmed['scheduled_start'].startswith(item['preferred_date']+'T09:30:00')
    assert confirm(client,users[2],item).json()==confirmed
    assert client.post(ROOT,headers=customer_headers(customers[0]),json=body).json()==confirmed
    assert confirmed in client.get(ROOT,headers=customer_headers(customers[0])).json()
    assert confirmed in client.get(ROOT+'/staff',headers=staff_headers(users[2])).json()
    assert confirm(client,users[2],item,slot_minute=600).status_code==409
    assert confirm(client,users[2],second).status_code==409
    assert len(reservations(db))==1
    canceled=client.post(f"{ROOT}/{item['id']}/cancel",headers=customer_headers(customers[0]))
    assert canceled.status_code==200,canceled.text
    assert canceled.json()['status']=='cancelled' and not canceled.json()['booking_confirmed'] and canceled.json()['scheduled_start'] is None
    assert reservations(db)[0].active_minute is None and reservations(db)[0].released_at is not None
    assert confirm(client,users[2],item).status_code==409
    assert confirm(client,users[2],second).status_code==200
    assert len(reservations(db))==2
    assert db.scalar(select(func.count(Appointment.id)))==0


def test_distinct_companies_same_slot(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal
    a,_=submit(client,customers[0]); b,_=submit(client,customers[1],property_identifier='Beta-101')
    assert confirm(client,users[2],a).status_code==200
    assert confirm(client,users[3],b).status_code==200
    assert len(reservations(db))==2
    assert client.get(ROOT+'/staff',headers=staff_headers(users[3])).json()[0]['id']==b['id']


@pytest.mark.parametrize('mode,expected', [('cross_company',404),('platform',403),('customer',403),('inactive_staff',403),('reassigned_staff',404),('reassigned_customer',404),('unverified_customer',404),('no_confirm',422),('string_confirm',422),('non_half_hour',422),('boolean_minute',422),('extra_scope',422),('past_slot',422),('dry_run',409),('unpublished',404),('changed_publication',409)])
def test_confirmation_rejections(accounts,visit_portal,monkeypatch,mode,expected):
    db,companies,users,customers=accounts; client,datasets=visit_portal; ds,rec=datasets[0]
    item,_=submit(client,customers[0]); actor=users[2]; extra={}
    if mode=='cross_company': actor=users[3]
    elif mode=='platform': actor=users[4]
    elif mode=='customer': actor=users[0]
    elif mode=='inactive_staff': actor.is_active=False
    elif mode=='reassigned_staff': actor.company_id=companies[1].id
    elif mode=='reassigned_customer': users[0].company_id=companies[1].id
    elif mode=='unverified_customer': customers[0].is_verified=False
    elif mode=='no_confirm': extra['confirmed_appointment']=False
    elif mode=='string_confirm': extra['confirmed_appointment']='true'
    elif mode=='non_half_hour': extra['slot_minute']=571
    elif mode=='boolean_minute': extra['slot_minute']=True
    elif mode=='extra_scope': extra['company_id']=str(companies[1].id)
    elif mode=='past_slot': db.get(CompanyVisitRequest,uuid.UUID(item['id'])).preferred_date=datetime.now(timezone.utc).date()-timedelta(days=1)
    elif mode=='dry_run': monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    elif mode=='unpublished': rec.raw_data={**rec.raw_data,'Publish_To_AI':False}
    elif mode=='changed_publication': db.get(CompanyVisitRequest,uuid.UUID(item['id'])).record_id=uuid.uuid4()
    db.commit()
    response=confirm(client,actor,item,**extra)
    assert response.status_code==expected,response.text
    assert reservations(db)==[]


def test_confirm_and_cancel_failed_commit_roll_back(accounts,visit_portal,monkeypatch):
    db,_,users,customers=accounts; client,_=visit_portal; item,_=submit(client,customers[0])
    def fail(): raise OperationalError('synthetic',{},Exception('synthetic'))
    with monkeypatch.context() as m:
        m.setattr(db,'commit',fail)
        assert confirm(client,users[2],item).status_code==503
    assert reservations(db)==[]
    assert confirm(client,users[2],item).status_code==200
    with monkeypatch.context() as m:
        m.setattr(db,'commit',fail)
        assert client.post(f"{ROOT}/{item['id']}/cancel",headers=customer_headers(customers[0])).status_code==503
    assert reservations(db)[0].active_minute==570
    assert client.get(ROOT,headers=customer_headers(customers[0])).json()[0]['status']=='confirmed'


def migration():
    path=Path(__file__).resolve().parents[1]/'alembic/versions/0009_company_visit_reservations.py'
    spec=importlib.util.spec_from_file_location('synthetic_slot_migration',path); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod


def test_migration_roundtrip():
    engine=create_engine('sqlite:///:memory:'); Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name!='company_visit_reservations'])
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mod=migration(); mod.upgrade()
            assert {c['name'] for c in inspect(conn).get_columns('company_visit_reservations')}=={c.name for c in CompanyVisitReservation.__table__.columns} - {"revision"}
            assert any(c['name']=='uq_company_visit_active_slot' for c in inspect(conn).get_unique_constraints('company_visit_reservations'))
            mod.downgrade(); assert 'company_visit_reservations' not in inspect(conn).get_table_names()
    engine.dispose()


def test_migration_nonempty_refused(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal; item,_=submit(client,customers[0]); assert confirm(client,users[2],item).status_code==200
    with Operations.context(MigrationContext.configure(db.connection())):
        with pytest.raises(RuntimeError,match='preserve records'): migration().downgrade()
    assert len(reservations(db))==1


def test_parallel_distinct_requests_same_company_slot(accounts,visit_portal,tmp_path):
    db,_,users,customers=accounts; client,_=visit_portal
    first,_=submit(client,customers[0]); second,_=submit(client,customers[0]); actor_id=users[2].id
    target=create_engine('sqlite:///'+str(tmp_path/'parallel.sqlite3'),connect_args={'timeout':10})
    db.commit()
    with target.connect() as conn:
        db.connection().connection.driver_connection.backup(conn.connection.driver_connection)
    db.rollback()
    barrier=Barrier(2)
    def worker(item):
        with Session(target) as session:
            actor=session.get(User,actor_id); barrier.wait(timeout=10)
            try:
                row=api.confirm_visit(uuid.UUID(item['id']),api.ConfirmVisitInput(slot_minute=570,confirmed_appointment=True),actor,session)
                assert row.booking_confirmed
                return 200
            except HTTPException as exc: return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes=list(pool.map(worker,[first,second]))
    assert sorted(codes) in ([200,409],[200,503]),codes
    with Session(target) as session:
        assert len(reservations(session))==1
    target.dispose()


def test_voice_replay_after_staff_confirmation_does_not_create_or_deny_reservation(accounts,visit_portal):
    from test_phase14_company_visit_voice import prepare, call
    db,_,users,_=accounts; client,_=visit_portal
    orch=prepare(accounts); first=call(orch); assert first.success
    item={'id':first.data['request_id']}
    assert confirm(client,users[2],item).status_code==200
    result=call(orch)
    assert not result.success and 'already has a reservation' in result.error_message
    assert 'booking_confirmed' not in result.data
    assert len(reservations(db))==1 and db.scalar(select(func.count(CompanyVisitRequest.id)))==1
