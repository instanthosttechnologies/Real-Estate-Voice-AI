"""Company voice sessions use a read-only scoped data lane, never legacy tools."""
import asyncio
import json
import uuid
from unittest.mock import AsyncMock

import pytest
from test_universal_dataset_phase2 import db_session, setup_tenants_and_datasets
from app.models.company import Company
from app.services.voice.base import ToolUseRequestPayload
from app.services.voice.mock_driver import MockVoiceDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice import orchestrator as module


def make_orch(db, company_id):
    return VoiceSessionOrchestrator(session_id=str(uuid.uuid4()), driver=MockVoiceDriver(enable_synthetic_tones=False), db=db, company_id=company_id)


@pytest.mark.asyncio
async def test_tenant_advertises_only_scoped_read_tool(db_session, setup_tenants_and_datasets):
    ctx = setup_tenants_and_datasets
    orch = make_orch(db_session, ctx['comp_auto'].id)
    await orch.start()
    try:
        specs = orch.driver._session_tools[orch.session_id]
        assert [s['toolSpec']['name'] for s in specs] == ['query_business_dataset']
        props = specs[0]['toolSpec']['inputSchema']['json']['properties']
        assert 'company_id' not in props and 'dataset_id' not in props
        prompt = orch.driver._session_preambles[orch.session_id]
        assert 'Vehicle Inventory' in prompt and 'read-only' in prompt
        assert 'Brookfield Point' not in prompt and 'Consumer Electronics' not in prompt
    finally:
        await orch.close()


@pytest.mark.asyncio
async def test_platform_retains_legacy_tools(db_session):
    orch = make_orch(db_session, None)
    await orch.start()
    try:
        names = {s['toolSpec']['name'] for s in orch.driver._session_tools[orch.session_id]}
        assert {'search_properties', 'book_site_visit', 'show_property_images', 'query_business_dataset'} <= names
    finally:
        await orch.close()


@pytest.mark.asyncio
async def test_authenticated_company_overrides_model_scope(db_session, setup_tenants_and_datasets):
    ctx = setup_tenants_and_datasets
    orch = make_orch(db_session, ctx['comp_auto'].id)
    orch.driver.send_tool_result = AsyncMock()
    send = AsyncMock()
    await orch._handle_tenant_tool(ToolUseRequestPayload('query_business_dataset', 'q1', {'query':'Toyota', 'company_id':str(ctx['comp_elec'].id)}), 'turn', 1, send)
    result = orch.driver.send_tool_result.call_args.kwargs['result']
    assert result['success'] and result['data']['found']
    assert result['data']['records'][0]['display_identifier'] == 'Camry SE'
    assert 'Dealer_Margin' not in json.dumps(result) and 'Confidential_Note' not in json.dumps(result)
    assert 'dataset_id' not in result['data']
    assert json.loads(send.call_args.args[0])['data'] is None


@pytest.mark.asyncio
@pytest.mark.parametrize('name,args', [
    ('search_properties', {'city':'Bangalore'}), ('get_property_details', {'project_id':'BM-0006'}),
    ('show_property_images', {'project_id':'BM-0006'}), ('book_site_visit', {}),
    ('reschedule_site_visit', {}), ('cancel_site_visit', {}), ('transfer_to_human', {}),
    ('query_active_dataset', {}), ('query_business_dataset', {'dataset_id':str(uuid.uuid4())}),
    ('query_business_dataset', ['bad']),
])
async def test_legacy_and_explicit_dataset_tools_do_not_dispatch(db_session, setup_tenants_and_datasets, monkeypatch, name, args):
    orch = make_orch(db_session, setup_tenants_and_datasets['comp_auto'].id)
    dispatch = AsyncMock(side_effect=AssertionError('must not dispatch'))
    monkeypatch.setattr(module, 'dispatch_agent_tool', dispatch)
    orch.driver.send_tool_result = AsyncMock()
    send = AsyncMock()
    await orch._handle_tenant_tool(ToolUseRequestPayload(name, 'x', args), 'turn', 1, send)
    dispatch.assert_not_called()
    assert orch.driver.send_tool_result.call_args.kwargs['is_error'] is True
    assert not json.loads(send.call_args.args[0])['success']


@pytest.mark.asyncio
async def test_company_without_dataset_does_not_fallback(db_session):
    company = Company(name='No published records')
    db_session.add(company); db_session.commit()
    orch = make_orch(db_session, company.id)
    orch.driver.send_tool_result = AsyncMock()
    await orch._handle_tenant_tool(ToolUseRequestPayload('query_business_dataset', 'q', {'query':'Bangalore'}), 'turn', 1, AsyncMock())
    data = orch.driver.send_tool_result.call_args.kwargs['result']['data']
    assert not data['found'] and data['records'] == []


@pytest.mark.asyncio
async def test_actual_mock_pipeline_tenant_search_and_no_platform_context(db_session, setup_tenants_and_datasets, monkeypatch):
    orch = make_orch(db_session, setup_tenants_and_datasets['comp_auto'].id)
    await orch.start()
    events = []
    finished = asyncio.Event()
    async def send(raw):
        event = json.loads(raw); events.append(event)
        if event.get('type') == 'transcript' and event.get('role') == 'assistant' and 'Camry SE' in event.get('delta', ''):
            finished.set()
    def unexpected(*a, **kw):
        raise AssertionError('platform resolver must not run')
    monkeypatch.setattr(orch, 'resolve_readonly_turn_context', unexpected)
    monkeypatch.setattr(orch, '_normalize_asr_utterance', unexpected)
    task = asyncio.create_task(orch.run_pipeline(send, AsyncMock()))
    try:
        await orch.handle_incoming_text('Toyota')
        await asyncio.wait_for(finished.wait(), timeout=5)
        assert any(e.get('type') == 'tool_call_complete' and e.get('tool_name') == 'query_business_dataset' and e.get('success') for e in events)
        assert not any(e.get('tool_name') == 'search_properties' for e in events)
        assert await orch.handle_select_property('BM-0006') is None
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await orch.close()
