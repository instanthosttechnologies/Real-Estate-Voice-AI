"""Version publication and record identity must fail closed for customer reads."""
import uuid
import pytest
from test_universal_dataset_phase2 import db_session, setup_tenants_and_datasets
from app.models.company import Company
from app.services.dataset.manager import upload_and_import_dataset, approve_dataset_schema, activate_dataset
from app.schemas.dataset import DatasetApprovalRequest
from app.services.dataset.retrieval import query_universal_dataset
from app.services.agent.dispatcher import dispatch_agent_tool


def test_retired_version_not_readable_by_id(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    tenant = c['comp_auto'].id
    old = c['ds_auto']
    new = upload_and_import_dataset(db_session, b'Model,Price\nNew car,100\n', 'replacement.csv', company_id=tenant)
    approve_dataset_schema(db_session, new.id, tenant, DatasetApprovalRequest(approved_fields=['Model', 'Price'], display_identifier='Model'))
    assert query_universal_dataset(db_session, company_id=tenant, dataset_id=new.id, allow_inactive_preview=True)['found']
    with pytest.raises(ValueError, match='not currently active'):
        query_universal_dataset(db_session, company_id=tenant, dataset_id=new.id)
    activate_dataset(db_session, new.id, tenant)
    with pytest.raises(ValueError, match='not currently active'):
        query_universal_dataset(db_session, company_id=tenant, dataset_id=old.id)
    assert query_universal_dataset(db_session, company_id=tenant)['records'][0]['display_identifier'] == 'New car'


def test_missing_selected_record_does_not_broaden(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    r = query_universal_dataset(db_session, company_id=c['comp_auto'].id, query_text='Toyota', conversation_context={'selected_record_id': 'Old retired record'})
    assert r['requires_clarification'] and not r['found'] and not r['records']


def test_explicit_comparison_overrides_stale_selection(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    r = query_universal_dataset(db_session, company_id=c['comp_auto'].id, intent='compare', record_identifiers=['Camry SE', 'Model S Plaid'], conversation_context={'selected_record_id': 'Accord Hybrid'})
    assert {x['display_identifier'] for x in r['records']} == {'Camry SE', 'Model S Plaid'}


def test_missing_comparison_member_does_not_return_partial_comparison(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    r = query_universal_dataset(db_session, company_id=c['comp_auto'].id, intent='compare', record_identifiers=['Camry SE', 'Unknown item'])
    assert r['requires_clarification'] and not r['records']


def test_company_without_dataset_never_gets_platform_demo(db_session):
    company = Company(id=uuid.uuid4(), name='No inventory')
    db_session.add(company); db_session.commit()
    response = dispatch_agent_tool(db_session, 'query_business_dataset', {'company_id': str(company.id), 'query': 'Bangalore'})
    assert response.success and not response.data['found'] and not response.data['records']


@pytest.mark.parametrize('kwargs', [dict(intent='unsupported'), dict(sort_order='sideways'), dict(aggregate_op='median'), dict(aggregate_op='sum'), dict(intent='aggregate')])
def test_invalid_query_operation_does_not_fall_back_to_search(db_session, setup_tenants_and_datasets, kwargs):
    c = setup_tenants_and_datasets
    with pytest.raises(ValueError):
        query_universal_dataset(db_session, company_id=c['comp_auto'].id, **kwargs)


def test_comparison_keeps_explicit_ids_despite_free_text(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    r = query_universal_dataset(db_session, company_id=c['comp_auto'].id, intent='compare', query_text='Toyota', record_identifiers=['Camry SE', 'Model S Plaid'])
    assert len(r['records']) == 2


def test_comparison_filtered_member_requires_clarification(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    r = query_universal_dataset(db_session, company_id=c['comp_auto'].id, intent='compare', filters={'Make': 'Toyota'}, record_identifiers=['Camry SE', 'Model S Plaid'])
    assert r['requires_clarification'] and not r['records']


def test_private_real_estate_name_cannot_bypass_schema_whitelist(db_session, setup_tenants_and_datasets):
    c = setup_tenants_and_datasets
    ds = c['ds_auto']
    ds.name = 'Real Estate private inventory'
    ds.approved_fields = None
    db_session.commit()
    with pytest.raises(ValueError, match='no approved fields'):
        query_universal_dataset(db_session, company_id=c['comp_auto'].id)
