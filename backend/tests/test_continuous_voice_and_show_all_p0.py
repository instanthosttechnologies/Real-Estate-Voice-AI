"""P0 Continuous Voice Session, Stream Renewal Recovery, Show-All Pagination & Residential Property 15 Tests."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.config import settings
from app.schemas.agent_tools import SearchPropertiesToolInput, ShowPropertyImagesToolInput
from app.services.agent.tools import tool_search_properties, tool_show_property_images
from app.services.real_estate.conversation_engine import extract_multi_attribute_requirements
from app.services.real_estate.demo_dataset import DemoDatasetService
from app.services.voice.base import VoiceEventType, VoiceServerEvent
from app.services.voice.booking_confirmation import BookingConfirmationGate
from app.services.voice.mock_driver import MockVoiceDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.session_state import SessionState


EXCEL_PATH = str(Path(__file__).resolve().parents[2] / "BrainMagic_RealEstate_Updated.xlsx")


@pytest.mark.asyncio
@pytest.mark.parametrize("minutes,expected_renewals", [(10, 2), (20, 4), (30, 5), (60, 10)])
async def test_simulated_long_duration_continuous_sessions_and_renewals(minutes, expected_renewals):
    """Simulate 10, 20, 30, and 60-minute conversations across consecutive 6-min renewals."""
    assert settings.VOICE_SESSION_MAX_DURATION_SECONDS == 0
    assert settings.MAX_STREAM_RENEWALS >= 10

    driver = MockVoiceDriver()
    sess_id = f"sim-{minutes}m"
    await driver.start_session(
        session_id=sess_id,
        prompt_preamble="System",
        tools=[],
        max_duration=None,
    )
    state = SessionState(session_id=sess_id)
    extract_multi_attribute_requirements("I want a 2 or 3 BHK apartment in Bangalore under 1 crore near school.", state)
    ds = DemoDatasetService(EXCEL_PATH)
    state.set_selected_property(ds.get_property_details("BM-0006"))
    gate = BookingConfirmationGate()
    gate.prepare(
        {
            "property_id": "BM-0006",
            "property_name": "Residential Property 6",
            "visit_date": "2026-12-12",
            "visit_time": "11:00 AM - 12:00 PM",
        },
        "turn-1",
    )

    sim_clock = datetime.now(timezone.utc)
    for idx in range(1, expected_renewals + 1):
        sim_clock += timedelta(minutes=6)
        ok = await driver.renew_stream(sess_id, updated_preamble=f"Continuation #{idx} at {sim_clock.isoformat()}")
        assert ok is True

    # Logical conversation state and pending booking gate survive every renewal
    assert driver._session_renewals[sess_id] == expected_renewals
    assert state.requirements.preferred_city == "Bengaluru"
    assert state.requirements.allowed_bhks == [2, 3]
    assert int(state.requirements.budget_max) == 10_000_000
    assert state.selected_property["project_id"] == "BM-0006"
    assert gate.state == "AWAITING_CONFIRMATION"

    await driver.end_session(sess_id)


@pytest.mark.asyncio
async def test_recoverable_model_stream_error_triggers_bounded_renewal_not_disconnect():
    """Reproduce customer_session_1796898800264 ModelStreamErrorException and verify automatic recovery."""
    driver = MagicMock()
    driver.renew_stream = AsyncMock(return_value=True)
    driver.end_session = AsyncMock()
    driver.release_session = MagicMock()

    orch = VoiceSessionOrchestrator(session_id="rec-test", driver=driver, db=None)
    orch.is_active = True
    orch.session_state.requirements.preferred_city = "Bengaluru"
    orch.session_state.requirements.desired_nearby_facilities = ["Hospital"]

    events = [
        VoiceServerEvent(
            event_type=VoiceEventType.ERROR,
            session_id="rec-test",
            data={
                "error_type": "modelStreamErrorException",
                "message": "The system encountered an unexpected error during processing. Try your request again.",
            },
        ),
        VoiceServerEvent(event_type=VoiceEventType.SESSION_ENDED, session_id="rec-test", data={}),
    ]

    async def _receive(_sid: str):
        for e in events:
            yield e

    driver.receive_events = _receive
    sent = []

    async def _send(msg: str):
        sent.append(msg)

    async def _send_bytes(b: bytes):
        pass

    await orch.run_pipeline(_send, _send_bytes)

    driver.renew_stream.assert_awaited_once()
    assert orch._stream_recovery_attempts == 1
    assert any('"session_notice"' in m for m in sent)
    assert not any('"type": "error"' in m for m in sent)
    assert orch.session_state.requirements.preferred_city == "Bengaluru"
    assert orch.session_state.requirements.desired_nearby_facilities == ["Hospital"]


def test_show_all_pagination_preserves_active_filters_and_excludes_over_budget():
    state = SessionState(session_id="p0-show-all")
    extract_multi_attribute_requirements(
        "Show me two or three BHK apartments in Bangalore within one crore near a school.",
        state,
    )
    extract_multi_attribute_requirements("Show me all matching properties.", state)
    req = state.requirements
    assert req.preferred_city == "Bengaluru"
    assert req.property_type == "Apartment"
    assert req.allowed_bhks == [2, 3]
    assert int(req.budget_max) == 10_000_000
    assert req.desired_nearby_facilities == ["School"]

    res = tool_search_properties(
        None,
        SearchPropertiesToolInput(
            city=req.preferred_city,
            property_type=req.property_type,
            allowed_bhks=req.allowed_bhks,
            max_budget=int(req.budget_max),
            nearby_facilities=req.desired_nearby_facilities,
            show_all=True,
            limit=50,
        ),
    )
    pids = {p["project_id"] for p in res.data["properties"]}
    assert pids == {"BM-0006", "BM-0022", "BM-0038", "BM-0054", "BM-0070", "BM-0086"}
    assert not {"BM-0045", "BM-0100", "BM-0125"} & pids


def test_harbor_meadows_price_and_front_elevation_category_precision():
    ds = DemoDatasetService(EXCEL_PATH)
    det = ds.get_property_details("BM-0015")
    assert det["project_name"] == "Residential Property 15"
    assert DemoDatasetService._format_inr_spoken(11_650_000) == "₹1.165 crore"

    img_res = tool_show_property_images(
        None,
        ShowPropertyImagesToolInput(project_id="BM-0015", image_filter="front_elevation"),
    )
    imgs = img_res.data["images"]
    assert len(imgs) == 1
    assert imgs[0]["category"] == "front_elevation"
    assert imgs[0]["url"] == ds.projects["BM-0015"]["Front_Elevation_URL"]
