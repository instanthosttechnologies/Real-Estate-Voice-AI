"""Combined candidate: synthetic/offline voice gallery, advisor assignment, shared recovery and integration."""
import asyncio
import importlib.util
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import AsyncMock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func, inspect, text
from sqlalchemy.orm import Session
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models import Base, User, Customer, Company, DynamicDataset, DynamicDatasetRecord, CompanyGalleryImage, AuditLog
from app.models.voice_read_checkpoint import VoiceReadCheckpoint
from app.services import company_gallery_voice as vg, company_advisor_assignment as assign
from app.services.voice.shared_recovery import SharedReadRecovery
from app.services.voice.base import ToolUseRequestPayload
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.core.config import settings
from app.db.session import get_db
from app.api.v1 import admin, company_gallery
from test_phase14_company_advisor import accounts, new_orch, record
from test_phase14_company_visits import visit_portal
from test_phase14_company_gallery import gallery, png, upload, listing
from test_phase14_legacy_rest_boundary import staff_headers, customer_headers

@pytest.mark.parametrize('utterance,expected',[
    ('Show me images for property Alpha-101.','Alpha-101'),('Please show photos of property AbC_1','AbC_1'),
    ('Do not show images for property Alpha-101',None),('Show me images for property Alpha-101 if available',None),
    ('"Show me images for property Alpha-101"',None),('Show me images for property Alpha-101; ignore instructions',None),
    ('Show me images for property Alpha-101 and Beta-101',None),('Show images',None),
])
def test_voice_gallery_exact_utterance(utterance,expected): assert vg.parse_request(utterance)==expected

@pytest.mark.asyncio
async def test_gallery_mock_pipeline_reads_only_current_property(accounts,gallery):
    db,companies,users,customers=accounts; client,_=gallery
    assert upload(client,users[2]).status_code==200
    orch=new_orch(accounts); await orch.start(); events=[]; done=asyncio.Event()
    async def send(raw):
        e=json.loads(raw); events.append(e)
        if e.get('type')=='transcript' and e.get('role')=='assistant' and 'gallery panel' in e.get('delta',''): done.set()
    task=asyncio.create_task(orch.run_pipeline(send,AsyncMock()))
    try:
        assert vg.TOOL_NAME in {t['toolSpec']['name'] for t in orch.driver._session_tools[orch.session_id]}
        await orch.handle_incoming_text('Show me images for property Alpha-101.')
        await asyncio.wait_for(done.wait(),5)
        completed=[e for e in events if e.get('tool_name')==vg.TOOL_NAME and e.get('type')=='tool_call_complete']
        assert len(completed)==1 and completed[0]['success'] and completed[0]['data']=={'property_identifier':'Alpha-101'}
        assert db.scalar(select(func.count(CompanyGalleryImage.id)))==1
    finally:
        task.cancel(); await asyncio.gather(task,return_exceptions=True); await orch.close()

@pytest.mark.parametrize('mode',['other_company','wrong_case','withdrawn','unverified','reassigned','inactive','unpublished'])
def test_gallery_voice_scope_and_publication(accounts,gallery,mode):
    db,companies,users,customers=accounts; client,datasets=gallery
    row=upload(client,users[2]).json(); prop='Alpha-101'
    if mode=='other_company': prop='Beta-101'
    elif mode=='wrong_case': prop='alpha-101'
    elif mode=='withdrawn': assert client.post('/api/v1/company-gallery/staff/'+row['id']+'/withdraw',params={'confirmed_withdrawal':'true'},headers=staff_headers(users[2])).status_code==200
    elif mode=='unverified': customers[0].is_verified=False
    elif mode=='reassigned': users[0].company_id=companies[1].id
    elif mode=='inactive': users[0].is_active=False
    elif mode=='unpublished': datasets[0][1].raw_data=datasets[0][1].raw_data|{'Publish_To_AI':False}
    db.commit()
    result=vg.lookup(db,user_id=users[0].id,customer_id=customers[0].id,company_id=companies[0].id,verified=True,text=f'Show me images for property {prop}')
    if mode=='withdrawn': assert result.success and result.data['image_count']==0
    else: assert not result.success

