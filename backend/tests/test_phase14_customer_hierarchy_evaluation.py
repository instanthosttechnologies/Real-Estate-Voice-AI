from dataclasses import replace
import pytest
from app.services.agent.conversation_evaluation import TurnCase,evaluate_turns
from test_phase14_core_completion import graph_portal
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal
from test_phase14_legacy_rest_boundary import customer_headers

URL='/api/v1/company-ai/catalogue-hierarchy/fields'
@pytest.mark.parametrize('case,code',[('approved',200),('anonymous',401),('unverified',403),('other_company',200),('wrong_domain',409),('no_hierarchy',200),('duplicate',409)])
def test_hierarchy_options(graph_portal,case,code):
    db,co,users,customers,ds,row,client=graph_portal
    headers=customer_headers(customers[0],verified=case!='unverified')
    if case=='anonymous':headers={}
    if case=='other_company':headers=customer_headers(customers[1])
    if case=='wrong_domain':ds.domain_name='Automotive'
    if case=='no_hierarchy':ds.approved_fields=['Price','Secret']
    if case=='duplicate':ds.approved_fields=['City','City']
    db.commit();r=client.get(URL,headers=headers);assert r.status_code==code,r.text
    if code==200:
        assert 'Secret' not in r.text and 'dataset_id' not in r.text
        if case=='approved':assert set(r.json()['hierarchy_fields'])=={'City','Property_Type'} and 'Price' in r.json()['filter_fields']
        elif case=='other_company':assert r.json()=={'hierarchy_fields':[],'filter_fields':[]}
        else:assert r.json()=={'hierarchy_fields':[],'filter_fields':['Price']}

GOOD=TurnCase('one',('property_a_price',),('property_a_price','property_a_city'),('property_a_price',),(),(),False,False,100)
@pytest.mark.parametrize('patch,key',[({'observed_facts':('invented',)},'unsupported_facts'),({'observed_facts':()},'missing_required_facts'),({'observed_actions':('unapproved_booking',)},'unexpected_actions'),({'expected_actions':('confirmed_visit',)},'missing_actions'),({'observed_clarification':True},'clarification_correct')])
def test_evaluation_detects_failure(patch,key):
    r=evaluate_turns([replace(GOOD,**patch)])
    assert r['passed']==0 and r['turn_success_rate']==0
    assert r['results'][0][key]==(False if key=='clarification_correct' else 1)

@pytest.mark.parametrize('patch',[{'required_facts':('unapproved',)},{'observed_facts':('dup','dup')},{'elapsed_ms':float('nan')},{'elapsed_ms':-1},{'expected_clarification':1},{'observed_actions':['not_tuple']},{'case_id':''}])
def test_invalid_labels(patch):
    with pytest.raises(ValueError):evaluate_turns([replace(GOOD,**patch)])

def test_empty_and_duplicate_cases():
    for cases in ([],[GOOD,GOOD]):
        with pytest.raises(ValueError):evaluate_turns(cases)

def test_labelled_turn_aggregates():
    r=evaluate_turns([GOOD,replace(GOOD,case_id='two',observed_facts=('property_a_price','extra'),elapsed_ms=300)])
    assert r['passed']==1 and r['grounded_turn_rate']==.5 and r['required_fact_coverage_rate']==1
    assert r['exact_action_rate']==1 and r['clarification_accuracy']==1 and r['p95_ms']==300 and r['mean_ms']==200
