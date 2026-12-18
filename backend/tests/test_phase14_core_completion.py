"""R29 relationship retrieval, durable metrics, retention and reassignment."""
import time
from pathlib import Path
import importlib.util
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,func,create_engine,inspect
from sqlalchemy.orm import Session
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.core.config import settings
from app.models import Base,Company,CompanyAIMetric,CompanySearchMemory,DynamicDatasetRecord,VoiceReadCheckpoint,User,AuditLog
from app.api.v1 import company_ai_read
from app.services.agent import durable_metrics,retention
from app.services import company_advisor_assignment as assignment
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal
from test_phase14_core_ai_extension import setup_catalogue
from test_phase14_core_memory_planning import memory_portal,PATH,PAYLOAD
from test_phase14_consolidated_completion import advisor_portal,ack,act
from test_phase14_legacy_rest_boundary import customer_headers,staff_headers

GRAPH='/api/v1/company-ai/related-properties'
@pytest.fixture
def graph_portal(accounts,visit_portal):
    db,co,users,customers,ds,row=setup_catalogue(accounts,visit_portal)
    ds.approved_fields=['Name','City','Property_Type','Price'];row.raw_data=row.raw_data|{'City':'Bangalore','Property_Type':'Apartment'}
    for i,city,kind,price,publish in [(2,'Bangalore','Apartment',4000000,True),(3,'Bangalore','Villa',9000000,True),(4,'Chennai','Apartment',3000000,True),(5,'Bangalore','Apartment',2000000,False)]:
        db.add(DynamicDatasetRecord(dataset_id=ds.id,sheet_name=ds.primary_sheet,row_index=i,record_identifier=f'Alpha-{100+i}',raw_data={'Name':f'Alpha-{100+i}','City':city,'Property_Type':kind,'Price':price,'Secret':'private','Record_Type':'actual_project','Verification_Status':'verified','Publish_To_AI':publish},normalized_search={},voice_summary='synthetic'))
    db.commit();client,_=visit_portal;client.app.include_router(company_ai_read.router,prefix='/api/v1')
    return db,co,users,customers,ds,row,client

@pytest.mark.parametrize('case,code',[('valid',200),('filter',200),('limit',200),('unknown_seed',409),('wrong_case',409),('private_field',409),('duplicate_fields',409),('private_filter',409),('other_company',409),('unverified',403),('spoof',422),('no_token',401),('unpublished_seed',409),('ambiguous',409),('missing_id',409),('wrong_domain',409)])
def test_relationship_graph(graph_portal,case,code):
    db,co,users,customers,ds,row,client=graph_portal
    p={'seed':'Alpha-101','fields':['City','Property_Type']};h=customer_headers(customers[0],verified=case!='unverified')
    if case=='filter':p['filters']={'Price':{'<=':4000000}}
    if case=='limit':p['limit']=1
    if case=='unknown_seed':p['seed']='missing'
    if case=='wrong_case':p['seed']='alpha-101'
    if case=='private_field':p['fields']=['Secret']
    if case=='duplicate_fields':p['fields']=['City','City']
    if case=='private_filter':p['filters']={'Secret':{'==':'private'}}
    if case=='other_company':h=customer_headers(customers[1])
    if case=='spoof':p['company_id']=str(co[1].id)
    if case=='no_token':h={}
    if case=='unpublished_seed':row.raw_data=row.raw_data|{'Publish_To_AI':False}
    if case=='ambiguous':db.add(DynamicDatasetRecord(dataset_id=ds.id,sheet_name=ds.primary_sheet,row_index=6,record_identifier='alpha-102',raw_data=row.raw_data|{'Name':'duplicate'},normalized_search={},voice_summary='synthetic'))
    if case=='missing_id':db.add(DynamicDatasetRecord(dataset_id=ds.id,sheet_name=ds.primary_sheet,row_index=7,record_identifier=None,raw_data=row.raw_data,normalized_search={},voice_summary='synthetic'))
    if case=='wrong_domain':ds.domain_name='Automotive'
    db.commit();r=client.post(GRAPH,json=p,headers=h);assert r.status_code==code,r.text
    if code==200:
        data=r.json(); expected=['Alpha-102','Alpha-103','Alpha-104'] if case=='valid' else ['Alpha-102','Alpha-104'] if case=='filter' else ['Alpha-102']
        assert [x['record']['record_id'] for x in data['related']]==expected
        assert data['total_matches']==(2 if case=='filter' else 3)
        assert not data['booking_confirmed'] and 'Secret' not in r.text and 'Alpha-105' not in r.text
        assert len(data['related'][0]['shared_values'])==2

@pytest.fixture
def metric_portal(graph_portal,monkeypatch):
    monkeypatch.setattr(settings,'COMPANY_DURABLE_AI_METRICS_ENABLED',True)
    return graph_portal

