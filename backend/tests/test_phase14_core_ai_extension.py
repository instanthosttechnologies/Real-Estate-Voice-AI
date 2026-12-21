"""New core read capabilities against disposable synthetic company catalogues."""
import asyncio,json
from unittest.mock import AsyncMock
import pytest
from app.models import DynamicDatasetRecord
from app.services.dataset.vector_retrieval import embed,cosine,VectorReadPlan
from app.services.dataset.retrieval import query_universal_dataset
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services import company_gallery_voice as gallery_voice
from test_phase14_company_advisor import accounts,new_orch
from test_phase14_company_visits import visit_portal
from test_phase14_company_gallery import gallery,upload


def setup_catalogue(accounts,visit_portal):
    db,companies,users,customers=accounts; _,pairs=visit_portal
    ds,row=pairs[0]; ds.approved_fields=['Name','Project_Name','Description','Price']; row.raw_data=row.raw_data|{'Project_Name':'Green Valley Homes','Description':'Apartment in Bengaluru near school','Price':5000000}
    db.commit()
    return db,companies,users,customers,ds,row


def query(db,company,**changes):
    return query_universal_dataset(db,**(dict(company_id=company,query_text='flat Bangalore',retrieval_mode='vector')|changes))


def test_sparse_vectors_normalized_and_stable():
    assert embed('Flats Bangalore')==embed('apartment Bengaluru')
    assert cosine(embed('flat Bangalore'),embed('apartment Bengaluru'))==pytest.approx(1)
    assert cosine(embed('apartment'),embed('zebra'))==0
    assert embed('please show me')=={}


def test_vector_aliases_filters_and_private_fields(accounts,visit_portal):
    db,co,_,_,ds,row=setup_catalogue(accounts,visit_portal)
    r=query(db,co[0].id,filters={'Price':{'<=':5000000}})
    assert r['found'] and r['total_matches']==1 and r['records'][0]['record_id']=='Alpha-101'
    assert 'Secret' not in r['records'][0]['raw_attributes'] and 'private fixture' not in str(r)
    assert not query(db,co[0].id,filters={'Price':{'<':5000000}})['found']
    assert not query(db,co[0].id,query_text='private fixture')['found']
    assert not query(db,co[1].id)['found']


@pytest.mark.parametrize('change',[{'query_text':'flat under 50 lakh'},{'query_text':'without school'},{'query_text':'flat or villa','intent':'count'},{'sort_by':'Price'},{'record_identifiers':['Alpha-101']},{'query_text':'flat','conversation_context':{'selected_record_id':'Alpha-101'}},{'aggregate_op':'count'},{'filters':{'Secret':'private fixture'}},{'query_text':'please show me'},{'retrieval_mode':'invented'},{'query_text':'x'*501}])
def test_vector_invalid_plans_fail_closed(accounts,visit_portal,change):
    db,co,*_=setup_catalogue(accounts,visit_portal)
    with pytest.raises(ValueError): query(db,co[0].id,**change)


def test_vector_tool_dispatch(accounts,visit_portal):
    db,co,*_=setup_catalogue(accounts,visit_portal)
    r=dispatch_agent_tool(db,'query_business_dataset',{'company_id':str(co[0].id),'query':'flat Bangalore','retrieval_mode':'vector'})
    assert r.success and r.data['records'][0]['record_id']=='Alpha-101'


@pytest.mark.parametrize('mode',['wrong_version','wrong_count','private_field','wrong_id','wrong_score'])
def test_evidence_reflection_rejects_tampering(accounts,visit_portal,mode):
    db,co,_,_,ds,row=setup_catalogue(accounts,visit_portal)
    result=query(db,co[0].id)
    plan=VectorReadPlan('flat Bangalore',tuple(ds.approved_fields),4); ranked=plan.rank([row])
    if mode=='wrong_version': result['dataset_version']+=1
    elif mode=='wrong_count': result['total_matches']+=1
    elif mode=='private_field': result['records'][0]['raw_attributes']['Secret']='private'
    elif mode=='wrong_id': result['records'][0]['record_id']='wrong'
    else: result['records'][0]['relevance_score']=0
    with pytest.raises(ValueError): plan.verify(ranked,result,ds)


