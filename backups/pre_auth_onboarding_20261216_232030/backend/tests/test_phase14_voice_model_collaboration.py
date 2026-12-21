"""Opt-in Amazon model voice path with synthetic providers; no real model requests."""
import asyncio
import json
from threading import Event
from unittest.mock import AsyncMock
import pytest
from app.core.config import settings
from app.services import company_model_voice as svc
from app.services.agent import model_review
from app.services.voice.base import ToolUseRequestPayload
from test_phase14_company_advisor import accounts,new_orch
from test_phase14_company_visits import visit_portal
from test_phase14_core_collaboration import portal

PHRASE=svc.PREFIX+'flat Bangalore'

@pytest.fixture
def prepared(portal,accounts,monkeypatch):
    monkeypatch.setattr(settings,'COMPANY_AWS_VOICE_AGENTS_ENABLED',True)
    orch=new_orch(accounts);orch._company_model_voice_loopback=True
    orch._company_model_tool_advertised=True;orch.is_active=True
    orch._active_turn_id='current';orch._turn_epoch=1;orch._company_finalized_utterance=PHRASE
    return orch

@pytest.mark.parametrize('text',['Do not '+PHRASE,'Yes',PHRASE+' under 50 lakh',svc.PREFIX+'flat without school',svc.PREFIX+'villa or flat',svc.PREFIX+'2 BHK',svc.PREFIX+'x'*161,'"'+PHRASE+'"',svc.PREFIX+'please show me'])
def test_consent_rejects_invalid_descriptive_text(text):
    assert svc.explicit_query(text) is None

@pytest.mark.parametrize('text',[PHRASE,PHRASE+'.','Please '+PHRASE])
def test_explicit_new_search(text):
    assert svc.explicit_query(text)=='flat Bangalore'

@pytest.mark.parametrize('case',['disabled','nonloopback','production','dry_run','unverified','unadvertised','stale','cancelled','pending','new_input','model_args','same_models'])
@pytest.mark.asyncio
async def test_voice_preconditions(prepared,monkeypatch,case):
    o=prepared;args={};epoch=1
    if case=='disabled':monkeypatch.setattr(settings,'COMPANY_AWS_VOICE_AGENTS_ENABLED',False)
    elif case=='nonloopback':o._company_model_voice_loopback=False
    elif case=='production':monkeypatch.setattr(settings,'ENVIRONMENT','production')
    elif case=='dry_run':monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    elif case=='unverified':o.is_verified=False
    elif case=='unadvertised':o._company_model_tool_advertised=False
    elif case=='stale':epoch=0
    elif case=='cancelled':o._cancelled_turn_ids.add('current')
    elif case=='pending':o._pending_user_turn_id='partial'
    elif case=='new_input':o._company_model_input_generation+=1
    elif case=='model_args':args={'query':'villa'}
    elif case=='same_models':monkeypatch.setattr(settings,'COMPANY_AWS_REVIEWER_MODEL','unapproved:model')
    blocked=AsyncMock(side_effect=AssertionError('Unexpected worker'))
    monkeypatch.setattr(svc,'search',blocked)
    result=await o._lookup_company_models(ToolUseRequestPayload(svc.TOOL_NAME,'id',args),'current',epoch)
    assert not result.success and blocked.await_count==0

@pytest.mark.asyncio
async def test_real_mock_voice_tool_pipeline(portal,accounts,monkeypatch):
    monkeypatch.setattr(settings,'COMPANY_AWS_VOICE_AGENTS_ENABLED',True)
    o=new_orch(accounts);o._company_model_voice_loopback=True
    done=asyncio.Event();events=[]
    async def send(text):
        e=json.loads(text);events.append(e)
        if e.get('type')=='tool_call_complete' and e.get('tool_name')==svc.TOOL_NAME:done.set()
    await o.start();task=asyncio.create_task(o.run_pipeline(send,AsyncMock()))
    try:
        assert svc.TOOL_NAME in {x['toolSpec']['name'] for x in o.driver._session_tools[o.session_id]}
        await o.handle_incoming_text(PHRASE)
        await asyncio.wait_for(done.wait(),5)
        e=next(x for x in events if x.get('type')=='tool_call_complete' and x.get('tool_name')==svc.TOOL_NAME)
        assert e['success'] and e['data'] is None
        result=await o._lookup_company_models(ToolUseRequestPayload(svc.TOOL_NAME,'repeat',{}),o._active_turn_id,o._turn_epoch)
        assert not result.success
    finally:
        task.cancel();await asyncio.gather(task,return_exceptions=True);await o.close()

@pytest.mark.asyncio
async def test_scope_revoked_before_model(prepared,portal,monkeypatch):
    db,co,users,c,*_=portal;users[0].is_active=False;db.commit()
    provider=AsyncMock(side_effect=AssertionError('Unexpected model'))
    monkeypatch.setattr(model_review,'amazon_model',provider)
    result=await prepared._lookup_company_models(ToolUseRequestPayload(svc.TOOL_NAME,'id',{}),'current',1)
    assert not result.success and not provider.called

