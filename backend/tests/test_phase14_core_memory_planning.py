"""R26 read workflow and consent-bound customer memory regressions."""
import asyncio
import json
import pytest
from sqlalchemy import select
from app.models import CompanySearchMemory, DynamicDatasetRecord
from app.services.agent.dispatcher import dispatch_agent_tool
from app.api.v1 import company_search_memory as memory
from app.services import company_search_memory_voice as voice
from app.core.config import settings
from test_phase14_company_advisor import accounts, new_orch
from test_phase14_company_visits import visit_portal
from test_phase14_core_ai_extension import setup_catalogue
from test_phase14_legacy_rest_boundary import customer_headers


def execute(db,co,steps):
    return dispatch_agent_tool(db,'query_business_dataset',{'company_id':str(co.id),'read_plan':steps})


def test_dependent_plan(accounts,visit_portal):
    db,co,*_=setup_catalogue(accounts,visit_portal)
    r=execute(db,co[0],[{'query':'flat Bangalore','retrieval_mode':'vector','filters':{'Price':{'<=':5000000}}},{'intent':'details','use_records_from_step':1}])
    assert r.success and r.data['steps'][1]['uses_returned_records_from_step']==1
    assert r.data['steps'][1]['records'][0]['record_id']=='Alpha-101'
    assert 'Secret' not in str(r.data)

@pytest.mark.parametrize('plan',[
    [{'intent':'details','use_records_from_step':1},{'intent':'count'}],
    [{'intent':'count'},{'intent':'details','use_records_from_step':1}],
    [{'intent':'search'},{'intent':'details','use_records_from_step':1,'record_identifiers':['Alpha-101']}],
    [{'intent':'search'},{'intent':'details','use_records_from_step':1,'filters':{'Price':5000000}}],
    [{'intent':'search'},{'intent':'compare','use_records_from_step':1}],
    [{'query':'no match here','retrieval_mode':'vector'},{'intent':'details','use_records_from_step':1}],
    [{'intent':'search'},{'intent':'details','use_records_from_step':True}],
    [{'query_alternatives':['flat','flat'],'retrieval_mode':'vector'},{'intent':'count'}],
    [{'query_alternatives':['flat','flat under 50 lakh'],'retrieval_mode':'vector'},{'intent':'count'}],
    [{'query_alternatives':['flat','school'],'retrieval_mode':'keyword'},{'intent':'count'}],
    [{'query_alternatives':['flat','school'],'retrieval_mode':'vector','query':'flat'},{'intent':'count'}],
])
def test_plan_invalid_no_partial_results(accounts,visit_portal,plan):
    db,co,*_=setup_catalogue(accounts,visit_portal)
    r=execute(db,co[0],plan)
    assert not r.success and r.data is None

@pytest.mark.parametrize('price,expected',[(5000000,1),(4000000,0)])
def test_alternatives_share_filters_and_deduplicate(accounts,visit_portal,price,expected):
    db,co,*_=setup_catalogue(accounts,visit_portal)
    r=execute(db,co[0],[{'query_alternatives':['flat Bangalore','school'],'retrieval_mode':'vector','filters':{'Price':{'<=':price}}},{'intent':'count'}])
    assert r.success and r.data['steps'][0]['total_matches']==expected
    assert len(r.data['steps'][0]['records'])==expected


def test_reviewer_rejects_fabricated_approved_value(accounts,visit_portal,monkeypatch):
    from app.services.dataset import read_plan
    db,co,*_=setup_catalogue(accounts,visit_portal)
    real=read_plan.query_universal_dataset
    def altered(*args,**kwargs):
        data=real(*args,**kwargs)
        if data.get('records'): data['records'][0]['raw_attributes']['Price']=1
        return data
    monkeypatch.setattr(read_plan,'query_universal_dataset',altered)
    r=execute(db,co[0],[{'intent':'search'},{'intent':'count'}])
    assert not r.success and r.data is None

@pytest.fixture
def memory_portal(accounts,visit_portal):
    db,co,users,customers,ds,row=setup_catalogue(accounts,visit_portal)
    client,_=visit_portal; client.app.include_router(memory.router,prefix='/api/v1')
    return db,co,users,customers,ds,row,client

PATH='/api/v1/company-search-memory'
PAYLOAD={'confirmed_save':True,'filters':{'Price':{'<=':5000000}}}

