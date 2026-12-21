"""Synthetic Amazon-model collaboration, preference management and labelled evaluation."""
import json
import time
import httpx
import pytest
from sqlalchemy import select
from fastapi.testclient import TestClient
from app.services.agent import model_review as model
from app.services.agent.retrieval_evaluation import RetrievalCase,evaluate
from app.api.v1 import company_ai_read
from app.models import CompanySearchMemory
from app.core.config import settings
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal
from test_phase14_core_ai_extension import setup_catalogue
from test_phase14_core_memory_planning import memory_portal,PATH,PAYLOAD
from test_phase14_legacy_rest_boundary import customer_headers


def provider(model_id,instruction,data):
    assert 'Secret' not in str(data) and 'Price' not in str(data)
    return {'query':'Bengaluru apartment'} if model_id=='us.amazon.nova-2-lite-v1:0' else {'approved':True}

@pytest.fixture
def portal(accounts,visit_portal,monkeypatch):
    db,co,users,c,ds,row=setup_catalogue(accounts,visit_portal)
    client,_=visit_portal;client.app.include_router(company_ai_read.router,prefix='/api/v1')
    monkeypatch.setattr(settings,'COMPANY_AWS_MODEL_AGENTS_ENABLED',True)
    monkeypatch.setattr(settings,'COMPANY_AWS_PLANNER_MODEL','us.amazon.nova-2-lite-v1:0')
    monkeypatch.setattr(settings,'COMPANY_AWS_REVIEWER_MODEL','amazon.nova-lite-v1:0')
    monkeypatch.setattr(model,'amazon_model',provider)
    return db,co,users,c,ds,row,client

URL='/api/v1/company-ai/collaborate'
BODY={'query':'flat Bangalore','filters':{'Price':{'<=':5000000}},'confirmed_aws_model':True}

@pytest.mark.parametrize('case,code',[('valid',200),('disabled',404),('unverified',403),('no_token',401),('no_consent',422),('spoof',422),('nonloopback',404),('wrong_filter',409),('numeric_query',409),('wrong_mode',409),('same_model',409),('other_company',409),('strict_bool',422)])
def test_collaboration_endpoint(portal,monkeypatch,case,code):
    db,co,users,c,ds,row,client=portal
    payload=json.loads(json.dumps(BODY));h=customer_headers(c[0],verified=case!='unverified')
    if case=='disabled':monkeypatch.setattr(settings,'COMPANY_AWS_MODEL_AGENTS_ENABLED',False)
    if case=='no_token':h={}
    if case=='no_consent':payload['confirmed_aws_model']=False
    if case=='spoof':payload['company_id']=str(co[1].id)
    if case=='wrong_filter':payload['filters']={'Secret':{'==':'private fixture'}}
    if case=='numeric_query':payload['query']='flat under 50 lakh'
    if case=='wrong_mode':payload['retrieval_mode']='book_site_visit'
    if case=='same_model':monkeypatch.setattr(settings,'COMPANY_AWS_REVIEWER_MODEL','unapproved:model')
    if case=='other_company':h=customer_headers(c[1])
    if case=='strict_bool':payload['confirmed_aws_model']='true'
    with TestClient(client.app,client=('192.0.2.1' if case=='nonloopback' else '127.0.0.1',12345)) as t:
        r=t.post(URL,json=payload,headers=h)
    assert r.status_code==code,r.text
    if case=='valid':
        data=r.json(); assert data['records'][0]['record_id']=='Alpha-101' and data['branch_count']==2 and data['model_reviewed'] and not data['booking_confirmed']
        assert 'Secret' not in r.text and 'dataset_id' not in r.text

@pytest.mark.parametrize('bad',[{'query':'villa Bangalore'},{'query':'Bengaluru apartment','filters':{}},{'query':'flat under 50 lakh'}, {'query':1}, {'action':'book'}])
def test_invalid_planner_never_calls_reviewer(portal,bad):
    db,co,*_=portal;calls=[]
    def fake(*args):calls.append(args);return bad
    with pytest.raises(ValueError): model.collaborate(db,co[0].id,'flat Bangalore',BODY['filters'],planner='us.amazon.nova-2-lite-v1:0',reviewer='amazon.nova-lite-v1:0',provider=fake)
    assert len(calls)==1

@pytest.mark.parametrize('verdict',[{'approved':False},{'approved':'true'},{'approved':True,'action':'book'}])
def test_reviewer_veto(portal,verdict):
    db,co,*_=portal
    def fake(m,*args):return provider(m,*args) if m=='us.amazon.nova-2-lite-v1:0' else verdict
    with pytest.raises(ValueError):model.collaborate(db,co[0].id,'flat Bangalore',BODY['filters'],planner='us.amazon.nova-2-lite-v1:0',reviewer='amazon.nova-lite-v1:0',provider=fake)