@pytest.mark.asyncio
async def test_timeout_keeps_capacity_until_worker_exit(prepared,monkeypatch):
    entered=Event();release=Event();finished=Event()
    def slow(*args):
        entered.set();release.wait(3);finished.set();return svc.rejected()
    monkeypatch.setattr(svc,'_read',slow)
    from threading import BoundedSemaphore
    capacity=BoundedSemaphore(1);monkeypatch.setattr(svc,'_CAPACITY',capacity)
    o=prepared
    try:
        result=await svc.search(o.db.get_bind(),(o.user_id,o.company_id,o.customer_id),'flat Bangalore',loopback=True,current=lambda:True,timeout=.15)
        assert entered.is_set() and not result.success and not capacity.acquire(blocking=False)
        again=await svc.search(o.db.get_bind(),(o.user_id,o.company_id,o.customer_id),'flat Bangalore',loopback=True,current=lambda:True)
        assert not again.success
    finally:
        release.set()
        for _ in range(50):
            if finished.is_set() and capacity.acquire(blocking=False):capacity.release();break
            await asyncio.sleep(.02)
        else:pytest.fail('worker did not release capacity')

@pytest.mark.asyncio
async def test_cancelled_turn_drops_late_result(prepared,monkeypatch):
    o=prepared
    async def late(*args,**kw):
        o._company_model_input_generation+=1
        return svc.rejected()
    monkeypatch.setattr(svc,'search',late)
    deliver=AsyncMock();send=AsyncMock();monkeypatch.setattr(o.driver,'send_tool_result',deliver)
    await o._handle_tenant_tool(ToolUseRequestPayload(svc.TOOL_NAME,'id',{}),'current',1,send)
    assert not deliver.called and send.await_count==1

from app.services.agent import model_runtime as runtime
from test_phase14_legacy_rest_boundary import staff_headers,customer_headers
from test_phase14_core_collaboration import URL,BODY
from fastapi.testclient import TestClient
from time import monotonic

@pytest.fixture
def metrics(portal,monkeypatch):
    from collections import OrderedDict
    monkeypatch.setattr(runtime,'_STATS',OrderedDict())
    return portal

@pytest.mark.parametrize('actor,expected',[('own',200),('other',200),('platform',403),('customer',403),('anonymous',401),('remote',404),('disabled',404)])
def test_metrics_company_authorization(metrics,monkeypatch,actor,expected):
    db,co,users,c,ds,row,client=metrics
    runtime.record(co[0].id,'voice','succeeded',monotonic())
    headers=staff_headers(users[2])
    if actor=='other':headers=staff_headers(users[3])
    elif actor=='platform':headers=staff_headers(users[4])
    elif actor=='customer':headers=customer_headers(c[0])
    elif actor=='anonymous':headers={}
    elif actor=='disabled':monkeypatch.setattr(settings,'COMPANY_AWS_MODEL_AGENTS_ENABLED',False)
    with TestClient(client.app,client=('192.0.2.1' if actor=='remote' else '127.0.0.1',12345)) as t:
        response=t.get('/api/v1/company-ai/model-metrics',headers=headers)
    assert response.status_code==expected,response.text
    if expected==200:
        body=response.json();assert body['scope']=='current_company_current_worker' and not body['persistent']
        assert body['channels']['voice']['counts']['succeeded']==int(actor=='own')
        assert str(co[0].id) not in response.text and 'query' not in response.text

def test_rest_metrics_and_capacity(metrics):
    db,co,users,c,ds,row,client=metrics
    headers=customer_headers(c[0])
    with TestClient(client.app,client=('127.0.0.1',12345)) as t:
        assert t.post(URL,json=BODY,headers=headers).status_code==200
        assert runtime.CAPACITY.acquire(False) and runtime.CAPACITY.acquire(False)
        try: assert t.post(URL,json=BODY,headers=headers).status_code==503
        finally:runtime.CAPACITY.release();runtime.CAPACITY.release()
        body=t.get('/api/v1/company-ai/model-metrics',headers=staff_headers(users[2])).json()
    assert body['channels']['rest']['counts']=={'succeeded':1,'rejected':0,'busy':1,'timeout':0,'cancelled':0}

def test_metrics_bounded_eviction(monkeypatch):
    from collections import OrderedDict
    monkeypatch.setattr(runtime,'_STATS',OrderedDict());monkeypatch.setattr(runtime,'MAX_COMPANIES',2)
    for k in range(3):runtime.record(k,'rest','busy',monotonic())
    assert len(runtime._STATS)==2 and runtime.snapshot(0)['channels']['rest']['counts']['busy']==0
    assert runtime.snapshot(2)['channels']['rest']['counts']['busy']==1