@pytest.mark.parametrize('case,code',[('valid',200),('other_company',200),('platform',403),('disabled',404),('remote',404),('no_token',401)])
def test_durable_metric_endpoint(metric_portal,monkeypatch,case,code):
    db,co,users,customers,ds,row,client=metric_portal;bind=db.get_bind()
    assert durable_metrics.persist(bind,co[0].id,'rest','succeeded',100)
    assert durable_metrics.persist(bind,co[0].id,'rest','succeeded',300)
    assert durable_metrics.persist(bind,co[0].id,'voice','busy',20)
    db.expire_all();h=staff_headers(users[3] if case=='other_company' else users[4] if case=='platform' else users[2])
    if case=='disabled':monkeypatch.setattr(settings,'COMPANY_DURABLE_AI_METRICS_ENABLED',False)
    if case=='no_token':h={}
    with TestClient(client.app,client=('192.0.2.1' if case=='remote' else '127.0.0.1',1234)) as t:r=t.get('/api/v1/company-ai/durable-model-metrics',headers=h)
    assert r.status_code==code,r.text
    if case=='valid':assert r.json()['channels']['rest']['counts']['succeeded']==2 and r.json()['channels']['rest']['mean_ms']==200 and r.json()['channels']['rest']['max_ms']==300
    if case=='other_company':assert r.json()['channels']['rest']['counts']['succeeded']==0


def test_durable_metrics_independent_connections(tmp_path,monkeypatch):
    monkeypatch.setattr(settings,'COMPANY_DURABLE_AI_METRICS_ENABLED',True);monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',False)
    path=tmp_path/'metrics.sqlite';a=create_engine(f'sqlite:///{path}');b=create_engine(f'sqlite:///{path}');Base.metadata.create_all(a)
    with Session(a) as db:c=Company(name='Synthetic');db.add(c);db.commit();cid=c.id
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda e:durable_metrics.persist(e,cid,'rest','succeeded',100),[a,b]))
    assert results==[True,True]
    with Session(b) as db:assert durable_metrics.snapshot(db,cid)['channels']['rest']['counts']['succeeded']==2
    a.dispose();b.dispose()

@pytest.mark.parametrize('mode',['enabled','disabled','dryrun'])
def test_retention_keeps_current_and_active(memory_portal,monkeypatch,mode):
    db,co,users,c,ds,row,client=memory_portal;now=int(time.time());h=customer_headers(c[0]);assert client.post(PATH,json=PAYLOAD,headers=h).status_code==201
    memory=db.scalar(select(CompanySearchMemory));memory.expires_at=now-1
    db.add(CompanySearchMemory(company_id=co[1].id,user_id=users[1].id,customer_id=c[1].id,dataset_id=ds.id,dataset_version=ds.version,expires_at=now+1,ciphertext='synthetic'))
    for key,state,expires in [('a','active',now-1),('b','ready',now-1),('c','ready',now+1)]:db.add(VoiceReadCheckpoint(session_key=key,scope_key='s',owner='o',state=state,expires_at=expires,ciphertext='synthetic'))
    for day in (now//86400-31,now//86400):db.add(CompanyAIMetric(company_id=co[0].id,utc_day=day,channel='rest',outcome='busy',count=1,total_ms=0,max_ms=0))
    db.commit();monkeypatch.setattr(settings,'COMPANY_AI_RETENTION_ENABLED',mode!='disabled');monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',mode=='dryrun')
    result=retention.purge(db,now=now);db.expire_all()
    if mode=='enabled':assert result=={'enabled':True,'memory':1,'metrics':1,'ready_checkpoints':1,'active_payloads_cleared':1}
    else:assert not result['enabled']
    assert db.get(VoiceReadCheckpoint,'a') is not None and db.get(VoiceReadCheckpoint,'c') is not None
    assert db.get(VoiceReadCheckpoint,'a').ciphertext==('' if mode=='enabled' else 'synthetic')
    assert db.scalar(select(func.count()).select_from(CompanySearchMemory))==(1 if mode=='enabled' else 2)

@pytest.fixture
def transfer_portal(accounts,advisor_portal):
    db,co,users,c=accounts;client,ticket=advisor_portal
    supervisor=User(email='supervisor@example.invalid',hashed_password='unused',role='super_owner',company_id=co[0].id,is_active=True)
    other=User(email='advisor@example.invalid',hashed_password='unused',role='admin',company_id=co[0].id,is_active=True)
    db.add_all([supervisor,other]);db.commit();assert ack(client,ticket,users[2]).status_code==200;assert act(client,ticket,users[2],'assign-to-me').status_code==200
    return db,co,users,c,client,ticket,supervisor,other

@pytest.mark.parametrize('case,code',[('valid',200),('admin',403),('cross_company',403),('unconfirmed',422),('stale',409),('inactive',403),('same_target',409),('dryrun',409),('closed',409),('invalid_bool',422)])
def test_transfer(transfer_portal,monkeypatch,case,code):
    db,co,users,c,client,ticket,supervisor,other=transfer_portal;url='/api/v1/admin/company-advisor-transfer/'+ticket
    actor=users[2] if case=='admin' else supervisor;p={'target_staff_id':str(other.id),'expected_revision':0,'confirmed_transfer':True}
    if case=='cross_company':p['target_staff_id']=str(users[3].id)
    if case=='unconfirmed':p['confirmed_transfer']=False
    if case=='stale':p['expected_revision']=2
    if case=='inactive':other.is_active=False
    if case=='same_target':p['target_staff_id']=str(users[2].id)
    if case=='dryrun':monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    if case=='closed':assert act(client,ticket,users[2],'close').status_code==200
    if case=='invalid_bool':p['confirmed_transfer']='true'
    db.commit();r=client.post(url,json=p,headers=staff_headers(actor));assert r.status_code==code,r.text
    if case=='valid':
        assert r.json()['revision']==1 and r.json()['assignee_id']==str(other.id) and not r.json()['notification_sent']
        assert client.post(url,json=p,headers=staff_headers(actor)).json()==r.json()
        assert act(client,ticket,users[2],'close').status_code==403
        assert act(client,ticket,other,'close').status_code==200
        assert client.get(url,headers=staff_headers(actor)).json()['closed']
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action==assignment.TRANSFER))==(1 if case=='valid' else 0)


