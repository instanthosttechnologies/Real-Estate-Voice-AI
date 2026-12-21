import asyncio
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.security import encrypt_transcript, decrypt_transcript
from app.models import Base, Conversation, Customer, AuditLog
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.services.voice.recovery import ReadRecoveryStore
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.mock_driver import MockVoiceDriver


def test_checkpoint_single_use_scope_expiry_and_capacity():
    now = [100.0]
    store = ReadRecoveryStore(ttl=10, capacity=2, clock=lambda:now[0])
    owner = (uuid.uuid4(), None, None, False)
    other = (uuid.uuid4(), None, None, False)
    req = ExtractedCustomerRequirements(preferred_city='Bangalore', budget_max=10000000,
                                       clarification_prompt='do not retain this free text')
    assert store.save('a', owner, req, 2, 3)
    assert store.take('a', other) is None
    assert not store.save('a', other, req, 2, 3)
    assert not store.save('tenant', (owner[0],None,uuid.uuid4(),False), req, 0, 0)
    assert store.take('a', (*owner[:3], True)) is None
    value = store.take('a', owner)
    assert value['requirements']['preferred_city'] == 'Bangalore'
    assert 'clarification_prompt' not in value['requirements']
    assert set(value) == {'requirements','turn_counter','turn_epoch'}
    assert store.take('a', owner) is None
    assert store.save('a', owner, req, 0, 0)
    assert store.save('b', owner, req, 0, 0)
    assert store.save('c', owner, req, 0, 0)
    assert store.take('a', owner) is None
    now[0] += 11
    assert store.take('b', owner) is None
    assert store.take('c', owner) is None
    assert not store.save('no-owner', (None,None,None,False), req, 0, 0)


def test_checkpoint_rejects_oversized_preferences():
    store = ReadRecoveryStore()
    req = ExtractedCustomerRequirements(preferred_city='x'*17000)
    assert not store.save('oversize', (uuid.uuid4(),None,None,False), req, 0, 0)


@pytest.mark.parametrize('corrupt', [True, False])
def test_transcript_persistence_preserves_old_history_and_retires_otp(monkeypatch, corrupt):
    monkeypatch.setattr(settings, 'DRY_RUN_TEST_MODE', False)
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        customer = Customer(full_name='Synthetic Visitor', phone='55500991')
        db.add(customer); db.flush()
        ciphertext = 'invalid-old-ciphertext' if corrupt else encrypt_transcript('[Customer]: Earlier question')
        row = Conversation(session_id='history-safe', customer_id=customer.id, duration_seconds=21,
                           encrypted_transcript=ciphertext)
        db.add(row); db.commit()
        orch = VoiceSessionOrchestrator(session_id='history-safe', driver=MockVoiceDriver(), db=db, customer_id=customer.id)
        challenge = SimpleNamespace(used=False)
        orch._booking_otp = challenge
        orch.transcript_entries = ['[Assistant]: New answer']
        asyncio.run(orch.close())
        db.refresh(row)
        assert challenge.used and orch._booking_otp is None
        if corrupt:
            assert row.encrypted_transcript == ciphertext and row.duration_seconds == 21
            assert db.scalar(select(AuditLog).where(AuditLog.action=='VOICE_SESSION_COMPLETED')) is None
        else:
            assert decrypt_transcript(row.encrypted_transcript) == '[Customer]: Earlier question\n[Assistant]: New answer'
            assert db.scalar(select(AuditLog).where(AuditLog.action=='VOICE_SESSION_COMPLETED')) is not None
    engine.dispose()


@pytest.mark.parametrize('role', ['local_tester', 'customer'])
def test_dry_run_close_rolls_back_without_transcript_lookup(monkeypatch, role):
    from unittest.mock import MagicMock
    monkeypatch.setattr(settings, 'DRY_RUN_TEST_MODE', role == 'customer')
    db = MagicMock()
    orch = VoiceSessionOrchestrator(session_id='dry-close', driver=MockVoiceDriver(), db=db, user_role=role)
    monkeypatch.setattr(settings, 'DRY_RUN_TEST_MODE', False)
    db.execute.side_effect = AssertionError('Dry-run closure must not query transcript ownership')
    asyncio.run(orch.close())
    db.rollback.assert_called_once()
    db.commit.assert_not_called()
    db.execute.assert_not_called()
    assert not orch.is_active


def test_rejected_transcript_owner_rolls_back_pending_changes(monkeypatch):
    monkeypatch.setattr(settings, 'DRY_RUN_TEST_MODE', False)
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        owner = Customer(full_name='Synthetic Owner', phone='55500992')
        other = Customer(full_name='Synthetic Other', phone='55500993')
        db.add_all([owner, other]); db.flush()
        row = Conversation(session_id='owned-history', customer_id=owner.id, duration_seconds=21,
                           encrypted_transcript=encrypt_transcript('Original history'))
        db.add(row); db.commit()
        orch = VoiceSessionOrchestrator(session_id='owned-history', driver=MockVoiceDriver(), db=db, customer_id=other.id)
        other.full_name = 'Uncommitted modification'
        db.flush()
        orch.transcript_entries = ['Unauthorized transcript']
        asyncio.run(orch.close())
        assert other.full_name == 'Synthetic Other'
        assert decrypt_transcript(row.encrypted_transcript) == 'Original history'
        assert row.duration_seconds == 21
        assert db.scalar(select(AuditLog).where(AuditLog.action=='VOICE_SESSION_COMPLETED')) is None
    engine.dispose()


