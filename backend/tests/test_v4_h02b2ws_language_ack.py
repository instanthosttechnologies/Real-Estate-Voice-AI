import asyncio
import json
from unittest.mock import AsyncMock
import pytest

from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.mock_driver import MockVoiceDriver


@pytest.mark.asyncio
async def test_language_acknowledges_explicit_request_id():
    driver = MockVoiceDriver()
    driver.set_language = AsyncMock()

    orch = VoiceSessionOrchestrator(
        "h02b2ws",
        driver,
        None,
        language="en-US",
        english_only=False,
    )

    orch.is_active = True
    orch.language_event_callback = AsyncMock()

    await asyncio.gather(
        orch.set_language(
            "hi-IN","kiara",
            from_client_control=True,
            request_id="lang-1-1"
        ),
        orch.set_language(
            "fr-FR",
            from_client_control=True,
            request_id="lang-1-2"
        ),
    )

    events = [
        json.loads(call.args[0])
        for call in orch.language_event_callback.await_args_list
    ]

    by_id = {e["request_id"]: e for e in events}

    assert by_id["lang-1-1"]["type"] == "language_changed"
    assert by_id["lang-1-2"]["type"] == "language_change_rejected"
    assert orch.language == "hi-IN"