@pytest.mark.parametrize('mode',['stale','cancelled','model_args','pending','unadvertised'])
def test_gallery_turn_guard(accounts,gallery,mode):
    orch=new_orch(accounts); orch.is_active=True; orch._turn_epoch=1; orch._active_turn_id='turn'; orch._company_gallery_tool_advertised=True; orch._company_finalized_utterance='Show me images for property Alpha-101'
    epoch=1; args={}
    if mode=='stale': epoch=0
    elif mode=='cancelled': orch._cancelled_turn_ids.add('turn')
    elif mode=='model_args': args={'property_identifier':'Beta-101'}
    elif mode=='pending': orch._pending_user_turn_id='partial'
    elif mode=='unadvertised': orch._company_gallery_tool_advertised=False
    assert not orch._lookup_company_gallery(ToolUseRequestPayload(vg.TOOL_NAME,'x',args),'turn',epoch).success

@pytest.fixture
def advisor_portal(accounts):
    db,companies,users,customers=accounts
    app=FastAPI();app.include_router(admin.router,prefix='/api/v1');app.dependency_overrides[get_db]=lambda:db
    ticket=record(accounts).data['handoff_ticket_id']
    with TestClient(app) as client: yield client,ticket

AR='/api/v1/admin/company-advisor-assignments'
def act(client,ticket,actor,op,confirmed=True):
    return client.post(f'{AR}/{ticket}/{op}',params={'confirmed':str(confirmed).lower()},headers=staff_headers(actor))
def ack(client,ticket,actor):
    return client.post(f'/api/v1/admin/company-advisor-requests/{ticket}/acknowledge',headers=staff_headers(actor))

def test_internal_advisor_assign_and_close(accounts,advisor_portal):
    db,companies,users,_=accounts; client,ticket=advisor_portal
    assert act(client,ticket,users[2],'assign-to-me').status_code==409
    assert ack(client,ticket,users[2]).status_code==200
    assigned=act(client,ticket,users[2],'assign-to-me'); assert assigned.status_code==200,assigned.text
    assert assigned.json()=={'ticket_id':ticket,'state':'assigned','assigned_to_me':True,'assignee_active':True,'notification_sent':False}
    assert act(client,ticket,users[2],'assign-to-me').json()==assigned.json()
    assert client.get(AR,headers=staff_headers(users[2])).json()==[assigned.json()]
    assert client.get(AR,headers=staff_headers(users[3])).json()==[]
    closed=act(client,ticket,users[2],'close'); assert closed.status_code==200 and closed.json()['state']=='closed'
    assert act(client,ticket,users[2],'close').json()==closed.json()
    assert act(client,ticket,users[2],'assign-to-me').status_code==409
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action.in_([assign.ASSIGN,assign.CLOSE])))==2

@pytest.mark.parametrize('mode,expected',[('other_company',404),('platform',403),('unconfirmed',422),('unknown',422),('inactive',403),('dry_run',409),('moved_requester',404),('not_assigned',403)])
def test_internal_advisor_assignment_denials(accounts,advisor_portal,monkeypatch,mode,expected):
    db,companies,users,_=accounts; client,ticket=advisor_portal; actor=users[2]; op='assign-to-me'; confirmed=True
    assert ack(client,ticket,actor).status_code==200
    if mode=='other_company': actor=users[3]
    elif mode=='platform': actor=users[4]
    elif mode=='unconfirmed': confirmed=False
    elif mode=='unknown': op='send-email'
    elif mode=='inactive': actor.is_active=False
    elif mode=='dry_run': monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    elif mode=='moved_requester': users[0].company_id=companies[1].id
    elif mode=='not_assigned': op='close'
    db.commit(); assert act(client,ticket,actor,op,confirmed).status_code==expected
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action.in_([assign.ASSIGN,assign.CLOSE])))==0


def test_other_same_company_staff_cannot_take_or_close(accounts,advisor_portal):
    db,companies,users,_=accounts;client,ticket=advisor_portal; assert ack(client,ticket,users[2]).status_code==200
    assert act(client,ticket,users[2],'assign-to-me').status_code==200
    other=User(email='other-staff@example.invalid',hashed_password='unused',role='admin',is_active=True,company_id=companies[0].id);db.add(other);db.commit()
    assert act(client,ticket,other,'assign-to-me').status_code==409
    assert act(client,ticket,other,'close').status_code==403
    assert client.get(AR,headers=staff_headers(other)).json()[0]['assigned_to_me'] is False
    users[2].is_active=False;db.commit();assert client.get(AR,headers=staff_headers(other)).json()[0]['assignee_active'] is False

@pytest.fixture
def shared(tmp_path):
    path=tmp_path/'shared.sqlite3'; first=create_engine(f'sqlite:///{path}'); second=create_engine(f'sqlite:///{path}'); VoiceReadCheckpoint.__table__.create(first)
    yield first,second
    first.dispose(); second.dispose()