def test_memory_explicit_save_recall_delete_and_isolation(memory_portal):
    db,co,users,c,ds,row,client=memory_portal; h=customer_headers(c[0]); other=customer_headers(c[1])
    assert client.post(PATH,json=PAYLOAD,headers=h).status_code==201
    stored=db.scalar(select(CompanySearchMemory)); assert stored and '5000000' not in stored.ciphertext
    assert client.post(PATH,json=PAYLOAD,headers=h).status_code==409
    assert client.get(PATH,headers=h).json()['filters']==PAYLOAD['filters']
    assert client.get(PATH,headers=other).status_code==404
    assert client.post(PATH+'/recall',json={'confirmed_recall':True},headers=other).status_code==404
    r=client.post(PATH+'/recall',json={'confirmed_recall':True},headers=h)
    assert r.status_code==200 and r.json()['records'][0]['record_id']=='Alpha-101' and not r.json()['booking_confirmed']
    assert 'Secret' not in r.text
    assert client.post(PATH+'/delete',json={'confirmed_delete':False},headers=h).status_code==422
    assert client.post(PATH+'/delete',json={'confirmed_delete':True},headers=other).status_code==200
    assert client.get(PATH,headers=h).status_code==200
    assert client.post(PATH+'/delete',json={'confirmed_delete':True},headers=h).status_code==200
    assert client.get(PATH,headers=h).status_code==404

@pytest.mark.parametrize('payload',[
    {'confirmed_save':False,'filters':{'Price':{'<=':5000000}}},
    {'confirmed_save':True,'filters':{'Secret':{'==':'private'}}},
    {'confirmed_save':True,'filters':{'Price':{'<=':-1}}},
    {'confirmed_save':True,'filters':{'Price':{'bogus':1}}},
    {'confirmed_save':True,'filters':{'Price':5000000}},
    {'confirmed_save':True,'filters':{'Description':{'contains':'school'}}},
    {'confirmed_save':True,'filters':{'Price':{'==':'someone@example.com'}}},
    {'confirmed_save':True,'filters':{'Price':{'==':1}},'company_id':'other'},
])
def test_memory_rejects_unapproved_storage(memory_portal,payload):
    db,co,users,c,ds,row,client=memory_portal
    assert client.post(PATH,json=payload,headers=customer_headers(c[0])).status_code==422
    assert db.scalar(select(CompanySearchMemory)) is None

@pytest.mark.parametrize('state,code',[('expired',404),('tampered',409),('version',409),('schema',409),('reassigned',404),('inactive',403)])
def test_memory_current_scope_and_integrity(memory_portal,state,code):
    db,co,users,c,ds,row,client=memory_portal; h=customer_headers(c[0])
    assert client.post(PATH,json=PAYLOAD,headers=h).status_code==201
    stored=db.scalar(select(CompanySearchMemory))
    if state=='expired': stored.expires_at=0
    elif state=='tampered': stored.ciphertext='invalid'
    elif state=='version': ds.version+=1
    elif state=='schema': ds.approved_fields=['Name','Price']
    elif state=='reassigned': users[0].company_id=co[1].id
    elif state=='inactive': users[0].is_active=False
    db.commit()
    assert client.post(PATH+'/recall',json={'confirmed_recall':True},headers=h).status_code==code


def test_memory_no_write_dry_run_and_no_implicit_consent(memory_portal,monkeypatch):
    db,co,users,c,ds,row,client=memory_portal; h=customer_headers(c[0]); monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',True)
    assert client.post(PATH,json=PAYLOAD,headers=h).status_code==409
    assert client.post(PATH+'/delete',json={'confirmed_delete':True},headers=h).status_code==409
    assert client.post(PATH+'/recall',json={'confirmed_recall':False},headers=h).status_code==422
    assert client.get(PATH).status_code==401
    assert client.get(PATH,headers=customer_headers(c[0],verified=False)).status_code==403

@pytest.mark.parametrize('text,ok',[('Use my saved search preferences.',True),('Please use my saved search preferences',True),('Do not use my saved search preferences',False),('Use my saved search preferences and book it',False)])
def test_explicit_voice_recall(memory_portal,text,ok):
    db,co,users,c,ds,row,client=memory_portal
    assert client.post(PATH,json=PAYLOAD,headers=customer_headers(c[0])).status_code==201
    r=voice.lookup(db,user_id=users[0].id,customer_id=c[0].id,company_id=co[0].id,verified=True,text=text)
    assert r.success==ok

