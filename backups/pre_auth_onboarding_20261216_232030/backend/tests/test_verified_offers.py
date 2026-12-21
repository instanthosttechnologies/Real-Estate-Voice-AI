import pytest
from datetime import date, datetime, timezone
from sqlalchemy.orm import Session
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from app.db.base import Base
from app.models.offer import PropertyOffer
from app.schemas.agent_tools import GetPropertyOffersToolInput
from app.services.real_estate.offer_service import OfferService
from app.services.agent.tools import tool_get_property_offers
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.voice.mock_driver import MockVoiceDriver


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    with Session(engine) as db:
        yield db
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_offer_service_active_verification(db_session: Session):
    """Verifies that inactive/unverified offers are filtered out, and active offers are returned."""
    # Inactive/Unverified case: PRJ_029 Godrej Aristocrat was marked inactive due to lack of official evidence
    inactive_offers = OfferService.get_active_offers_for_project(db_session, "PRJ_029")
    assert len(inactive_offers) == 0

    # Test fixture case: create an active verified offer temporarily
    test_offer = PropertyOffer(
        project_id="PRJ_TEST_VERIFIED",
        property_name="Verified Test Project",
        offer_title="Official Verified Developer Benefit",
        discount_type="percentage",
        discount_value=1.5,
        price_applicability="Base Selling Price (BSP)",
        complimentary_benefit="Complimentary Parking",
        valid_from=date(2026, 1, 1),
        valid_until=date(2026, 12, 31),
        eligibility_conditions="Confirmed by official developer circular DC/2026/01.",
        official_source="Developer Circular DC/2026/01",
        last_verified_at=datetime.now(timezone.utc),
        verified_by_user="admin@brainmagic.com",
        is_active=True,
    )
    db_session.add(test_offer)
    db_session.commit()

    try:
        offers = OfferService.get_active_offers_for_project(db_session, "PRJ_TEST_VERIFIED")
        assert len(offers) == 1
        assert offers[0]["project_id"] == "PRJ_TEST_VERIFIED"
        assert offers[0]["is_active"] is True
    finally:
        db_session.delete(test_offer)
        db_session.commit()

    # Negative case: non-existent project returns strictly empty list (no fabricated offers)
    no_offers = OfferService.get_active_offers_for_project(db_session, "PRJ_99999_NON_EXISTENT")
    assert len(no_offers) == 0


def test_tool_get_property_offers_dispatch(db_session: Session, monkeypatch):
    """Verifies tool_get_property_offers returns structured responses and exact anti-hallucination guidance."""
    # 1. Project without active offer (e.g. PRJ_029 or PRJ_001) returns strictly safe negative response
    input_args = GetPropertyOffersToolInput(project_identifier="PRJ_029")
    resp = tool_get_property_offers(db_session, input_args)
    assert resp.success is True
    assert resp.data["has_offers"] is False
    assert resp.data["voice_grounding"] == "I don't have a confirmed offer for this property right now."
    assert "never fabricate" in resp.anti_hallucination_guidance.lower()

    # 2. Verified active project returns confirmed offer details
    from app.core.config import settings
    from app.services.real_estate.demo_dataset import DemoDatasetService
    project = next(
        project for project in DemoDatasetService.get_instance().projects.values()
        if DemoDatasetService.get_instance()._is_publishable_project(project)
    )
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    test_offer = PropertyOffer(
        project_id=project["Project_ID"],
        property_name=project["Project_Name"],
        offer_title="Official Privilege",
        discount_type="percentage",
        discount_value=2.0,
        price_applicability="Base Selling Price (BSP)",
        valid_from=date(2026, 1, 1),
        valid_until=date(2026, 12, 31),
        eligibility_conditions="Official terms apply.",
        official_source="Official Developer Bulletin",
        last_verified_at=datetime.now(timezone.utc),
        is_active=True,
    )
    db_session.add(test_offer)
    db_session.commit()

    try:
        input_active = GetPropertyOffersToolInput(project_identifier=project["Project_ID"])
        resp_active = tool_get_property_offers(db_session, input_active)
        assert resp_active.success is True
        assert resp_active.data["has_offers"] is True
        assert "confirmed developer offer" in resp_active.data["voice_grounding"].lower()
    finally:
        db_session.delete(test_offer)
        db_session.commit()


def test_agent_dispatcher_registers_get_property_offers(db_session: Session):
    """Verifies dispatcher routing for get_property_offers."""
    result = dispatch_agent_tool(
        db=db_session,
        tool_name="get_property_offers",
        raw_arguments={"project_identifier": "PRJ_029"}
    )
    assert result.success is True
    # Since PRJ_029 is unverified/inactive, has_offers is False
    assert result.data["has_offers"] is False
    assert result.data["voice_grounding"] == "I don't have a confirmed offer for this property right now."


@pytest.mark.asyncio
async def test_mock_driver_offer_intent_english():
    """Verifies MockVoiceDriver triggers get_property_offers on customer question in English."""
    driver = MockVoiceDriver()
    session_id = "test_offer_sess_en"
    await driver.start_session(session_id, prompt_preamble="Assistant", tools=[], language="en-US")
    driver._selected_properties[session_id] = {"project_id": "PRJ_005", "project_name": "ONE Midtown"}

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
    assert tool_reqs[0].tool_request_payload.arguments["project_identifier"] == "PRJ_005"


@pytest.mark.asyncio
async def test_mock_driver_offer_intent_hindi():
    """Verifies MockVoiceDriver triggers get_property_offers on customer question in Hindi."""
    driver = MockVoiceDriver()
    session_id = "test_offer_sess_hi"
    await driver.start_session(session_id, prompt_preamble="Assistant", tools=[], language="hi-IN")
    driver._selected_properties[session_id] = {"project_id": "PRJ_005", "project_name": "ONE Midtown"}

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
    assert tool_reqs[0].tool_request_payload.arguments["project_identifier"] == "PRJ_005"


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