def test_hard_filter_preserved(portal):
    db,co,*_=portal
    r=model.collaborate(db,co[0].id,'flat Bangalore',{'Price':{'<=':4000000}},planner='us.amazon.nova-2-lite-v1:0',reviewer='amazon.nova-lite-v1:0',provider=provider)
    assert not r['found'] and r['records']==[] and r['total_matches']==0


def test_scope_checked_before_second_model(portal):
    db,co,*_=portal; calls=[]
    def authorize():
        if calls:raise ValueError('scope changed')
    def fake(*args):calls.append(args);return provider(*args)
    with pytest.raises(ValueError):model.collaborate(db,co[0].id,'flat Bangalore',BODY['filters'],planner='us.amazon.nova-2-lite-v1:0',reviewer='amazon.nova-lite-v1:0',provider=fake,authorize=authorize)
    assert len(calls)==1

@pytest.mark.parametrize('response',[None,{'output':{'message':{'content':[{'text':'x'*33000}]}},'stopReason':'end_turn'},{'output':{'message':{'content':[{'text':'not json'}]}},'stopReason':'end_turn'}],ids=['response0','response1','response2'])
def test_provider_rejects_invalid_response(response,monkeypatch):
    from app.services.agent import amazon_inference as ai
    monkeypatch.setattr(settings,'COMPANY_AWS_MODEL_AGENTS_ENABLED',True)
    monkeypatch.setattr(ai,'check_live',lambda:None)
    seen=[]
    class Fake:
        def converse(self,**kw):seen.append(kw);return response
    monkeypatch.setattr(ai,'bedrock_client',lambda region:Fake())
    with pytest.raises(ValueError):ai.amazon_model('us.amazon.nova-2-lite-v1:0','rewrite',{'query':'flat'})
    assert len(seen)==1


def test_provider_valid_response(monkeypatch):
    from app.services.agent import amazon_inference as ai
    monkeypatch.setattr(settings,'COMPANY_AWS_MODEL_AGENTS_ENABLED',True)
    monkeypatch.setattr(ai,'check_live',lambda:None)
    class Fake:
        def converse(self,**kw):
            assert kw['modelId']=='us.amazon.nova-2-lite-v1:0' and kw['inferenceConfig']['maxTokens']==160
            return {'output':{'message':{'content':[{'text':'{"query":"flat"}'}]}},'stopReason':'end_turn'}
    monkeypatch.setattr(ai,'bedrock_client',lambda region:Fake())
    assert ai.amazon_model('us.amazon.nova-2-lite-v1:0','rewrite',{'query':'flat'})=={'query':'flat'}


def test_memory_field_allowlist(memory_portal):
    db,co,u,c,ds,row,client=memory_portal
    assert client.get(PATH+'/fields',headers=customer_headers(c[0])).json()=={'fields':['Price']}
    assert client.get(PATH+'/fields').status_code==401


def test_expired_purge_is_scoped_and_explicit(memory_portal):
    db,co,u,c,ds,row,client=memory_portal;h=customer_headers(c[0]);other=customer_headers(c[1])
    assert client.post(PATH,json=PAYLOAD,headers=h).status_code==201
    assert client.post(PATH+'/purge-expired',json={'confirmed_delete':True},headers=h).json()=={'purged':False}
    stored=db.scalar(select(CompanySearchMemory));stored.expires_at=0;db.commit()
    assert client.post(PATH+'/purge-expired',json={'confirmed_delete':True},headers=other).json()=={'purged':False}
    assert client.post(PATH+'/purge-expired',json={'confirmed_delete':False},headers=h).status_code==422
    assert client.post(PATH+'/purge-expired',json={'confirmed_delete':True},headers=h).json()=={'purged':True}
    assert db.scalar(select(CompanySearchMemory)) is None
    assert client.post(PATH,json=PAYLOAD,headers=h).status_code==201


def test_expiry_purge_dry_run(memory_portal,monkeypatch):
    db,co,u,c,ds,row,client=memory_portal;h=customer_headers(c[0]);assert client.post(PATH,json=PAYLOAD,headers=h).status_code==201
    monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    assert client.post(PATH+'/purge-expired',json={'confirmed_delete':True},headers=h).status_code==409
    assert db.scalar(select(CompanySearchMemory)) is not None


