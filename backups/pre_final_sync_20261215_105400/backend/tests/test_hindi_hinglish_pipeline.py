import json
import uuid

import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.models.appointment import Appointment
from app.services.agent.tools import tool_book_site_visit
from app.schemas.agent_tools import BookSiteVisitToolInput
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.real_estate.requirements import extract_requirements_from_text
from app.services.real_estate.utterance import (
    detect_explicit_language_switch,
    extract_property_ordinal,
    is_show_all_request,
)
from app.services.voice.base import AudioFormat, TranscriptDeltaPayload, VoiceEventType, VoiceServerEvent, ToolUseRequestPayload
from app.services.voice.mock_driver import MockVoiceDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator


def _hi(text: str) -> str:
    return text.encode("ascii").decode("unicode_escape")


def test_hindi_search_budget_bhk_and_show_all_intents():
    residential = extract_requirements_from_text(_hi("\\u092e\\u0941\\u091d\\u0947 \\u091a\\u0947\\u0928\\u094d\\u0928\\u0908 \\u092e\\u0947\\u0902 \\u0918\\u0930 \\u091a\\u093e\\u0939\\u093f\\u090f"))
    assert residential.preferred_city == "Chennai"
    assert residential.property_type == "residential"

    commercial_text = _hi("\\u092e\\u0941\\u091d\\u0947 \\u091a\\u0947\\u0928\\u094d\\u0928\\u0908 \\u092e\\u0947\\u0902 \\u0915\\u092e\\u0930\\u094d\\u0936\\u093f\\u092f\\u0932 \\u092a\\u094d\\u0930\\u0949\\u092a\\u0930\\u094d\\u091f\\u0940 \\u0926\\u093f\\u0916\\u093e\\u0907\\u090f")
    commercial = extract_requirements_from_text(commercial_text)
    assert (commercial.preferred_city, commercial.property_type) == ("Chennai", "commercial")

    budget = extract_requirements_from_text(_hi("\\u092e\\u0947\\u0930\\u093e \\u092c\\u091c\\u091f \\u090f\\u0915 \\u0915\\u0930\\u094b\\u0921\\u093c \\u0930\\u0941\\u092a\\u092f\\u0947 \\u0939\\u0948"))
    assert budget.budget_max == 10_000_000
    assert budget.currency == "INR"

    bhk = extract_requirements_from_text(_hi("\\u092e\\u0941\\u091d\\u0947 \\u0924\\u0940\\u0928 \\u092c\\u0947\\u0921\\u0930\\u0942\\u092e \\u0935\\u093e\\u0932\\u093e \\u092b\\u094d\\u0932\\u0948\\u091f \\u091a\\u093e\\u0939\\u093f\\u090f"))
    assert (bhk.property_type, bhk.configuration_type) == ("apartment", "3BHK")

    all_text = _hi("\\u091a\\u0947\\u0928\\u094d\\u0928\\u0908 \\u092e\\u0947\\u0902 \\u0938\\u092d\\u0940 \\u0915\\u092e\\u0930\\u094d\\u0936\\u093f\\u092f\\u0932 \\u092a\\u094d\\u0930\\u0949\\u092a\\u0930\\u094d\\u091f\\u0940 \\u0926\\u093f\\u0916\\u093e\\u0907\\u090f")
    assert is_show_all_request(all_text)
    assert extract_requirements_from_text(all_text).property_type == "commercial"

    hinglish_city_category = extract_requirements_from_text("Chennai mein commercial property dikhao")
    assert (hinglish_city_category.preferred_city, hinglish_city_category.property_type) == ("Chennai", "commercial")
    hinglish_budget = extract_requirements_from_text("Mera budget 80 lakh hai")
    assert hinglish_budget.budget_max == 8_000_000
    hinglish_bhk = extract_requirements_from_text("Mujhe 3 BHK chahiye")
    assert hinglish_bhk.configuration_type == "3BHK"


def test_ordinal_and_explicit_language_switch_detection():
    assert extract_property_ordinal("Show the first property") == 1
    assert extract_property_ordinal("Show the second property") == 2
    assert extract_property_ordinal("Show the third property") == 3
    assert extract_property_ordinal(_hi("\\u0926\\u0942\\u0938\\u0930\\u0940 \\u092a\\u094d\\u0930\\u0949\\u092a\\u0930\\u094d\\u091f\\u0940 \\u0915\\u0947 \\u092c\\u093e\\u0930\\u0947 \\u092e\\u0947\\u0902 \\u092c\\u0924\\u093e\\u0907\\u090f")) == 2
    assert extract_property_ordinal("Second property ke photos dikhao") == 2
    assert detect_explicit_language_switch(_hi("\\u0905\\u092c \\u0939\\u093f\\u0902\\u0926\\u0940 \\u092e\\u0947\\u0902 \\u092c\\u093e\\u0924 \\u0915\\u0940\\u091c\\u093f\\u090f")) == "hi-IN"
    assert detect_explicit_language_switch("Ab English mein explain karo") == "en-US"
    assert detect_explicit_language_switch("Please speak in English") == "en-US"
    assert detect_explicit_language_switch('The note says "speak in English"') is None


@pytest.mark.asyncio
async def test_mock_driver_selects_second_canonical_project_for_details_and_photos():
    driver = MockVoiceDriver(enable_synthetic_tones=False)
    session = f"selection-{uuid.uuid4().hex}"
    await driver.start_session(session, "test", [], language="en-US")
    props = [{"project_id": f"PRJ_{i:03}", "project_name": f"Project {i}"} for i in range(1, 4)]
    driver._last_searched_properties[session] = props

    cases = (
        ("Show the first property", "get_property_details", "PRJ_001"),
        ("Show the second property", "get_property_details", "PRJ_002"),
        ("Show the third property", "get_property_details", "PRJ_003"),
        ("Second property ke photos dikhao", "show_property_images", "PRJ_002"),
    )
    for utterance, expected_tool, expected_project_id in cases:
        await driver.send_text_input(session, utterance)
        events = []
        while not driver._session_queues[session].empty():
            events.append(await driver._session_queues[session].get())
        requests = [event.tool_request_payload for event in events if event.event_type == VoiceEventType.TOOL_USE_REQUEST]
        assert requests[-1].tool_name == expected_tool
        assert requests[-1].arguments.get("unit_id", requests[-1].arguments.get("project_id")) == expected_project_id