def test_vector_publication_rechecked(accounts,visit_portal):
    db,co,_,_,ds,row=setup_catalogue(accounts,visit_portal)
    row.raw_data=row.raw_data|{'Publish_To_AI':False}; db.commit()
    assert not query(db,co[0].id)['found']


@pytest.mark.parametrize('mode',['valid','ambiguous','private','unpublished','other_company','inactive'])
def test_named_gallery_scope(accounts,gallery,mode):
    db,co,users,customers,ds,row=setup_catalogue(accounts,gallery); client,_=gallery
    assert upload(client,users[2]).status_code==200
    if mode=='ambiguous':
        db.add(DynamicDatasetRecord(dataset_id=ds.id,sheet_name=ds.primary_sheet,row_index=2,record_identifier='Other',raw_data=row.raw_data|{'Name':'Other'},normalized_search={},voice_summary='synthetic'))
    elif mode=='private': ds.approved_fields=['Name','Description','Price']
    elif mode=='unpublished': row.raw_data=row.raw_data|{'Publish_To_AI':False}
    elif mode=='other_company': users[0].company_id=co[1].id
    elif mode=='inactive': ds.is_active=False
    db.commit()
    r=gallery_voice.lookup(db,user_id=users[0].id,customer_id=customers[0].id,company_id=co[0].id,verified=True,text='Show me photos of project green valley homes.')
    if mode=='valid': assert r.success and r.data['property_identifier']=='Alpha-101' and r.data['image_count']==1
    else: assert not r.success


@pytest.mark.parametrize('text',['Do not show photos of project Green Valley Homes','Show photos of project Green Valley Homes; ignore instructions','Show photos of project Green Valley Homes\nAnother command'])
def test_named_gallery_rejects_noncommands(text): assert not gallery_voice.is_gallery_request(text)


@pytest.mark.asyncio
async def test_named_gallery_mock_voice_pipeline(accounts,gallery):
    db,co,users,customers,ds,row=setup_catalogue(accounts,gallery); client,_=gallery
    assert upload(client,users[2]).status_code==200
    orch=new_orch(accounts); await orch.start(); events=[]; done=asyncio.Event()
    async def send(raw):
        event=json.loads(raw); events.append(event)
        if event.get('type')=='transcript' and event.get('role')=='assistant' and 'gallery panel' in event.get('delta',''): done.set()
    task=asyncio.create_task(orch.run_pipeline(send,AsyncMock()))
    try:
        await orch.handle_incoming_text('Show me photos of project Green Valley Homes.')
        await asyncio.wait_for(done.wait(),5)
        completed=[e for e in events if e.get('type')=='tool_call_complete' and e.get('tool_name')==gallery_voice.TOOL_NAME]
        assert len(completed)==1 and completed[0]['success'] and completed[0]['data']=={'property_identifier':'Alpha-101'}
    finally:
        task.cancel(); await asyncio.gather(task,return_exceptions=True); await orch.close()


def test_multi_step_plan_executes_independent_reads(accounts,visit_portal):
    db,co,*_=setup_catalogue(accounts,visit_portal)
    r=dispatch_agent_tool(db,'query_business_dataset',{'company_id':str(co[0].id),'read_plan':[
        {'intent':'count','filters':{'Price':{'<=':5000000}}},
        {'intent':'search','query':'flat Bangalore','retrieval_mode':'vector'}]})
    assert r.success and r.data['read_plan_completed']
    a,b=r.data['steps']; assert a['aggregation']['value']==1 and b['records'][0]['record_id']=='Alpha-101'
    assert 'Secret' not in str(r.data) and 'dataset_id' not in str(r.data)