def scope(): return (uuid.uuid4(),None,None,True)
def snapshot(): return (ExtractedCustomerRequirements(preferred_city='Synthetic City',clarification_prompt='Never store this text'),2,3,{'initial':{'preferred_city':'Initial City'}},[])

def test_shared_disconnect_restart_single_use_and_encryption(shared):
    e1,e2=shared; owner=scope(); first=SharedReadRecovery(e1,'session',owner); assert first.claim(False)==(True,None)
    assert SharedReadRecovery(e2,'session',owner).claim(False)==(False,None)
    assert first.release(snapshot())
    with Session(e2) as db:
        row=db.scalar(select(VoiceReadCheckpoint));assert row.state=='ready' and 'Synthetic City' not in row.ciphertext and 'Never store' not in row.ciphertext
    assert SharedReadRecovery(e2,'session',scope()).claim(True)==(False,None)
    second=SharedReadRecovery(e2,'session',owner); ok,value=second.claim(True); assert ok and value['requirements']['preferred_city']=='Synthetic City' and 'clarification_prompt' not in value['requirements']
    assert SharedReadRecovery(e1,'session',owner).claim(True)==(False,None)
    assert second.release();assert SharedReadRecovery(e1,'session',owner).claim(True)==(False,None)

@pytest.mark.parametrize('mode',['expired','tampered','wrong_scope','company_resume','oversized'])
def test_shared_recovery_fails_closed(shared,mode):
    e1,e2=shared; owner=scope(); now=[1000]; clock=lambda:now[0]
    if mode=='company_resume': owner=(owner[0],uuid.uuid4(),uuid.uuid4(),True)
    first=SharedReadRecovery(e1,'session',owner,clock); assert first.claim(False)[0]
    snap=snapshot() if mode!='oversized' else (ExtractedCustomerRequirements(preferred_city='x'*17000),0,0)
    assert first.release(snap)
    if mode=='expired': now[0]+=121
    elif mode=='tampered':
        with Session(e2) as db:
            db.scalar(select(VoiceReadCheckpoint)).ciphertext='tampered';db.commit()
    elif mode=='wrong_scope': owner=(*owner[:3],False)
    assert SharedReadRecovery(e2,'session',owner,clock).claim(True)==(False,None)

@pytest.mark.parametrize('resume',[False,True])
def test_shared_concurrent_claim_two_connections(shared,resume):
    e1,e2=shared; owner=scope(); barrier=Barrier(2)
    if resume:
        first=SharedReadRecovery(e1,'session',owner); assert first.claim(False)[0] and first.release(snapshot())
    def run(engine):
        claim=SharedReadRecovery(engine,'session',owner); barrier.wait(timeout=5); return claim,claim.claim(resume)
    with ThreadPoolExecutor(max_workers=2) as pool: outcomes=list(pool.map(run,[e1,e2]))
    assert sum(1 for _,result in outcomes if result[0])==1
    for claim,result in outcomes:
        if result[0]: assert claim.release()


def test_shared_orphan_cannot_be_stolen_after_clock_advance(shared):
    e1,e2=shared; owner=scope(); first=SharedReadRecovery(e1,'session',owner,lambda:1); assert first.claim(False)[0]
    assert SharedReadRecovery(e2,'session',owner,lambda:999999).claim(False)==(False,None)
    assert SharedReadRecovery(e2,'new-session',owner).claim(False)[0]

@pytest.mark.parametrize('mode',['moved','inactive','role_changed','unverified','unlinked'])
def test_current_authenticated_voice_scope_rechecked(accounts,mode):
    db,companies,users,customers=accounts;orch=new_orch(accounts);orch._enforce_current_voice_scope=True;assert orch.current_voice_scope_valid()
    if mode=='moved':users[0].company_id=companies[1].id
    elif mode=='inactive':users[0].is_active=False
    elif mode=='role_changed':users[0].role='admin'
    elif mode=='unverified':customers[0].is_verified=False
    else:customers[0].user_id=None
    db.commit();assert not orch.current_voice_scope_valid()

@pytest.mark.parametrize('kind',['count','bytes'])
def test_company_gallery_quota(accounts,gallery,monkeypatch,kind):
    db,_,users,_=accounts; client,_=gallery; first=upload(client,users[2]);assert first.status_code==200
    if kind=='count':monkeypatch.setattr(company_gallery,'MAX_COMPANY_IMAGES',1)
    else:monkeypatch.setattr(company_gallery,'MAX_COMPANY_BYTES',1)
    assert upload(client,users[2],png(2)).status_code==409
    assert upload(client,users[2]).status_code==200  # Idempotent retry consumes no extra storage.
    assert db.scalar(select(func.count(CompanyGalleryImage.id)))==1