def test_metric_migration():
    engine=create_engine('sqlite:///:memory:');path=Path(__file__).resolve().parents[1]/'alembic/versions/0016_company_ai_daily_metrics.py'
    spec=importlib.util.spec_from_file_location('r29migration',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            m.upgrade();assert {x['name'] for x in inspect(conn).get_columns('company_ai_daily_metrics')}=={x.name for x in CompanyAIMetric.__table__.columns};m.downgrade();assert 'company_ai_daily_metrics' not in inspect(conn).get_table_names()
    engine.dispose()


def test_repeated_transfer_revision(transfer_portal):
    db,co,users,c,client,ticket,supervisor,other=transfer_portal;url='/api/v1/admin/company-advisor-transfer/'+ticket;h=staff_headers(supervisor)
    a={'target_staff_id':str(other.id),'expected_revision':0,'confirmed_transfer':True}
    b={'target_staff_id':str(users[2].id),'expected_revision':1,'confirmed_transfer':True}
    assert client.post(url,json=a,headers=h).status_code==200
    assert client.post(url,json=b,headers=h).json()['revision']==2
    assert client.post(url,json=a,headers=h).status_code==409
    assert act(client,ticket,other,'close').status_code==403
    assert act(client,ticket,users[2],'close').status_code==200


def test_actual_rest_metric_record(graph_portal,monkeypatch):
    from app.services.agent import model_review
    from test_phase14_core_collaboration import provider
    db,co,users,c,ds,row,client=graph_portal
    monkeypatch.setattr(settings,'COMPANY_DURABLE_AI_METRICS_ENABLED',True)
    monkeypatch.setattr(settings,'COMPANY_AWS_MODEL_AGENTS_ENABLED',True)
    monkeypatch.setattr(settings,'COMPANY_AWS_PLANNER_MODEL','us.amazon.nova-2-lite-v1:0')
    monkeypatch.setattr(settings,'COMPANY_AWS_REVIEWER_MODEL','amazon.nova-lite-v1:0')
    monkeypatch.setattr(model_review,'amazon_model',provider)
    with TestClient(client.app,client=('127.0.0.1',1234)) as t:
        r=t.post('/api/v1/company-ai/collaborate',json={'query':'flat Bangalore','confirmed_aws_model':True},headers=customer_headers(c[0]))
        assert r.status_code==200,r.text
        result=t.get('/api/v1/company-ai/durable-model-metrics',headers=staff_headers(users[2])).json()
        assert result['channels']['rest']['counts']['succeeded']==1


def test_cumulative_migrations_preserve_company():
    engine=create_engine('sqlite:///:memory:');tables={'company_search_memories','company_semantic_vectors','company_ai_daily_metrics'}
    Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name not in tables])
    with Session(engine) as db:c=Company(name='Synthetic preserved');db.add(c);db.commit();cid=c.id
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            root=Path(__file__).resolve().parents[1]/'alembic/versions'
            for i in (14,15,16):
                path=next(root.glob(f'{i:04d}_*.py'));spec=importlib.util.spec_from_file_location(f'r29migration{i}',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.upgrade()
            assert tables<=set(inspect(conn).get_table_names())
    with Session(engine) as db:assert db.get(Company,cid).name=='Synthetic preserved'
    engine.dispose()

from test_phase14_voice_model_collaboration import prepared
from test_phase14_core_collaboration import portal

@pytest.mark.asyncio
async def test_actual_voice_metric_record(prepared,portal,monkeypatch):
    from app.services.voice.base import ToolUseRequestPayload
    from app.services import company_model_voice as svc
    db,co,*_=portal;monkeypatch.setattr(settings,'COMPANY_DURABLE_AI_METRICS_ENABLED',True)
    result=await prepared._lookup_company_models(ToolUseRequestPayload(svc.TOOL_NAME,'r29',{}),'current',1)
    assert result.success
    assert durable_metrics.snapshot(db,co[0].id)['channels']['voice']['counts']['succeeded']==1
