import pytest
from datetime import date, datetime, timezone
from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.models.offer import PropertyOffer
from app.schemas.agent_tools import GetPropertyOffersToolInput
from app.services.real_estate.offer_service import OfferService
from app.services.agent.tools import tool_get_property_offers
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.voice.mock_driver import MockVoiceDriver


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_offer_service_active_verification(db_session: Session):
    """Verifies that active offers are retrieved for PRJ_029, and never fabricated for others."""
    # Positive case: PRJ_029 Godrej Aristocrat
    offers = OfferService.get_active_offers_for_project(db_session, "PRJ_029")
    assert len(offers) >= 1
    first_offer = offers[0]
    assert first_offer["project_id"] == "PRJ_029"
    assert "Godrej Aristocrat" in first_offer["property_name"]
    assert first_offer["is_active"] is True

    # Negative case: non-existent project returns strictly empty list (no fabricated offers)
    no_offers = OfferService.get_active_offers_for_project(db_session, "PRJ_99999_NON_EXISTENT")
    assert len(no_offers) == 0


def test_tool_get_property_offers_dispatch(db_session: Session):
    """Verifies tool_get_property_offers returns structured responses and exact anti-hallucination guidance."""
    # 1. Existing verified offer
    input_args = GetPropertyOffersToolInput(project_identifier="PRJ_029")
    resp = tool_get_property_offers(db_session, input_args)
    assert resp.success is True
    assert resp.data["has_offers"] is True
    assert "confirmed developer offer" in resp.data["voice_grounding"].lower()
    assert "terms and conditions apply" in resp.data["voice_grounding"].lower()

    # 2. Project without active offer
    input_no_offer = GetPropertyOffersToolInput(project_identifier="PRJ_001")
    resp_no_offer = tool_get_property_offers(db_session, input_no_offer)
    assert resp_no_offer.success is True
    assert resp_no_offer.data["has_offers"] is False
    assert resp_no_offer.data["voice_grounding"] == "I don't have a confirmed offer for this property right now."


def test_agent_dispatcher_registers_get_property_offers(db_session: Session):
    """Verifies dispatcher routing for get_property_offers."""
    result = dispatch_agent_tool(
        db=db_session,
        tool_name="get_property_offers",
        raw_arguments={"project_identifier": "PRJ_029"}
    )
    assert result.success is True
    assert result.data["has_offers"] is True


@pytest.mark.asyncio
async def test_mock_driver_offer_intent_english():
    """Verifies MockVoiceDriver triggers get_property_offers on customer question in English."""
    driver = MockVoiceDriver()
    session_id = "test_offer_sess_en"
    await driver.start_session(session_id, prompt_preamble="Assistant", tools=[], language="en-US")

    # Clear initial greeting events
    queue = driver._session_queues[session_id]
    while not queue.empty():
        queue.get_nowait()

    # Ask about offers
    await driver.send_text_input(session_id, "Are there any offers for this property?")

    events = []
    while not queue.empty():
        events.append(queue.get_nowait())

    tool_reqs = [e for e in events if e.event_type.value == "tool_use_request"]
    assert len(tool_reqs) >= 1
    assert tool_reqs[0].tool_request_payload.tool_name == "get_property_offers"


@pytest.mark.asyncio
async def test_mock_driver_offer_intent_hindi():
    """Verifies MockVoiceDriver triggers get_property_offers on customer question in Hindi."""
    driver = MockVoiceDriver()
    session_id = "test_offer_sess_hi"
    await driver.start_session(session_id, prompt_preamble="Assistant", tools=[], language="hi-IN")

    queue = driver._session_queues[session_id]
    while not queue.empty():
        queue.get_nowait()

    # Ask in Hindi
    await driver.send_text_input(session_id, "क्या इस प्रॉपर्टी पर कोई ऑफर या छूट है?")

    events = []
    while not queue.empty():
        events.append(queue.get_nowait())

    tool_reqs = [e for e in events if e.event_type.value == "tool_use_request"]
    assert len(tool_reqs) >= 1
    assert tool_reqs[0].tool_request_payload.tool_name == "get_property_offers"


@pytest.mark.asyncio
async def test_mock_driver_tool_result_without_offers():
    """Verifies mock driver strictly responds with 'I don't have a confirmed offer...' when no offers exist."""
    driver = MockVoiceDriver()
    session_id = "test_offer_res_none"
    await driver.start_session(session_id, prompt_preamble="Assistant", tools=[], language="en-US")

    queue = driver._session_queues[session_id]
    while not queue.empty():
        queue.get_nowait()

    await driver.send_tool_result(
        session_id=session_id,
        tool_use_id="call_123",
        result={
            "tool_name": "get_property_offers",
            "data": {"has_offers": False, "offers": []}
        }
    )

    events = []
    while not queue.empty():
        events.append(queue.get_nowait())

    transcripts = [e for e in events if e.event_type.value == "transcript_delta" and e.transcript_payload.role == "assistant"]
    assert len(transcripts) >= 1
    assert transcripts[0].transcript_payload.delta == "I don't have a confirmed offer for this property right now."
