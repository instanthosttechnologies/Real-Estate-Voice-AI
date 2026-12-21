"""Platform is its own namespace, not an implicit cross-company wildcard."""
import pytest
from test_universal_dataset_phase2 import db_session, setup_tenants_and_datasets
from app.services.dataset.manager import (get_active_dataset, upload_and_import_dataset, approve_dataset_schema, activate_dataset, rollback_dataset)
from app.services.dataset.retrieval import query_universal_dataset
from app.schemas.dataset import DatasetApprovalRequest


def test_unscoped_active_lookup_never_selects_private_company(db_session, setup_tenants_and_datasets):
    assert get_active_dataset(db_session) is None
    result = query_universal_dataset(db_session, query_text='Toyota')
    assert not result['found'] and result['records'] == []


def test_unscoped_explicit_id_cannot_read_private_company(db_session, setup_tenants_and_datasets):
    ctx = setup_tenants_and_datasets
    with pytest.raises(ValueError, match='Access denied'):
        query_universal_dataset(db_session, dataset_id=ctx['ds_auto'].id)


@pytest.mark.parametrize('operation', ['approve', 'activate', 'rollback'])
def test_platform_scope_cannot_mutate_private_dataset(db_session, setup_tenants_and_datasets, operation):
    ctx = setup_tenants_and_datasets
    ds = ctx['ds_auto']
    with pytest.raises(ValueError, match='authorized company'):
        if operation == 'approve':
            approve_dataset_schema(db_session, ds.id, approval=DatasetApprovalRequest(approved_fields=['Model'], display_identifier='Model'))
        elif operation == 'activate':
            activate_dataset(db_session, ds.id)
        else:
            rollback_dataset(db_session, ds.id)
    assert get_active_dataset(db_session, ctx['comp_auto'].id).id == ds.id
    assert ds.is_active and ds.status == 'active'


def test_platform_upload_stays_platform_even_with_existing_companies(db_session, setup_tenants_and_datasets):
    ctx = setup_tenants_and_datasets
    platform = upload_and_import_dataset(db_session, b'ID,Name\nP1,Public demo\n', 'platform.csv', auto_activate=True)
    assert platform.company_id is None
    assert get_active_dataset(db_session).id == platform.id
    assert get_active_dataset(db_session, ctx['comp_auto'].id).id == ctx['ds_auto'].id
    assert query_universal_dataset(db_session, dataset_id=platform.id, query_text='Public demo')['found']
    with pytest.raises(ValueError, match='Access denied'):
        query_universal_dataset(db_session, dataset_id=platform.id, company_id=ctx['comp_auto'].id)


def test_tenantless_voice_prompt_does_not_expose_private_domain(db_session, setup_tenants_and_datasets):
    from app.services.voice.orchestrator import VoiceSessionOrchestrator
    from app.services.voice.mock_driver import MockVoiceDriver
    import uuid
    ctx = setup_tenants_and_datasets
    orch = VoiceSessionOrchestrator(session_id=str(uuid.uuid4()), driver=MockVoiceDriver(), db=db_session)
    prompt = orch._build_system_preamble()
    assert 'Vehicle Inventory' not in prompt and 'AutoNation' not in prompt
    orch.company_id = ctx['comp_auto'].id
    assert 'Vehicle Inventory' in orch._build_system_preamble()