@pytest.mark.asyncio
async def test_mock_driver_routes_hindi_search_and_show_all_through_shared_parser():
    driver = MockVoiceDriver(enable_synthetic_tones=False)
    session = f"search-{uuid.uuid4().hex}"
    await driver.start_session(session, "test", [], language="hi-IN")

    cases = [
        (_hi("\\u092e\\u0941\\u091d\\u0947 \\u091a\\u0947\\u0928\\u094d\\u0928\\u0908 \\u092e\\u0947\\u0902 \\u0915\\u092e\\u0930\\u094d\\u0936\\u093f\\u092f\\u0932 \\u092a\\u094d\\u0930\\u0949\\u092a\\u0930\\u094d\\u091f\\u0940 \\u0926\\u093f\\u0916\\u093e\\u0907\\u090f"), "commercial", False),
        (_hi("\\u091a\\u0947\\u0928\\u094d\\u0928\\u0908 \\u092e\\u0947\\u0902 \\u0938\\u092d\\u0940 \\u0915\\u092e\\u0930\\u094d\\u0936\\u093f\\u092f\\u0932 \\u092a\\u094d\\u0930\\u0949\\u092a\\u0930\\u094d\\u091f\\u0940 \\u0926\\u093f\\u0916\\u093e\\u0907\\u090f"), "commercial", True),
    ]
    for utterance, expected_type, show_all in cases:
        await driver.send_text_input(session, utterance)
        events = []
        while not driver._session_queues[session].empty():
            events.append(await driver._session_queues[session].get())
        requests = [event.tool_request_payload for event in events if event.event_type == VoiceEventType.TOOL_USE_REQUEST]
        request = requests[-1]
        assert request.tool_name == "search_properties"
        assert request.arguments["city"] == "Chennai"
        assert request.arguments["property_type"] == expected_type
        assert request.arguments["show_all"] is show_all
        assert request.arguments["limit"] == (100 if show_all else 3)


@pytest.mark.asyncio
async def test_audio_transcript_language_switch_updates_session_and_emits_control_event():
    driver = MockVoiceDriver(enable_synthetic_tones=False)
    session = f"language-{uuid.uuid4().hex}"
    await driver.start_session(session, "test", [], language="en-US")
    orch = VoiceSessionOrchestrator(session_id=session, driver=driver, db=None, language="en-US")
    orch.is_active = True
    queue = driver._session_queues[session]
    queue.put_nowait(VoiceServerEvent(
        event_type=VoiceEventType.TRANSCRIPT_DELTA,
        session_id=session,
        transcript_payload=TranscriptDeltaPayload(role="user", delta=_hi("\\u0905\\u092c \\u0939\\u093f\\u0902\\u0926\\u0940 \\u092e\\u0947\\u0902 \\u092c\\u093e\\u0924 \\u0915\\u0940\\u091c\\u093f\\u090f"), is_final=True),
    ))
    queue.put_nowait(VoiceServerEvent(
        event_type=VoiceEventType.TRANSCRIPT_DELTA,
        session_id=session,
        transcript_payload=TranscriptDeltaPayload(role="user", delta="Ab English mein explain karo", is_final=True),
    ))
    queue.put_nowait(VoiceServerEvent(event_type=VoiceEventType.SESSION_COMPLETED, session_id=session))
    sent = []

    async def send_text(value):
        sent.append(json.loads(value))

    async def send_bytes(_value):
        return None

    await orch.run_pipeline(send_text, send_bytes)
    assert orch.language == "en-US"
    assert orch.session_state.language == "en-US"


def test_publication_policy_excludes_unverified_inventory_by_default():
    svc = DemoDatasetService.get_instance()
    assert len(svc.projects) == 200
    assert all(svc._is_publishable_project(proj) for proj in svc.projects.values())
    assert svc._development_preview_enabled() is False


def test_booking_dry_run_is_explicit_and_does_not_write_sqlite(monkeypatch):
    svc = DemoDatasetService.get_instance()
    project = next(project for project in svc.projects.values() if svc._is_publishable_project(project))
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "DRY_RUN_TEST_MODE", True)

    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        response = tool_book_site_visit(db, BookSiteVisitToolInput(
            project_id=project["Project_ID"], visit_date="2030-01-02", visit_time="02:00 PM"
        ))
        assert response.success is True
        assert response.data["simulated"] is True
        assert response.data["saved"] is False
        assert response.data["booking_confirmed"] is False
        assert db.scalar(select(func.count()).select_from(Appointment)) == 0


def test_unverified_schedule_never_confirms_or_persists_booking(monkeypatch):
    svc = DemoDatasetService.get_instance()
    project = next(project for project in svc.projects.values() if svc._is_publishable_project(project))
    monkeypatch.setattr(settings, "DEMO_DATASET_MODE", True)
    monkeypatch.setattr(settings, "DRY_RUN_TEST_MODE", False)

    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        response = tool_book_site_visit(db, BookSiteVisitToolInput(
            project_id="NONEXISTENT-999", visit_date="2030-01-03", visit_time="02:00 PM"
        ))
        assert response.success is False
        assert db.scalar(select(func.count()).select_from(Appointment)) == 0
