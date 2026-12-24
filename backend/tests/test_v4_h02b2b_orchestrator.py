import json
from unittest.mock import AsyncMock, Mock
import pytest

from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.mock_driver import MockVoiceDriver


class FakeLiveDriver(MockVoiceDriver):
    @property
    def provider_name(self):
        return "amazon_nova_sonic"


def setup():
    driver = FakeLiveDriver()

    driver.switch_language = AsyncMock(return_value=True)

    driver.language_switch_requires_reconnect = Mock(
        return_value=False
    )

    orch = VoiceSessionOrchestrator(
        "h02b2b",
        driver,
        None,
        language="en-US",
        english_only=False,
    )

    orch.is_active = True
    orch.allow_language_switch = True
    orch.language_event_callback = AsyncMock()

    orch.session_state.requirements.preferred_city = "Chennai"

    return orch, driver


@pytest.mark.asyncio
async def test_live_switch_default_disabled_and_explicit_only():
    orch, driver = setup()

    assert not await orch.set_language(
        "hi-IN", from_client_control=True
    )

    orch._live_language_switch_enabled = True

    assert not await orch.set_language("hi-IN")

    driver.switch_language.assert_not_awaited()


@pytest.mark.asyncio
async def test_live_switch_context_and_successful_commit():
    orch, driver = setup()

    orch._live_language_switch_enabled = True
    state = orch.session_state

    assert await orch.set_language(
        "hi-IN", "kiara",
        from_client_control=True,
    )

    args = driver.switch_language.await_args.args

    assert args[1:3] == ("hi-IN", "kiara")
    assert "Chennai" in args[3]
    assert "STREAM CONTINUATION CONTEXT" in args[3]
    assert "हिंदी" in args[3]

    assert orch.language == state.language == "hi-IN"
    assert state.requirements.preferred_city == "Chennai"

    event = json.loads(
        orch.language_event_callback.await_args.args[0]
    )

    assert event["type"] == "language_changed"


@pytest.mark.asyncio
async def test_live_switch_rejects_busy_booking_and_provider_event():
    orch, driver = setup()

    orch._live_language_switch_enabled = True
    orch._booking_otp = object()

    assert not await orch.set_language(
        "hi-IN", from_client_control=True
    )

    orch._booking_otp = None
    orch._provider_event_in_progress = True

    assert not await orch.set_language(
        "hi-IN", from_client_control=True
    )

    orch._provider_event_in_progress = False
    orch._pending_user_turn_id = "turn"

    assert not await orch.set_language(
        "hi-IN", from_client_control=True
    )

    driver.switch_language.assert_not_awaited()


@pytest.mark.asyncio
async def test_live_switch_failure_never_commits_language():
    orch, driver = setup()

    orch._live_language_switch_enabled = True
    driver.switch_language.return_value = False

    assert not await orch.set_language(
        "hi-IN", from_client_control=True
    )

    assert orch.language == orch.session_state.language == "en-US"
    assert orch.is_active

    driver.language_switch_requires_reconnect.return_value = True

    assert not await orch.set_language(
        "hi-IN", from_client_control=True
    )

    assert not orch.is_active
    assert orch.language == "en-US"

    event = json.loads(
        orch.language_event_callback.await_args.args[0]
    )

    assert event["type"] == "language_change_rejected"