def test_labelled_retrieval_evaluation(portal):
    db,co,*_=portal;cases=[]
    for budget,expected in [(5000000,('Alpha-101',)),(4000000,())]:
        t=time.monotonic();r=model.collaborate(db,co[0].id,'flat Bangalore',{'Price':{'<=':budget}},planner='us.amazon.nova-2-lite-v1:0',reviewer='amazon.nova-lite-v1:0',provider=provider)
        cases.append(RetrievalCase(expected,tuple(x['record_id'] for x in r['records']),(time.monotonic()-t)*1000))
    scores=evaluate(cases);assert scores['macro_precision']==scores['macro_recall']==scores['exact_set_accuracy']==1 and scores['unexpected_records']==0


def test_evaluation_reports_misses_and_unexpected():
    scores=evaluate([RetrievalCase(('A','B'),('A','X'),10),RetrievalCase((),(),20)])
    assert scores['macro_precision']==scores['macro_recall']==.75 and scores['exact_set_accuracy']==.5 and scores['unexpected_records']==1 and scores['p95_ms']==20

@pytest.mark.parametrize('cases',[[],[RetrievalCase(('A','A'),('A',),1)],[RetrievalCase((),(),-1)],[RetrievalCase((),('A','A'),0)]])
def test_invalid_eval(cases):
    with pytest.raises(ValueError):evaluate(cases)

from test_phase14_consolidated_completion import shared,scope,snapshot
from app.services.voice.shared_recovery import SharedReadRecovery
from app.models import VoiceReadCheckpoint
from sqlalchemy.orm import Session


def test_crash_snapshot_consumed_into_fresh_session_only(shared):
    a,b=shared;identity=scope();old=SharedReadRecovery(a,'old-session',identity);assert old.claim(False)[0]
    assert old.store_active(snapshot())
    with Session(b) as db:
        row=db.get(VoiceReadCheckpoint,old.session_key);assert row.state=='active' and 'Synthetic City' not in row.ciphertext
    fresh=SharedReadRecovery(b,'new-session',identity);ok,data=fresh.claim_from_active('old-session')
    assert ok and data['requirements']['preferred_city']=='Synthetic City' and 'clarification_prompt' not in data['requirements']
    with Session(a) as db:
        row=db.get(VoiceReadCheckpoint,old.session_key);assert row.state=='active' and row.owner==old.owner and not row.ciphertext
    assert SharedReadRecovery(b,'another-session',identity).claim_from_active('old-session')==(False,None)
    assert SharedReadRecovery(b,'old-session',identity).claim(True)==(False,None)
    assert fresh.release() and old.release()

@pytest.mark.parametrize('mode',['expired','wrong_scope','tampered','same_id','unverified','company','existing_target'])
def test_active_snapshot_recovery_rejected(shared,mode):
    a,b=shared;identity=scope();clock=[1000];now=lambda:clock[0]
    old=SharedReadRecovery(a,'old',identity,now);assert old.claim(False)[0] and old.store_active(snapshot())
    target='fresh';other=identity
    if mode=='expired':clock[0]+=121
    if mode=='wrong_scope':other=scope()
    if mode=='unverified':other=(*identity[:3],False)
    if mode=='company':other=(*identity[:2],identity[0],True)
    if mode=='same_id':target='old'
    if mode=='existing_target':assert SharedReadRecovery(b,'fresh',identity,now).claim(False)[0]
    if mode=='tampered':
        with Session(b) as db:db.get(VoiceReadCheckpoint,old.session_key).ciphertext='bad';db.commit()
    assert SharedReadRecovery(b,target,other,now).claim_from_active('old')==(False,None)
    with Session(b) as db:assert db.get(VoiceReadCheckpoint,old.session_key).owner==old.owner


def test_two_connections_one_active_snapshot_consumer(shared):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    a,b=shared;identity=scope();old=SharedReadRecovery(a,'old',identity);assert old.claim(False)[0] and old.store_active(snapshot());barrier=Barrier(2)
    def consume(pair):
        i,engine=pair;fresh=SharedReadRecovery(engine,'fresh-'+str(i),identity);barrier.wait(5);return fresh.claim_from_active('old')[0]
    with ThreadPoolExecutor(max_workers=2) as pool:assert sum(pool.map(consume,enumerate((a,b))))==1