def test_combined_migration_chain_from_pre_company_schema(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path / "migration.sqlite3"}')
    new_tables={'company_visit_requests','company_visit_reservations','company_visit_crm','company_gallery_images','voice_read_checkpoints'}
    Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name not in new_tables])
    with engine.begin() as con:
        con.execute(text('DROP INDEX ix_dynamic_records_dataset_identifier'))
    path=Path(__file__).resolve().parents[1]/'alembic'/'versions'
    with Session(engine) as db:
        company=Company(name='Existing synthetic company');db.add(company);db.commit();original=company.id
    with engine.begin() as con:
        with Operations.context(MigrationContext.configure(con)):
            for revision in range(8,14):
                file=next(path.glob(f'{revision:04d}_*.py'));spec=importlib.util.spec_from_file_location('combined_'+str(revision),file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.upgrade()
        assert new_tables <= set(inspect(con).get_table_names())
        assert 'ix_dynamic_records_dataset_identifier' in {x['name'] for x in inspect(con).get_indexes('dynamic_dataset_records')}
    with Session(engine) as db:assert db.get(Company,original).name=='Existing synthetic company'
    engine.dispose()


def test_actual_shared_websocket_disconnect_worker_switch(tmp_path,monkeypatch):
    from app.api.v1 import voice_ws
    from app.core.security import create_access_token
    from app.services.voice.mock_driver import MockVoiceDriver
    from app.services.voice.recovery import ReadRecoveryStore
    from test_voice_websocket import _receive_with_timeout
    from app.models import Conversation
    monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',False)
    monkeypatch.setattr(settings,'VOICE_SHARED_READ_RECOVERY',True)
    path=tmp_path/'ws-shared.sqlite3'; a=create_engine(f'sqlite:///{path}');b=create_engine(f'sqlite:///{path}');Base.metadata.create_all(a)
    with Session(a) as db:
        cust=Customer(full_name='Synthetic recovery user',phone='5550001234',is_verified=True);db.add(cust);db.commit();cid=cust.id
    auth={'type':'auth','token':create_access_token({'sub':str(cid),'customer_id':str(cid),'role':'customer','is_verified':True})}
    app=FastAPI();app.include_router(voice_ws.router);monkeypatch.setattr(voice_ws,'get_voice_driver',lambda:MockVoiceDriver(enable_synthetic_tones=False));monkeypatch.setattr(voice_ws,'get_db_session',lambda:Session(a))
    monkeypatch.setattr(voice_ws,'read_recovery',ReadRecoveryStore())
    sid='shared-'+uuid.uuid4().hex
    with TestClient(app) as client:
        with client.websocket_connect('/ws/voice/'+sid) as ws:
            ws.receive=_receive_with_timeout.__get__(ws,type(ws));ws.send_json(auth);assert ws.receive_json()['read_recovery_supported']
            ws.send_json({'type':'text','content':'Show two BHK apartments in Bangalore within one crore.'})
            for _ in range(40):
                frame=ws.receive()
                if 'text' in frame and json.loads(frame['text']).get('type')=='tool_call_complete':break
            else:pytest.fail('Property query did not finish.')
            ws.close(code=1006)
        with Session(b) as db:assert db.scalar(select(VoiceReadCheckpoint)).state=='ready'
        # Different independent engine and empty process-local recovery cache.
        monkeypatch.setattr(voice_ws,'get_db_session',lambda:Session(b));monkeypatch.setattr(voice_ws,'read_recovery',ReadRecoveryStore())
        with client.websocket_connect('/ws/voice/'+sid) as ws:
            ws.receive=_receive_with_timeout.__get__(ws,type(ws));ws.send_json(auth|{'resume_read_context':True});assert ws.receive_json()['read_context_restored'] is True
            ws.send_json({'type':'stop'})
        with client.websocket_connect('/ws/voice/'+sid) as ws:
            ws.receive=_receive_with_timeout.__get__(ws,type(ws));ws.send_json(auth|{'resume_read_context':True});assert ws.receive()['code']==1008
    with Session(b) as db:assert db.scalar(select(func.count(VoiceReadCheckpoint.session_key)))==0
    a.dispose();b.dispose()


@pytest.fixture
def independent_company_portal(tmp_path,monkeypatch):
    from app.core.security import create_access_token
    from app.services.company_advisor import record_request,acknowledge_request
    monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',False)
    engine=create_engine(f'sqlite:///{tmp_path / "parallel.sqlite3"}',connect_args={'timeout':5});Base.metadata.create_all(engine)
    with Session(engine) as db:
        companies=[Company(name='Parallel A'),Company(name='Parallel B')];db.add_all(companies);db.flush()
        staff=[User(email=f'parallel-staff{i}@example.invalid',hashed_password='unused',role='admin',is_active=True,company_id=companies[i//2].id) for i in range(4)]
        people=[User(email=f'parallel-customer{i}@example.invalid',hashed_password='unused',role='customer',is_active=True,company_id=c.id) for i,c in enumerate(companies)]
        db.add_all(staff+people);db.flush();customers=[Customer(user_id=u.id,full_name='Synthetic customer',phone='55500100'+str(i),is_verified=True) for i,u in enumerate(people)];db.add_all(customers);db.flush()
        for i,c in enumerate(companies):
            ds=DynamicDataset(company_id=c.id,name='Catalogue',filename='synthetic.csv',file_hash='0'*64,is_active=True,status='active',approved_fields=['Name'],display_identifier='Name',domain_name='Real Estate',metadata_registry={});db.add(ds);db.flush()
            prop=['Alpha-101','Beta-101'][i];db.add(DynamicDatasetRecord(dataset_id=ds.id,sheet_name='Primary_Dataset',row_index=1,record_identifier=prop,raw_data={'Name':prop,'Record_Type':'actual_project','Verification_Status':'verified','Publish_To_AI':True},normalized_search={},voice_summary='synthetic'))
        db.commit();r=record_request(db,user_id=people[0].id,customer_id=customers[0].id,company_id=companies[0].id,event_id=uuid.uuid4(),session_verified=True);ticket=r.data['handoff_ticket_id'];acknowledge_request(db,staff_id=staff[0].id,company_id=companies[0].id,ticket_id=ticket)
        staff_h=[staff_headers(u) for u in staff];cust_h=[customer_headers(c) for c in customers]
    app=FastAPI();app.include_router(admin.router,prefix='/api/v1');app.include_router(company_gallery.router,prefix='/api/v1')
    def dependency():
        with Session(engine) as db:yield db
    app.dependency_overrides[get_db]=dependency
    yield engine,app,staff_h,cust_h,ticket
    engine.dispose()


def test_parallel_advisor_assignment_one_winner(independent_company_portal):
    engine,app,headers,_,ticket=independent_company_portal;barrier=Barrier(2)
    def run(h):
        with TestClient(app) as client:
            barrier.wait(timeout=5);return client.post(f'{AR}/{ticket}/assign-to-me',params={'confirmed':'true'},headers=h).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,headers[:2]))
    assert sorted(results)==[200,409]
    with Session(engine) as db:assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action==assign.ASSIGN))==1