def test_r10_checkpoint_preserves_sparse_history_but_not_actions():
    store = ReadRecoveryStore()
    owner = (uuid.uuid4(), None, None, False)
    req = ExtractedCustomerRequirements(preferred_city='Chennai', property_type='Villa', no_preference_fields=['budget_max'])
    history = {'initial': {'preferred_city':'Bangalore', 'budget_max':'10000000', 'otp':'secret'},
               'previous': {'city':'Bangalore', 'allowed_bhks':[2,3], 'max_budget':10000000, 'dataset_id':'private'},
               'removed': {'budget_max':10000000, 'evidence':'private transcript'},
               'selected_property': {'project_id':'BM-0006'}, 'approved_booking_args':{'confirmation':True}}
    assert store.save('history', owner, req, 7, 8, history)
    history['initial']['preferred_city'] = 'Changed'
    assert store.take('history', (uuid.uuid4(),None,None,False)) is None
    cp = store.take('history', owner)
    assert cp['history'] == {'initial':{'preferred_city':'Bangalore','budget_max':'10000000'},
                            'previous':{'city':'Bangalore','allowed_bhks':[2,3],'max_budget':'10000000'},
                            'removed':{'budget_max':'10000000'}}
    orch = VoiceSessionOrchestrator(session_id='history', driver=MockVoiceDriver(), db=None, customer_id=owner[0])
    orch.restore_read_preferences(cp)
    s = orch.session_state
    assert 'Bangalore' in s.format_historical_memory_summary()
    assert '10,000,000' in s.format_previous_requirements_summary()
    assert 'budget_max' in s.format_removed_requirements_summary()
    assert s.requirements.preferred_city == 'Chennai' and s.requirements.budget_max is None
    assert s.selected_property is None and not s.recommended_properties and s.last_search_criteria is None
    assert orch._booking_otp is None and orch._approved_booking_args is None
    assert store.take('history', owner) is None


def test_r10_invalid_and_oversized_history_does_not_prevent_current_recovery():
    store = ReadRecoveryStore()
    owner = (uuid.uuid4(), None, None, False)
    req = ExtractedCustomerRequirements(preferred_city='Chennai')
    assert store.save('bad', owner, req, 0, 0, {'initial':{'budget_max':'-1'},'previous':{'max_budget':'nan'},'removed':{'allowed_bhks':'wrong'}})
    assert 'history' not in store.take('bad', owner)
    assert store.save('big', owner, req, 0, 0, {'initial':{'preferred_city':'x'*20000}})
    assert store.take('big', owner)['requirements']['preferred_city'] == 'Chennai'


def test_r10_recovered_original_does_not_merge_new_search_fragments():
    orch = VoiceSessionOrchestrator(session_id='history', driver=MockVoiceDriver(), db=None, customer_id=uuid.uuid4())
    orch.restore_read_preferences({'requirements':{'preferred_city':'Chennai'},'turn_counter':2,'turn_epoch':2,
                                   'history':{'initial':{'preferred_city':'Bangalore'}}})
    s = orch.session_state
    s.record_requirement_snapshot(turn_id='next',evidence='new search',before_dump=s.requirements.model_dump(),
                                  after_dump={'preferred_city':'Chennai','budget_max':20000000,'allowed_bhks':[4]})
    assert s.initial_requirements == {'preferred_city':'Bangalore'}


def test_r10_recovered_original_requires_fresh_explicit_restore():
    from app.services.voice.base import VoiceServerEvent, VoiceEventType, ToolUseRequestPayload, TranscriptDeltaPayload
    class Driver(MockVoiceDriver):
        def __init__(self):
            super().__init__(); self.results = []
        async def receive_events(self, session_id):
            for i, text in enumerate(['What were my original requirements?', 'Restore my original requirements.']):
                yield VoiceServerEvent(session_id=session_id,event_type=VoiceEventType.TRANSCRIPT_DELTA,
                       transcript_payload=TranscriptDeltaPayload(role='user',delta=text,is_final=True,turn_id=f'u{i}'))
                yield VoiceServerEvent(session_id=session_id,event_type=VoiceEventType.TOOL_USE_REQUEST,
                       tool_request_payload=ToolUseRequestPayload(tool_use_id=f't{i}',tool_name='get_session_preferences',arguments={'scope':'restore_original'}))
        async def send_tool_result(self, session_id, tool_use_id, result, is_error=False):
            self.results.append(result)
    driver = Driver()
    orch = VoiceSessionOrchestrator(session_id='history', driver=driver, db=None, customer_id=uuid.uuid4())
    orch.restore_read_preferences({'requirements':{'preferred_city':'Chennai'},'turn_counter':2,'turn_epoch':2,
                                   'history':{'initial':{'preferred_city':'Bangalore','budget_max':10000000}}})
    async def sink(_): pass
    orch.is_active=True
    asyncio.run(orch.run_pipeline(sink,sink))
    assert driver.results[0]['data']['current_requirements']['preferred_city']=='Chennai'
    assert 'unchanged' in driver.results[0]['data']['voice_summary']
    assert driver.results[1]['data']['current_requirements']['preferred_city']=='Bangalore'
    assert orch.session_state.requirements.budget_max == 10000000
