"""Atomic staff rescheduling in synthetic SQLite; no real booking or notification."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import importlib.util
import uuid
import pytest
from sqlalchemy import select, create_engine, inspect
from sqlalchemy.exc import OperationalError
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models import Base, AuditLog, CompanyVisitReservation, CompanyVisitRequest
from app.api.v1 import company_visits as api
from app.core.config import settings
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal, ROOT
from test_phase14_company_visit_reservations import submit, confirm, migration
from test_phase14_legacy_rest_boundary import staff_headers, customer_headers


def body(item, **extra):
    return dict(operation_id=str(uuid.uuid4()), expected_revision=0, slot_date=item['preferred_date'], slot_minute=600, confirmed_reschedule=True) | extra


def move(client, staff, item, payload):
    return client.post(f"{ROOT}/staff/{item['id']}/reschedule",headers=staff_headers(staff),json=payload)


def events(db):
    return db.scalars(select(AuditLog).where(AuditLog.action==api._RESCHEDULE_ACTION)).all()


def test_reschedule_new_date_retry_and_history(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal
    item,_=submit(client,customers[0]); assert confirm(client,users[2],item).json()['reservation_revision']==0
    new_day=(datetime.fromisoformat(item['preferred_date']).date()+timedelta(days=1)).isoformat()
    req=body(item,slot_date=new_day); result=move(client,users[2],item,req)
    assert result.status_code==200,result.text
    data=result.json(); assert data['scheduled_start'].startswith(new_day+'T10:00:00') and data['reservation_revision']==1
    assert data['preferred_date']==item['preferred_date'] and not data['notification_sent']
    assert move(client,users[2],item,req).json()==data
    assert len(events(db))==1 and events(db)[0].meta_info['previous_minute']==570
    assert events(db)[0].meta_info['previous_date']==item['preferred_date']
    assert client.get(ROOT,headers=customer_headers(customers[0])).json()==[data]
    assert confirm(client,users[2],item,slot_minute=600).status_code==409
    another,_=submit(client,customers[0]); assert confirm(client,users[2],another).status_code==200
    assert move(client,users[2],item,body(item,expected_revision=1,slot_minute=630)).status_code==200
    assert move(client,users[2],item,req).status_code==409
    assert len(events(db))==2
    assert client.post(f"{ROOT}/{item['id']}/cancel",headers=customer_headers(customers[0])).json()['reservation_revision'] is None
    assert db.get(CompanyVisitReservation,uuid.UUID(item['id'])).active_minute is None


def test_conflict_preserves_both_slots(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal
    a,_=submit(client,customers[0]); b,_=submit(client,customers[0]); assert confirm(client,users[2],a).status_code==200; assert confirm(client,users[2],b,slot_minute=600).status_code==200
    assert move(client,users[2],a,body(a)).status_code==409
    assert db.get(CompanyVisitReservation,uuid.UUID(a['id'])).active_minute==570
    assert db.get(CompanyVisitReservation,uuid.UUID(b['id'])).active_minute==600
    assert not events(db)


@pytest.mark.parametrize('mode,code',[('wrong_company',404),('platform',403),('customer',403),('inactive',403),('reassigned',404),('unverified',404),('unconfirmed',422),('invalid_minute',422),('invalid_revision',422),('stale',409),('same_slot',422),('past',422),('too_far',422),('dry_run',409),('unpublished',404),('no_reservation',409),('cancelled',409),('changed_catalogue',409)])
def test_reschedule_rejections(accounts,visit_portal,monkeypatch,mode,code):
    db,companies,users,customers=accounts; client,datasets=visit_portal
    item,_=submit(client,customers[0]); actor=users[2]; req=body(item)
    if mode!='no_reservation': assert confirm(client,actor,item).status_code==200
    if mode=='wrong_company': actor=users[3]
    elif mode=='platform': actor=users[4]
    elif mode=='customer': actor=users[0]
    elif mode=='inactive': actor.is_active=False
    elif mode=='reassigned': users[0].company_id=companies[1].id
    elif mode=='unverified': customers[0].is_verified=False
    elif mode=='unconfirmed': req['confirmed_reschedule']=False
    elif mode=='invalid_minute': req['slot_minute']=601
    elif mode=='invalid_revision': req['expected_revision']=True
    elif mode=='stale': req['expected_revision']=1
    elif mode=='same_slot': req['slot_minute']=570
    elif mode=='past': req['slot_date']='2000-01-01'
    elif mode=='too_far': req['slot_date']='2099-01-01'
    elif mode=='dry_run': monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    elif mode=='unpublished': rec=datasets[0][1]; rec.raw_data={**rec.raw_data,'Publish_To_AI':False}
    elif mode=='cancelled': assert client.post(f"{ROOT}/{item['id']}/cancel",headers=customer_headers(customers[0])).status_code==200
    elif mode=='changed_catalogue': db.get(CompanyVisitRequest,uuid.UUID(item['id'])).record_id=uuid.uuid4()
    db.commit(); result=move(client,actor,item,req); assert result.status_code==code,result.text
    row=db.get(CompanyVisitReservation,uuid.UUID(item['id']))
    if row: assert row.revision==0 and row.slot_minute==570
    assert not events(db)


def test_failed_commit_and_operation_payload_mismatch(accounts,visit_portal,monkeypatch):
    db,_,users,customers=accounts; client,_=visit_portal
    item,_=submit(client,customers[0]); assert confirm(client,users[2],item).status_code==200; req=body(item)
    def fail(): raise OperationalError('synthetic',{},Exception('synthetic'))
    with monkeypatch.context() as m:
        m.setattr(db,'commit',fail); assert move(client,users[2],item,req).status_code==503
    assert db.get(CompanyVisitReservation,uuid.UUID(item['id'])).active_minute==570 and not events(db)
    assert move(client,users[2],item,req).status_code==200
    assert move(client,users[2],item,{**req,'slot_minute':630}).status_code==409
    assert len(events(db))==1


def revision_migration():
    p=Path(__file__).resolve().parents[1]/'alembic/versions/0010_visit_reschedule_revision.py'
    spec=importlib.util.spec_from_file_location('revision_migration',p); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod


def test_revision_migration_roundtrip():
    engine=create_engine('sqlite:///:memory:'); Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name!='company_visit_reservations'])
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            migration().upgrade(); m=revision_migration(); m.upgrade()
            assert {x['name'] for x in inspect(conn).get_columns('company_visit_reservations')}=={x.name for x in CompanyVisitReservation.__table__.columns}
            m.downgrade(); assert 'revision' not in {x['name'] for x in inspect(conn).get_columns('company_visit_reservations')}
    engine.dispose()


def test_revision_migration_downgrade_guard(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal
    item,_=submit(client,customers[0]); assert confirm(client,users[2],item).status_code==200; assert move(client,users[2],item,body(item)).status_code==200
    with Operations.context(MigrationContext.configure(db.connection())):
        with pytest.raises(RuntimeError,match='preserve revision'): revision_migration().downgrade()
    assert len(events(db))==1


def test_parallel_reschedules_same_target_preserve_loser(accounts,visit_portal,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy.orm import Session
    from fastapi import HTTPException
    db,_,users,customers=accounts; client,_=visit_portal
    a,_=submit(client,customers[0]); b,_=submit(client,customers[0]); actor_id=users[2].id
    assert confirm(client,users[2],a).status_code==200
    assert confirm(client,users[2],b,slot_minute=630).status_code==200
    target=create_engine('sqlite:///'+str(tmp_path/'reschedule.sqlite3'),connect_args={'timeout':10})
    db.commit()
    with target.connect() as conn:
        db.connection().connection.driver_connection.backup(conn.connection.driver_connection)
    db.rollback(); barrier=Barrier(2)
    from app.models import User
    def worker(item):
        with Session(target) as session:
            actor=session.get(User,actor_id); barrier.wait(timeout=10)
            try:
                row=api.reschedule_visit(uuid.UUID(item['id']),api.RescheduleVisitInput(**body(item)),actor,session)
                assert row.reservation_revision==1
                return 200
            except HTTPException as exc: return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: codes=list(pool.map(worker,[a,b]))
    assert sorted(codes) in ([200,409],[200,503]),codes
    with Session(target) as session:
        rows=session.scalars(select(CompanyVisitReservation)).all()
        assert len(rows)==2 and sorted(x.revision for x in rows)==[0,1]
        assert {x.active_minute for x in rows} in ({570,600},{600,630})
        assert len(events(session))==1
    target.dispose()


def test_past_reservation_cannot_be_rewritten(accounts,visit_portal):
    db,_,users,customers=accounts; client,_=visit_portal
    item,_=submit(client,customers[0]); assert confirm(client,users[2],item).status_code==200
    row=db.get(CompanyVisitReservation,uuid.UUID(item['id'])); row.slot_date=datetime.now(timezone.utc).date()-timedelta(days=1); db.commit()
    assert move(client,users[2],item,body(item)).status_code==409
    assert row.revision==0 and not events(db)
