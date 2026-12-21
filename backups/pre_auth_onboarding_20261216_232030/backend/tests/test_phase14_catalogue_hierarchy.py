import pytest
from app.models import DynamicDatasetRecord
from app.services.dataset import hierarchical_retrieval as hierarchy
from test_phase14_core_completion import graph_portal
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal
from test_phase14_legacy_rest_boundary import customer_headers

URL='/api/v1/company-ai/catalogue-hierarchy'

@pytest.mark.parametrize('case,code',[('root',200),('parent',200),('leaf',200),('filter',200),('empty',200),('limited',200),('private',409),('duplicate',409),('path_long',409),('private_filter',409),('other_company',409),('unverified',403),('no_token',401),('tenant_override',422),('invalid_limit',422),('ambiguous',409),('missing_category',200),('wrong_domain',409)])
def test_hierarchy(graph_portal,case,code):
    db,co,users,customers,ds,row,client=graph_portal
    p={'levels':['City','Property_Type']};h=customer_headers(customers[0],verified=case!='unverified')
    if case=='parent':p['path']=['Bangalore']
    if case in ('leaf','limited'):p['path']=['Bangalore','Apartment']
    if case=='limited':p['limit']=1
    if case=='filter':p['filters']={'Price':{'<=':4000000}}
    if case=='empty':p['path']=['Missing']
    if case=='private':p['levels']=['Secret']
    if case=='duplicate':p['levels']=['City','City']
    if case=='path_long':p['path']=['Bangalore','Apartment','Other']
    if case=='private_filter':p['filters']={'Secret':{'==':'private'}}
    if case=='other_company':h=customer_headers(customers[1])
    if case=='no_token':h={}
    if case=='tenant_override':p['company_id']=str(co[1].id)
    if case=='invalid_limit':p['limit']=True
    if case=='ambiguous':db.add(DynamicDatasetRecord(dataset_id=ds.id,sheet_name=ds.primary_sheet,row_index=6,record_identifier='alpha-102',raw_data=row.raw_data,normalized_search={},voice_summary='synthetic'))
    if case=='missing_category':row.raw_data={k:v for k,v in row.raw_data.items() if k!='City'}
    if case=='wrong_domain':ds.domain_name='Automotive'
    db.commit();r=client.post(URL,json=p,headers=h);assert r.status_code==code,r.text
    if code!=200:return
    d=r.json();assert not d['booking_confirmed'] and 'Secret' not in r.text and 'Alpha-105' not in r.text
    if case=='root':assert d['groups']==[{'value':'Bangalore','count':3},{'value':'Chennai','count':1}] and d['total_matches']==4
    if case=='parent':assert d['groups']==[{'value':'Apartment','count':2},{'value':'Villa','count':1}]
    if case in ('leaf','limited'):assert d['total_matches']==2 and [x['record_id'] for x in d['records']]==(['Alpha-101'] if case=='limited' else ['Alpha-101','Alpha-102'])
    if case=='filter':assert d['groups']==[{'value':'Bangalore','count':1},{'value':'Chennai','count':1}]
    if case=='empty':assert d['total_matches']==0 and not d['groups']
    if case=='missing_category':assert d['unclassified_count']==1 and d['total_matches']==4


def test_changed_evidence_rejected(graph_portal,monkeypatch):
    db,co,users,customers,ds,row,client=graph_portal
    original=hierarchy._review
    def changed(db,identity,records):
        original(db,identity,records)
        row.raw_data=row.raw_data|{'City':'Changed'};db.flush()
    monkeypatch.setattr(hierarchy,'_review',changed)
    with pytest.raises(ValueError,match='evidence changed'):
        hierarchy.browse(db,co[0].id,['City'],['Bangalore'],{},4)
    db.rollback()
