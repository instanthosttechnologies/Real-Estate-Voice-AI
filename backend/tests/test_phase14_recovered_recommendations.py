import asyncio
import uuid
from types import SimpleNamespace
import pytest
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.recovery import (ReadRecoveryStore, capture_references,
    explicit_recommendation_recall, revalidate_references)
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.mock_driver import MockVoiceDriver
from app.services.voice.base import VoiceServerEvent, VoiceEventType, ToolUseRequestPayload, TranscriptDeltaPayload


def record(name, **changes):
    return dict(Project_Name=name, Record_Type='actual_project', Verification_Status='verified', Publish_To_AI=True) | changes


def catalogue(projects):
    return SimpleNamespace(projects=projects, _is_publishable_project=DemoDatasetService._is_publishable_project)


def refs():
    return capture_references([{'project_id':'BM-0101','project_name':'First Project','price':'old price','otp':'private'},
                               {'project_id':'BM-0106','project_name':'Second Project'}])


def test_checkpoint_keeps_only_bounded_identity_and_respects_owner():
    store = ReadRecoveryStore(); owner = (uuid.uuid4(), None, None, False)
    values = refs()
    assert store.save('r14', owner, ExtractedCustomerRequirements(), 1, 1, references=values)
    assert store.take('r14', (uuid.uuid4(),None,None,False)) is None
    values[0]['project_id'] = 'changed'
    cp = store.take('r14', owner)
    assert cp['references'] == refs()
    assert set(cp['references'][0]) == {'project_id','identity_digest'}
    assert 'First Project' not in str(cp) and 'old price' not in str(cp) and 'otp' not in str(cp)
    assert store.take('r14', owner) is None


@pytest.mark.parametrize('alteration', ['missing','renamed','unpublished','unverified','demo'])
def test_exact_revalidation_rejects_stale_or_unapproved(alteration):
    projects = {'BM-0101':record('First Project'), 'BM-0106':record('Second Project'),
                'BM-0999':record('First Project')}
    if alteration == 'missing': del projects['BM-0101']
    elif alteration == 'renamed': projects['BM-0101']['Project_Name']='Replacement Project'
    elif alteration == 'unpublished': projects['BM-0101']['Publish_To_AI']=False
    elif alteration == 'unverified': projects['BM-0101']['Verification_Status']='pending'
    else: projects['BM-0101']['Record_Type']='demo'
    valid, unavailable = revalidate_references(refs(), catalogue(projects))
    assert valid == [{'project_id':'BM-0106','project_name':'Second Project'}]
    assert unavailable == 1


def test_exact_revalidation_preserves_order_only_identity_and_normalizes_names():
    valid, unavailable = revalidate_references(refs(), catalogue({'BM-0106':record('Second Project', Price=999),
        'BM-0101':record(' FIRST  PROJECT ', Price=123)}))
    assert [p['project_id'] for p in valid] == ['BM-0101','BM-0106']
    assert all(set(p)=={'project_id','project_name'} for p in valid)
    assert unavailable == 0


def test_capture_rejects_invalid_and_duplicate_id_and_caps_list():
    a={'project_id':'BM-0101','project_name':'First Project'}
    assert len(capture_references([a,a,{'project_id':'../unsafe','project_name':'Unsafe'}, {'project_id':'BM-0106','project_name':'Second'}])) == 1


@pytest.mark.parametrize('text', ['Do not show my previous recommendations', 'Book my previous recommendations',
    'If I ask later show my previous recommendations', 'What is the price of my previous recommendations?'])
def test_recall_does_not_accept_unrelated_or_negated_request(text):
    assert not explicit_recommendation_recall(text)


def test_fresh_recall_pipeline_keeps_selection_and_booking_empty(monkeypatch):
    svc = DemoDatasetService.get_instance()
    pid, project = next((pid, p) for pid,p in svc.projects.items() if svc._is_publishable_project(p))
    name = project['Project_Name']
    saved = capture_references([{'project_id':pid,'project_name':name},{'project_id':'missing-r14','project_name':'Gone'}])
    class Driver(MockVoiceDriver):
        def __init__(self): super().__init__(); self.results=[]
        async def receive_events(self, session_id):
            yield VoiceServerEvent(session_id=session_id,event_type=VoiceEventType.TOOL_USE_REQUEST,
                tool_request_payload=ToolUseRequestPayload(tool_use_id='opening',tool_name='get_session_preferences',arguments={'scope':'recovered_recommendations'}))
            for i,text in enumerate(['Do not show my previous recommendations', 'Show my previous recommendations.']):
                yield VoiceServerEvent(session_id=session_id,event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    transcript_payload=TranscriptDeltaPayload(role='user',delta=text,is_final=True,turn_id=f'u{i}'))
                yield VoiceServerEvent(session_id=session_id,event_type=VoiceEventType.TOOL_USE_REQUEST,
                    tool_request_payload=ToolUseRequestPayload(tool_use_id=f't{i}',tool_name='get_session_preferences',arguments={'scope':'recovered_recommendations'}))
        async def send_tool_result(self, session_id, tool_use_id, result, is_error=False): self.results.append(result)
    driver=Driver(); orch=VoiceSessionOrchestrator(session_id='r14', driver=driver, db=None, customer_id=uuid.uuid4())
    orch.restore_read_preferences({'requirements':{},'turn_counter':1,'turn_epoch':1,'references':saved})
    async def sink(_): pass
    orch.is_active=True
    asyncio.run(orch.run_pipeline(sink,sink))
    assert len(driver.results)==3
    assert all('recovered_recommendations' not in result['data'] for result in driver.results[:2])
    result=driver.results[2]['data']
    assert result['recovered_recommendations']==[{'project_id':pid,'project_name':name}]
    assert result['unavailable_count']==1
    assert not orch.session_state.recommended_properties and orch.session_state.selected_property is None
    assert orch._booking_otp is None and orch._approved_booking_args is None