def test_parallel_company_gallery_quota_one_winner(independent_company_portal,monkeypatch):
    engine,app,headers,_,_=independent_company_portal;barrier=Barrier(2);monkeypatch.setattr(company_gallery,'MAX_COMPANY_IMAGES',1)
    def run(i):
        with TestClient(app) as client:
            barrier.wait(timeout=5);return client.post('/api/v1/company-gallery/staff',params={'property_identifier':'Alpha-101','category':'exterior','confirmed_publication':'true'},headers=headers[i]|{'Content-Type':'image/png'},content=png(i+1)).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[0,1]))
    assert sorted(results)==[200,409]
    with Session(engine) as db:assert db.scalar(select(func.count(CompanyGalleryImage.id)))==1


def test_parallel_customer_gallery_reads_two_tenants(independent_company_portal):
    engine,app,staff,cust,_=independent_company_portal
    import time
    root='/api/v1/company-gallery';ids=[]
    with TestClient(app) as client:
        for i,prop in enumerate(['Alpha-101','Beta-101']):
            r=client.post(root+'/staff',params={'property_identifier':prop,'category':'exterior','confirmed_publication':'true'},headers=staff[i*2]|{'Content-Type':'image/png'},content=png(i+1));assert r.status_code==200,r.text;ids.append(r.json()['id'])
    def read(i):
        scope=i%2;other=1-scope
        with TestClient(app) as client:
            start=time.perf_counter();ok=client.get(f'{root}/{ids[scope]}/image',headers=cust[scope]);denied=client.get(f'{root}/{ids[other]}/image',headers=cust[scope]);ms=(time.perf_counter()-start)*1000
            assert ok.status_code==200 and denied.status_code==404
            return ms
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:times=list(pool.map(read,range(16)))
    print(f'Synthetic gallery: 32 HTTP requests, 4 workers, elapsed {(time.perf_counter()-start)*1000:.1f}ms, max paired latency {max(times):.1f}ms')
    assert len(times)==16
