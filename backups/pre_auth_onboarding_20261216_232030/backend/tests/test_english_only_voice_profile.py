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
    orchestrator = VoiceSessionOrchestrator(
        session_id="english-only-test",
        driver=driver,
        db=None,
        language="hi-IN",
        voice_id="kiara",
        english_only=True,
    )
    assert orchestrator.language == "en-US"
    assert orchestrator.voice_id != "kiara"

    async def exercise():
        await orchestrator.set_language("hi-IN", "kiara")
        orchestrator.is_active = True
        await orchestrator.handle_incoming_text("Please speak in Hindi")

    asyncio.run(exercise())

    assert orchestrator.language == "en-US"
    assert driver.text_inputs == ["Please speak in Hindi"]
    assert driver.languages == [("en-US", orchestrator.voice_id)]
    assert "English-only mode" in orchestrator._build_system_preamble()
