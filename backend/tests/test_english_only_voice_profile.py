import asyncio

from app.services.voice.orchestrator import VoiceSessionOrchestrator


class _Driver:
    provider_name = "mock"
    model_id = "test"

    def __init__(self):
        self.text_inputs = []
        self.languages = []

    async def send_text_input(self, _session_id, text):
        self.text_inputs.append(text)

    async def set_language(self, _session_id, language, voice_id):
        self.languages.append((language, voice_id))


def test_active_customer_profile_ignores_multilingual_client_switches():
    driver = _Driver()
    events = []

    async def capture_event(payload):
        events.append(payload)

    orchestrator = VoiceSessionOrchestrator(
        session_id="english-only-test",
        driver=driver,
        db=None,
        language="hi-IN",
        voice_id="kiara",
        english_only=True,
    )
    orchestrator.language_event_callback = capture_event
    assert orchestrator.language == "en-US"
    assert orchestrator.voice_id != "kiara"

    async def exercise():
        accepted = await orchestrator.set_language("hi-IN", "kiara")
        assert accepted is False
        orchestrator.is_active = True
        await orchestrator.handle_incoming_text("Please speak in Hindi")

    asyncio.run(exercise())

    assert orchestrator.language == "en-US"
    assert orchestrator.voice_id != "kiara"
    assert driver.text_inputs == ["Please speak in Hindi"]
    # V4 refuses the switch before touching the underlying driver and emits a rejection event.
    assert driver.languages == []
    import json
    event = json.loads(events[0]) if isinstance(events[0], str) else events[0]
    assert event.get("type") == "language_change_rejected"
    assert event.get("language") == "en-US"
    assert "English-only mode" in orchestrator._build_system_preamble()
