import json
from unittest.mock import AsyncMock
import pytest
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.mock_driver import MockVoiceDriver

@pytest.mark.asyncio
async def test_language_roundtrip_and_guards():
    driver = MockVoiceDriver()
    driver.set_language = AsyncMock()

    orch = VoiceSessionOrchestrator(
        "h02a", driver, None,
        language="en-US",
        english_only=False
    )
    orch.language_event_callback = AsyncMock()

    state = orch.session_state
    state.requirements.preferred_city = "Chennai"

    assert await orch.set_language("hi-IN", "kiara")
    assert orch.language == state.language == "hi-IN"

    assert await orch.set_language("en-IN", "matthew")
    assert orch.language == state.language == "en-US"

    assert state.requirements.preferred_city == "Chennai"
    assert not await orch.set_language("fr-FR")
    assert not await orch.set_language("hi-IN", "matthew")

    orch._booking_otp = object()
    assert not await orch.set_language("hi-IN")
    assert orch.language == "en-US"

    result = json.loads(
        orch.language_event_callback.await_args.args[0]
    )
    assert result["type"] == "language_change_rejected"