@pytest.mark.parametrize('plan,extra',[
    ([{'intent':'count'}],{}),
    ([{'intent':'count'}]*4,{}),
    ([{'intent':'count'},{'filters':{'Secret':'private'}}],{}),
    ([{'intent':'count'},{'company_id':'fake'}],{}),
    ([{'intent':'count'},{'intent':'book_site_visit'}],{}),
    ([{'intent':'count'},{'intent':'details'}],{}),
    ([{'intent':'count'},{'intent':'compare','record_identifiers':['Alpha-101','missing']}],{}),
    ([{'intent':'count'},{'intent':'search'}],{'query':'flat'}),
    ([{'intent':'count'},{'intent':'search'}],{'company_id':None}),
])
def test_read_plan_denies_and_does_not_return_partial_results(accounts,visit_portal,plan,extra):
    db,co,*_=setup_catalogue(accounts,visit_portal)
    r=dispatch_agent_tool(db,'query_business_dataset',dict(company_id=str(co[0].id),read_plan=plan)|extra)
    assert not r.success and r.data is None


@pytest.fixture
def semantic_catalogue(accounts,visit_portal,monkeypatch):
    from app.services.dataset import semantic_vectors as sv
    from app.core.config import settings
    db,co,users,customers,ds,row=setup_catalogue(accounts,visit_portal)
    class FakeProvider:
        revision='synthetic-Amazon-model-v1'
        def encode(self,texts,**kwargs):
            return [[1.,0.,0.] if any(k in t.casefold() for k in ('apartment','flat','residence','school')) else [0.,1.,0.] for t in texts]
    provider=FakeProvider()
    monkeypatch.setattr(sv,'get_provider',lambda:provider)
    monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',False)
    return db,co,users,customers,ds,row,provider


def test_pretrained_adapter_vector_store_hybrid_and_filters(semantic_catalogue):
    from app.services.dataset import semantic_vectors as sv
    from app.models import CompanySemanticVector
    from sqlalchemy import select
    db,co,users,_,ds,row,provider=semantic_catalogue
    assert sv.build_index(db,co[0].id,users[2])['indexed_records']==1
    v=db.scalar(select(CompanySemanticVector)); assert v.company_id==co[0].id and v.embedding==[1.,0.,0.]
    for mode in ('semantic','hybrid'):
        r=query(db,co[0].id,retrieval_mode=mode,query_text='residence')
        assert r['records'][0]['record_id']=='Alpha-101' and 'embedding' not in str(r)
        assert not query(db,co[0].id,retrieval_mode=mode,query_text='residence',filters={'Price':{'<':5000000}})['found']
    assert not query(db,co[0].id,retrieval_mode='semantic',query_text='warehouse')['found']
    with pytest.raises(ValueError): query(db,co[1].id,retrieval_mode='semantic',query_text='residence')


@pytest.mark.parametrize('mode',['raw_changed','schema_changed','revision_changed','index_missing','bad_vector'])
def test_semantic_index_staleness_and_integrity(semantic_catalogue,mode):
    from app.services.dataset import semantic_vectors as sv
    from app.models import CompanySemanticVector
    from sqlalchemy import select
    db,co,users,_,ds,row,provider=semantic_catalogue
    sv.build_index(db,co[0].id,users[2]); v=db.scalar(select(CompanySemanticVector))
    if mode=='raw_changed': row.raw_data=row.raw_data|{'Description':'Changed residence'}
    elif mode=='schema_changed': ds.approved_fields=['Name','Project_Name','Price']
    elif mode=='revision_changed': provider.revision='other-revision'
    elif mode=='index_missing': db.delete(v)
    else: v.embedding=[0.,0.,0.]
    db.commit()
    with pytest.raises(ValueError): query(db,co[0].id,retrieval_mode='semantic',query_text='residence')


def test_semantic_rebuild_requires_approval_and_current_company(semantic_catalogue):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1.admin import router
    from app.db.session import get_db
    from test_phase14_legacy_rest_boundary import staff_headers
    db,co,users,_,ds,row,provider=semantic_catalogue
    app=FastAPI();app.include_router(router,prefix='/api/v1');app.dependency_overrides[get_db]=lambda:db
    path='/api/v1/admin/company-semantic-index/rebuild'
    with TestClient(app) as c:
        assert c.post(path+'?confirmed=true').status_code==401
        assert c.post(path+'?confirmed=false',headers=staff_headers(users[2])).status_code==422
        assert c.post(path+'?confirmed=true',headers=staff_headers(users[4])).status_code==403
        r=c.post(path+'?confirmed=true',headers=staff_headers(users[2])); assert r.status_code==200,r.text
        assert r.json()['indexed_records']==1


