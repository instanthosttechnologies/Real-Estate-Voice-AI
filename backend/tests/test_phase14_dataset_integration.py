"""Verify tenant-aware dispatcher and read-time approved-field grounding."""
from test_universal_dataset_phase2 import db_session, setup_tenants_and_datasets
from app.services.dataset.retrieval import query_universal_dataset
from app.services.agent.dispatcher import dispatch_agent_tool
from app.models.dataset import DynamicDatasetRecord
from sqlalchemy import select


def test_explicit_tenant_dataset_cannot_be_replaced_by_demo(db_session, setup_tenants_and_datasets):
    ctx = setup_tenants_and_datasets
    result = dispatch_agent_tool(db_session, 'query_business_dataset', {
        'query': 'Tesla', 'company_id': str(ctx['comp_auto'].id), 'dataset_id': str(ctx['ds_re'].id)
    })
    assert not result.success
    assert 'Access denied' in result.error_message


def test_stale_summary_cannot_disclose_unapproved_field(db_session, setup_tenants_and_datasets):
    ctx = setup_tenants_and_datasets
    rows = db_session.scalars(select(DynamicDatasetRecord).where(DynamicDatasetRecord.dataset_id == ctx['ds_auto'].id)).all()
    for row in rows:
        row.voice_summary = 'STALE CONFIDENTIAL TEXT'
    db_session.commit()
    result = query_universal_dataset(db_session, company_id=ctx['comp_auto'].id, query_text='Toyota')
    assert result['found']
    assert 'STALE CONFIDENTIAL TEXT' not in result['voice_grounding']
    assert all('STALE CONFIDENTIAL TEXT' not in r['voice_summary'] for r in result['records'])