@pytest.mark.asyncio
async def test_memory_mock_voice_pipeline(accounts,memory_portal):
    db,co,users,c,ds,row,client=memory_portal
    assert client.post(PATH,json=PAYLOAD,headers=customer_headers(c[0])).status_code==201
    orch=new_orch(accounts); events=[]; done=asyncio.Event()
    async def text(s):
        e=json.loads(s);events.append(e)
        if e.get('type')=='tool_call_complete' and e.get('tool_name')==voice.TOOL_NAME:done.set()
    async def audio(_):pass
    await orch.start()
    task=asyncio.create_task(orch.run_pipeline(text,audio))
    try:
        await orch.handle_incoming_text('Use my saved search preferences.')
        await asyncio.wait_for(done.wait(),5)
        completed=[e for e in events if e.get('type')=='tool_call_complete' and e.get('tool_name')==voice.TOOL_NAME]
        assert len(completed)==1 and completed[0]['success']
        assert completed[0]['data'] is None
    finally:
        task.cancel();await asyncio.gather(task,return_exceptions=True);await orch.close()


def test_memory_migration_upgrade_and_empty_downgrade():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine,inspect
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from app.models import Base
    path=Path(__file__).resolve().parents[1]/'alembic/versions/0015_company_search_memory.py'
    spec=importlib.util.spec_from_file_location('memory_migration',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    engine=create_engine('sqlite:///:memory:');Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name!='company_search_memories'])
    with engine.begin() as con:
        with Operations.context(MigrationContext.configure(con)):
            m.upgrade(); assert 'company_search_memories' in inspect(con).get_table_names()
            m.downgrade(); assert 'company_search_memories' not in inspect(con).get_table_names()
    engine.dispose()


def test_corrective_retry_preserves_exact_plan(accounts,visit_portal,monkeypatch):
    from app.services.dataset import read_plan
    db,co,*_=setup_catalogue(accounts,visit_portal)
    real=read_plan.query_universal_dataset; calls=[]
    def transient(*args,**kwargs):
        calls.append(kwargs.copy()); data=real(*args,**kwargs)
        if len(calls)==1: data['records'][0]['raw_attributes']['Price']=1
        return data
    monkeypatch.setattr(read_plan,'query_universal_dataset',transient)
    r=execute(db,co[0],[{'intent':'search','filters':{'Price':{'<=':5000000}}},{'intent':'details','use_records_from_step':1}])
    assert r.success and calls[0]==calls[1] and r.data['steps'][1]['records'][0]['raw_attributes']['Price']==5000000


def test_dependent_comparison_two_results(accounts,visit_portal):
    db,co,_,_,ds,row=setup_catalogue(accounts,visit_portal)
    db.add(DynamicDatasetRecord(dataset_id=ds.id,sheet_name=ds.primary_sheet,row_index=2,record_identifier='Alpha-102',raw_data=row.raw_data|{'Name':'Alpha-102','Price':4000000},normalized_search={},voice_summary='synthetic'));db.commit()
    r=execute(db,co[0],[{'intent':'search','filters':{'Price':{'<=':5000000}}},{'intent':'compare','use_records_from_step':1}])
    assert r.success and {x['record_id'] for x in r.data['steps'][1]['records']}=={'Alpha-101','Alpha-102'}


def test_combined_r25_r26_migrations_preserve_r24_data():
    import importlib.util
    import uuid
    from pathlib import Path
    from sqlalchemy import create_engine,inspect,text
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from app.models import Base,Company
    from sqlalchemy.orm import Session
    engine=create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name not in {'company_search_memories','company_semantic_vectors'}])
    with Session(engine) as db:
        company=Company(name='Synthetic migration preservation');db.add(company);db.commit();company_id=company.id
    with engine.begin() as con:
        with Operations.context(MigrationContext.configure(con)):
            root=Path(__file__).resolve().parents[1]/'alembic/versions'
            for n in (14,15):
                path=next(root.glob(f'{n:04d}_*.py'));spec=importlib.util.spec_from_file_location(f'migration_{n}',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.upgrade()
            assert {'company_search_memories','company_semantic_vectors'}<=set(inspect(con).get_table_names())
    with Session(engine) as db:
        assert db.get(Company,company_id).name=='Synthetic migration preservation'
    engine.dispose()