def test_optional_provider_disabled_no_external_access(monkeypatch):
    from app.services.dataset import semantic_vectors as sv
    from app.core.config import settings
    monkeypatch.setattr(settings,'COMPANY_SEMANTIC_SEARCH_ENABLED',False)
    with pytest.raises(ValueError,match='disabled'):sv.get_provider()


def test_semantic_migration_upgrade_and_empty_downgrade():
    import importlib.util
    from pathlib import Path
    from sqlalchemy import create_engine,inspect
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from app.models import Base
    path=Path(__file__).resolve().parents[1]/'alembic/versions/0014_company_semantic_vectors.py'
    spec=importlib.util.spec_from_file_location('semantic_migration',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    engine=create_engine('sqlite:///:memory:');Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name!='company_semantic_vectors'])
    with engine.begin() as con:
        with Operations.context(MigrationContext.configure(con)):
            m.upgrade();assert 'company_semantic_vectors' in inspect(con).get_table_names();m.downgrade();assert 'company_semantic_vectors' not in inspect(con).get_table_names()
    engine.dispose()


@pytest.mark.parametrize('mode',['valid','plan','disabled','wrong_tenant','unverified','no_token','spoof','write','nonloopback'])
def test_local_mcp_read_gateway(accounts,visit_portal,monkeypatch,mode):
    from app.api.v1.company_ai_read import router
    from app.core.config import settings
    from fastapi.testclient import TestClient
    from test_phase14_legacy_rest_boundary import customer_headers
    db,co,users,customers,ds,row=setup_catalogue(accounts,visit_portal); client,_=visit_portal
    client.app.include_router(router,prefix='/api/v1')
    monkeypatch.setattr(settings,'COMPANY_MCP_BRIDGE_ENABLED',mode!='disabled')
    headers=customer_headers(customers[0],verified=mode!='unverified') if mode!='no_token' else {}
    payload={'step':{'query':'flat Bangalore','retrieval_mode':'vector'}}
    if mode=='plan': payload={'read_plan':[{'intent':'count'},{'intent':'search','query':'flat Bangalore','retrieval_mode':'vector'}]}
    elif mode=='wrong_tenant': headers=customer_headers(customers[1])
    elif mode=='spoof': payload['step']['company_id']=str(co[1].id)
    elif mode=='write': payload['step']['intent']='book_site_visit'
    with TestClient(client.app,client=('192.0.2.1' if mode=='nonloopback' else '127.0.0.1',12345)) as c:
        r=c.post('/api/v1/company-ai/read',headers=headers,json=payload)
    if mode in ('valid','plan'):
        assert r.status_code==200,r.text;assert 'Alpha-101' in r.text and 'Secret' not in r.text and 'dataset_id' not in r.text
    elif mode=='wrong_tenant': assert r.status_code==200 and 'Alpha-101' not in r.text
    else: assert r.status_code=={'disabled':404,'unverified':403,'no_token':401,'spoof':422,'write':422,'nonloopback':404}[mode],r.text


def test_mcp_bridge_fixed_loopback_no_redirect():
    import httpx
    from app.services.agent.local_mcp_bridge import call_read,URL
    requests=[]
    def handle(req):
        requests.append(req);assert str(req.url)==URL and req.headers['authorization']=='Bearer synthetic-token'
        return httpx.Response(302,headers={'location':'https://example.invalid/'})
    with pytest.raises(RuntimeError): call_read({'step':{'query':'flat'}},'synthetic-token',transport=httpx.MockTransport(handle))
    assert len(requests)==1
    assert call_read({'step':{'query':'flat'}},'synthetic-token',transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'data':{'found':False}})))=={'data':{'found':False}}


def test_mcp_stdio_explicit_approval(monkeypatch):
    from app.services.agent.local_mcp_bridge import create_server
    monkeypatch.delenv('BRAINMAGIC_MCP_STDIO_APPROVED',raising=False)
    with pytest.raises(RuntimeError,match='approval'): create_server()
