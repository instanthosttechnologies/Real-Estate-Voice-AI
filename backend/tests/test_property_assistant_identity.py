"""Offline regressions for customer-facing assistant identity and source privacy."""

import pytest
from types import SimpleNamespace

from app.services.voice.base import VoiceEventType
from app.services.voice.mock_driver import MockVoiceDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator


WELCOME = "Welcome! I'm your property assistant. How can I help you today?"
FORBIDDEN = (
    "master real estate dataset",
    "brainmagic_realestate",
    "database",
    "postgresql",
    "spreadsheet",
    "workbook",
    "synchronization",
    "api",
)


def test_prompt_does_not_inject_active_source_identity_or_greeting():
    from app.services.dataset import manager

    active = SimpleNamespace(
        name="Master Real Estate Dataset",
        version=42,
        primary_sheet="InternalWorkbookSheet",
        total_rows=123,
        welcome_greeting="I help you with the Master Real Estate Dataset.",
        domain_name="Real Estate",
        approved_fields=["Project_ID"],
    )
    original = manager.get_active_dataset
    manager.get_active_dataset = lambda *args, **kwargs: active
    try:
        orchestrator = VoiceSessionOrchestrator(
            session_id="identity_prompt", driver=MockVoiceDriver(), db=None,
            customer_id=None, user_role="customer",
        )
        prompt = orchestrator._build_system_preamble()
    finally:
        manager.get_active_dataset = original

    assert WELCOME in prompt
    assert "Property Assistant" in prompt
    assert active.name not in prompt
    assert active.primary_sheet not in prompt
    assert active.welcome_greeting not in prompt
    assert "Never mention dataset or workbook names" in prompt


def test_model_facing_tool_result_strips_source_names_and_totals():
    safe = VoiceSessionOrchestrator._customer_safe_tool_result({
        "tool_name": "search_properties",
        "data": {
            "dataset_name": "Master Real Estate Dataset",
            "total_actual_projects": 123,
            "total_matches": 3,
            "aggregation": {"operation": "count", "value": 3},
            "properties": [{"project_name": "Harbor Point", "price": "₹2 Cr"}],
            "voice_summary": "I found one matching commercial listing in Bengaluru.",
        },
        "anti_hallucination_guidance": "internal",
    })
    rendered = str(safe).lower()
    assert "master real estate dataset" not in rendered
    assert "master real estate dataset" not in rendered
    assert "total_actual_projects" not in rendered
    assert safe["data"]["total_matches"] == 3
    assert safe["data"]["aggregation"]["value"] == 3
    assert safe["data"]["properties"][0]["project_name"] == "Harbor Point"
    assert safe["data"]["voice_summary"] == "I found one matching commercial listing in Bengaluru."
    assert "Never mention internal information sources" in safe["anti_hallucination_guidance"]


@pytest.mark.asyncio
async def test_mock_customer_facing_greeting_and_normal_answer_hide_internal_terms():
    driver = MockVoiceDriver()
    session_id = "identity_mock"
    await driver.start_session(
        session_id=session_id,
        prompt_preamble="Property Assistant",
        tools=[],
        customer_name="Sarah",
    )
    queue = driver._session_queues[session_id]
    greeting_events = []
    while not queue.empty():
        greeting_events.append(queue.get_nowait())
    greeting = next(
        e.transcript_payload.delta for e in greeting_events
        if e.event_type == VoiceEventType.TRANSCRIPT_DELTA
    )
    assert greeting == "Welcome, Sarah! I'm your property assistant. How can I help you today?"

    await driver.send_text_input(session_id, "Can you help me with my plans?")
    responses = []
    while not queue.empty():
        event = queue.get_nowait()
        if event.event_type == VoiceEventType.TRANSCRIPT_DELTA and event.transcript_payload.role == "assistant":
            responses.append(event.transcript_payload.delta.lower())
    assert responses
    assert all(term not in " ".join(responses) for term in FORBIDDEN)
    await driver.end_session(session_id)


def test_recommendation_summary_is_derived_only_from_returned_matching_records():
    properties = [
        {"project_id": "PRJ_014", "city": "Bengaluru", "is_demo_preview": True, "verification_status": "Needs Verification", "publish_to_ai": False},
        {"project_id": "PRJ_022", "city": "Bengaluru", "is_demo_preview": True, "verification_status": "Needs Verification", "publish_to_ai": False},
        {"project_id": "PRJ_034", "city": "Bengaluru", "is_demo_preview": True, "verification_status": "Needs Verification", "publish_to_ai": False},
    ]
    summary = VoiceSessionOrchestrator._recommendation_summary(
        properties, {"city": "Bangalore", "property_type": "commercial"}, "en-US"
    )
    assert summary == (
        "I found 3 matching unverified preview commercial listings in Bengaluru. "
        "You can see them below. Which one would you like to explore?"
    )
    for name in ("Phoenix", "Prestige", "Embassy"):
        assert name not in summary


@pytest.mark.asyncio
async def test_duplicate_tool_use_id_is_not_dispatched_twice(monkeypatch):
    from app.schemas.agent_tools import AgentToolResponse
    from app.services.voice.base import ToolUseRequestPayload, VoiceServerEvent
    import app.services.voice.orchestrator as orchestrator_module

    session_id = "duplicate_tool_use"
    driver = MockVoiceDriver()
    await driver.start_session(session_id, "offline test", [], customer_name=None)
    queue = driver._session_queues[session_id]
    while not queue.empty():
        queue.get_nowait()

    request = VoiceServerEvent(
        event_type=VoiceEventType.TOOL_USE_REQUEST,
        session_id=session_id,
        tool_request_payload=ToolUseRequestPayload(
            tool_name="calculate_lead_priority", tool_use_id="same-use-id", arguments={}
        ),
    )
    await queue.put(request)
    await queue.put(request)
    await queue.put(VoiceServerEvent(event_type=VoiceEventType.SESSION_ENDED, session_id=session_id))

    calls = []
    def dispatch(*args, **kwargs):
        calls.append(kwargs.get("tool_name"))
        return AgentToolResponse(tool_name="calculate_lead_priority", success=True, data={"priority": "low"})
    monkeypatch.setattr(orchestrator_module, "dispatch_agent_tool", dispatch)

    sent_text = []
    async def send_text(text):
        sent_text.append(text)
    async def send_bytes(_data):
        return None

    orchestrator = VoiceSessionOrchestrator(
        session_id=session_id, driver=driver, db=None, user_role="local_tester"
    )
    orchestrator.is_active = True
    await orchestrator.run_pipeline(send_text, send_bytes)

    assert calls == ["calculate_lead_priority"]
    assert sum('"type": "tool_call_complete"' in frame for frame in sent_text) == 1