def test_actual_fresh_session_recovery_from_orphan(tmp_path,monkeypatch):
    from sqlalchemy import create_engine
    from app.models import Base,Customer
    from app.api.v1 import voice_ws
    from app.core.security import create_access_token
    from app.services.voice.mock_driver import MockVoiceDriver
    from fastapi import FastAPI
    from test_voice_websocket import _receive_with_timeout
    import uuid
    monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',False);monkeypatch.setattr(settings,'VOICE_SHARED_READ_RECOVERY',True);monkeypatch.setattr(settings,'VOICE_ACTIVE_READ_SNAPSHOTS',True)
    path=tmp_path/'orphan.sqlite3';a=create_engine(f'sqlite:///{path}');b=create_engine(f'sqlite:///{path}');Base.metadata.create_all(a)
    with Session(a) as db:
        c=Customer(full_name='Synthetic platform customer',phone='5550004321',is_verified=True);db.add(c);db.commit();cid=c.id
    identity=(cid,None,None,True);sid='orphan-'+uuid.uuid4().hex;old=SharedReadRecovery(a,sid,identity);assert old.claim(False)[0] and old.store_active(snapshot())
    app=FastAPI();app.include_router(voice_ws.router);monkeypatch.setattr(voice_ws,'get_voice_driver',lambda:MockVoiceDriver(enable_synthetic_tones=False));monkeypatch.setattr(voice_ws,'get_db_session',lambda:Session(b))
    auth={'type':'auth','token':create_access_token({'sub':str(cid),'customer_id':str(cid),'role':'customer','is_verified':True}),'recover_preferences_from_session':sid}
    with TestClient(app) as client:
        with client.websocket_connect('/ws/voice/fresh-'+uuid.uuid4().hex) as ws:
            ws.receive=_receive_with_timeout.__get__(ws,type(ws));ws.send_json(auth);assert ws.receive_json()['read_context_restored'] is True
            ws.send_json({'type':'stop'})
        with client.websocket_connect('/ws/voice/fresh-'+uuid.uuid4().hex) as ws:
            ws.receive=_receive_with_timeout.__get__(ws,type(ws));ws.send_json(auth);assert ws.receive()['code']==1008
    with Session(a) as db:assert db.get(VoiceReadCheckpoint,old.session_key).owner==old.owner
    a.dispose();b.dispose()


def test_actual_active_read_checkpoint_written_after_current_tool(tmp_path,monkeypatch):
    from sqlalchemy import create_engine
    from app.models import Base,Customer
    from app.api.v1 import voice_ws
    from app.core.security import create_access_token
    from app.services.voice.mock_driver import MockVoiceDriver
    from fastapi import FastAPI
    from test_voice_websocket import _receive_with_timeout
    import uuid
    monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',False);monkeypatch.setattr(settings,'VOICE_SHARED_READ_RECOVERY',True);monkeypatch.setattr(settings,'VOICE_ACTIVE_READ_SNAPSHOTS',True)
    path=tmp_path/'active.sqlite3';a=create_engine(f'sqlite:///{path}');b=create_engine(f'sqlite:///{path}');Base.metadata.create_all(a)
    with Session(a) as db:
        c=Customer(full_name='Synthetic platform customer',phone='5550004322',is_verified=True);db.add(c);db.commit();cid=c.id
    identity=(cid,None,None,True);sid='active-'+uuid.uuid4().hex;key=SharedReadRecovery(a,sid,identity).session_key
    app=FastAPI();app.include_router(voice_ws.router);monkeypatch.setattr(voice_ws,'get_voice_driver',lambda:MockVoiceDriver(enable_synthetic_tones=False));monkeypatch.setattr(voice_ws,'get_db_session',lambda:Session(a))
    auth={'type':'auth','token':create_access_token({'sub':str(cid),'customer_id':str(cid),'role':'customer','is_verified':True})}
    with TestClient(app) as client:
        with client.websocket_connect('/ws/voice/'+sid) as ws:
            ws.receive=_receive_with_timeout.__get__(ws,type(ws));ws.send_json(auth);assert ws.receive_json()['read_recovery_supported']
            ws.send_json({'type':'text','content':'Show two BHK apartments in Bangalore within one crore.'})
            for _ in range(40):
                frame=ws.receive()
                if 'text' in frame:
                    event=json.loads(frame['text'])
                    if event.get('type')=='tool_call_complete' and event.get('success') is True and event.get('tool_name') in ('search_properties','query_active_dataset','query_business_dataset','get_property_details','compare_properties'):break
            else:pytest.fail('Successful read tool did not finish.')
            with Session(b) as db:
                row=db.get(VoiceReadCheckpoint,key);assert row.state=='active' and row.ciphertext and row.expires_at>int(time.time())
            ws.send_json({'type':'stop'})
    a.dispose();b.dispose()
