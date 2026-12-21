"""Offline handoff integrity and the supplied migration's safety checks."""
import importlib.util
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.models import Base, Customer, Lead, AuditLog
from app.services.agent.dispatcher import dispatch_agent_tool


@pytest.fixture
def handoff_db():
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        customer = Customer(full_name='Synthetic Visitor', phone='5550000001')
        db.add(customer)
        db.flush()
        lead = Lead(customer_id=customer.id, lead_priority='medium')
        db.add(lead)
        db.commit()
        yield db, customer.id, lead.id
    engine.dispose()


def test_handoff_record_is_truthful_and_atomic(handoff_db):
    db, customer_id, lead_id = handoff_db
    result = dispatch_agent_tool(db, 'transfer_to_human', {'customer_id': str(customer_id), 'reason': 'Synthetic request'})
    assert result.success and result.data['saved'] is True
    assert result.data['notification_sent'] is False and result.data['telephony_bridged'] is False
    assert 'not been confirmed' in result.data['customer_message']
    audit = db.scalar(select(AuditLog).where(AuditLog.action == 'HUMAN_HANDOFF_REQUEST_QUEUED'))
    assert audit.meta_info['ticket_id'] == result.data['handoff_ticket_id']
    assert db.get(Lead, lead_id).lead_priority == 'urgent'


def test_handoff_commit_failure_does_not_leave_urgent_lead(handoff_db):
    db, customer_id, lead_id = handoff_db
    with patch.object(db, 'commit', side_effect=RuntimeError('synthetic failure')):
        result = dispatch_agent_tool(db, 'request_human_handoff', {'customer_id': str(customer_id), 'reason': 'Synthetic request'})
    assert not result.success and not result.data['saved']
    assert db.get(Lead, lead_id).lead_priority == 'medium'
    assert db.scalar(select(AuditLog).where(AuditLog.action == 'HUMAN_HANDOFF_REQUEST_QUEUED')) is None


def load_migration():
    path = Path(__file__).resolve().parents[2] / 'tools/migrate_customer_contacts.py'
    spec = importlib.util.spec_from_file_location('customer_migration', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_migration_check_does_not_modify_database(tmp_path):
    source = tmp_path / 'synthetic.sqlite'
    copy = tmp_path / 'synthetic-copy.sqlite'
    with sqlite3.connect(source) as db:
        db.executescript('CREATE TABLE customers(id TEXT PRIMARY KEY,full_name TEXT,phone TEXT,email TEXT,is_verified BOOLEAN); CREATE UNIQUE INDEX ix_customer_email ON customers(email);')
    before = source.read_bytes()
    load_migration().migrate(source, copy, False)
    assert source.read_bytes() == before and not copy.exists()


def test_migration_rejects_inline_unique_constraint(tmp_path):
    source = tmp_path / 'synthetic.sqlite'
    copy = tmp_path / 'synthetic-copy.sqlite'
    with sqlite3.connect(source) as db:
        db.executescript('CREATE TABLE customers(id TEXT PRIMARY KEY,full_name TEXT,phone TEXT UNIQUE,email TEXT,is_verified BOOLEAN);')
    before = source.read_bytes()
    with pytest.raises(RuntimeError, match='Unexpected UNIQUE constraint'):
        load_migration().migrate(source, copy, True)
    assert source.read_bytes() == before and not copy.exists()


@pytest.mark.parametrize('dry_run', [True, False])
def test_voice_handoff_uses_session_identity_and_never_simulates_success(handoff_db, monkeypatch, dry_run):
    import asyncio
    import json
    import uuid
    from app.core.config import settings
    from app.services.voice.base import ToolUseRequestPayload, TranscriptDeltaPayload, VoiceEventType, VoiceServerEvent
    from app.services.voice.orchestrator import VoiceSessionOrchestrator
    from test_phase4_performance_and_stability import _PerfDriver
    db, customer_id, lead_id = handoff_db
    other = Customer(full_name='Other Synthetic Visitor', phone='5550000002')
    db.add(other)
    db.flush()
    other_lead = Lead(customer_id=other.id, lead_priority='medium')
    db.add(other_lead)
    db.commit()
    other_id = other_lead.id
    monkeypatch.setattr(settings, 'DRY_RUN_TEST_MODE', dry_run)
    events = [
        VoiceServerEvent(event_type=VoiceEventType.TRANSCRIPT_DELTA, session_id='handoff', transcript_payload=TranscriptDeltaPayload(role='user', delta='Please let me speak with a human advisor.', is_final=True, turn_id='u1')),
        VoiceServerEvent(event_type=VoiceEventType.TOOL_USE_REQUEST, session_id='handoff', tool_request_payload=ToolUseRequestPayload(tool_name='transfer_to_human', tool_use_id='t1', arguments={'customer_id': str(other.id), 'customer_phone': other.phone, 'reason': 'Synthetic request'})),
    ]
    driver = _PerfDriver(events)
    orch = VoiceSessionOrchestrator(session_id='handoff', driver=driver, db=db, customer_id=customer_id, user_role='customer')
    orch.is_active = True
    orch._record_audit_log = lambda **kw: None
    async def close():
        orch.is_active = False
        orch._is_closed = True
    orch.close = close
    asyncio.run(orch.run_pipeline(lambda m: asyncio.sleep(0), lambda b: asyncio.sleep(0)))
    assert driver.tool_results
    reply = driver.tool_results[-1]['result']
    assert reply['success'] is (not dry_run)
    assert reply['data']['saved'] is (not dry_run)
    assert db.get(Lead, other_id).lead_priority == 'medium'
    audit = db.scalar(select(AuditLog).where(AuditLog.action == 'HUMAN_HANDOFF_REQUEST_QUEUED'))
    if dry_run:
        assert audit is None and db.get(Lead, lead_id).lead_priority == 'medium'
        assert orch.conversation_priority == 'medium'
    else:
        assert audit.resource_id == str(customer_id)
        assert db.get(Lead, lead_id).lead_priority == 'urgent'
        assert orch.conversation_priority == 'urgent'
