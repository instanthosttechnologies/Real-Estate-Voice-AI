import json
import pytest

from app.services.voice.bedrock_streaming import BedrockNovaSonicParser
from app.services.voice.base import VoiceEventType, TranscriptDeltaPayload, VoiceServerEvent
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.mock_driver import MockVoiceDriver


def test_bedrock_parser_attributes_user_role_from_content_start():
    """When Nova Sonic omits role on textOutput, parse_event resolves it from contentStart content_roles."""
    content_roles = {}
    start_evt = {
        "event": {
            "contentStart": {
                "contentName": "user_audio_text_1",
                "role": "USER",
            }
        }
    }
    assert BedrockNovaSonicParser.parse_event(start_evt, "s1", content_roles) is None
    assert content_roles["user_audio_text_1"] == "user"

    text_evt = {
        "event": {
            "textOutput": {
                "contentName": "user_audio_text_1",
                "content": "Show me 3BHK properties in Bangalore.",
            }
        }
    }
    parsed = BedrockNovaSonicParser.parse_event(text_evt, "s1", content_roles)
    assert parsed is not None
    assert parsed.event_type == VoiceEventType.TRANSCRIPT_DELTA
    assert parsed.transcript_payload.role == "user"
    assert parsed.transcript_payload.delta == "Show me 3BHK properties in Bangalore."
    assert parsed.transcript_payload.is_final is False

    end_evt = {
        "event": {
            "contentEnd": {
                "contentName": "user_audio_text_1",
            }
        }
    }
    parsed_end = BedrockNovaSonicParser.parse_event(end_evt, "s1", content_roles)
    assert parsed_end is not None
    assert parsed_end.transcript_payload.role == "user"
    assert parsed_end.transcript_payload.is_final is True


def test_bedrock_parser_attributes_assistant_role():
    """Assistant textOutput and contentEnd emit assistant TRANSCRIPT_DELTA events."""
    content_roles = {}
    start_evt = {
        "event": {
            "contentStart": {
                "contentName": "asst_text_1",
                "role": "ASSISTANT",
            }
        }
    }
    BedrockNovaSonicParser.parse_event(start_evt, "s1", content_roles)

    text_evt = {
        "event": {
            "textOutput": {
                "contentName": "asst_text_1",
                "role": "ASSISTANT",
                "content": "Sure, I found SOBHA OneWorld in Bengaluru.",
            }
        }
    }
    parsed = BedrockNovaSonicParser.parse_event(text_evt, "s1", content_roles)
    assert parsed is not None
    assert parsed.transcript_payload.role == "assistant"
    assert parsed.transcript_payload.delta == "Sure, I found SOBHA OneWorld in Bengaluru."
    assert parsed.transcript_payload.is_final is False


@pytest.mark.asyncio
async def test_orchestrator_forwards_user_and_assistant_transcripts_to_websocket():
    """Orchestrator forwards user partial/final and assistant partial/final transcripts in order."""
    driver = MockVoiceDriver()
    orch = VoiceSessionOrchestrator(
        session_id="test_tx_001",
        driver=driver,
        db=None,
        language="en-US",
    )

    sent_frames = []

    async def fake_send_text(msg: str):
        sent_frames.append(json.loads(msg))

    async def fake_send_bytes(data: bytes):
        pass

    async def fake_stream_events(sid: str):
        yield VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id=sid,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show me 3BHK", is_final=False),
        )
        yield VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id=sid,
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show me 3BHK in Bangalore.", is_final=True),
        )
        yield VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id=sid,
            transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Sure, checking Bengaluru.", is_final=True),
        )

    import asyncio
    await orch.start()
    q = driver._session_queues["test_tx_001"]
    while not q.empty():
        q.get_nowait()
    await q.put(VoiceServerEvent(
        event_type=VoiceEventType.TRANSCRIPT_DELTA,
        session_id="test_tx_001",
        transcript_payload=TranscriptDeltaPayload(role="user", delta="Show me 3BHK", is_final=False),
    ))
    await q.put(VoiceServerEvent(
        event_type=VoiceEventType.TRANSCRIPT_DELTA,
        session_id="test_tx_001",
        transcript_payload=TranscriptDeltaPayload(role="user", delta="Show me 3BHK in Bangalore.", is_final=True),
    ))
    await q.put(VoiceServerEvent(
        event_type=VoiceEventType.TRANSCRIPT_DELTA,
        session_id="test_tx_001",
        transcript_payload=TranscriptDeltaPayload(role="assistant", delta="Sure, checking Bengaluru.", is_final=True),
    ))
    task = asyncio.create_task(orch.run_pipeline(send_text=fake_send_text, send_bytes=fake_send_bytes))
    await asyncio.sleep(0.15)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    await driver.end_session("test_tx_001")

    tx_frames = [f for f in sent_frames if f.get("type") == "transcript"]
    assert len(tx_frames) == 3
    assert tx_frames[0]["role"] == "user"
    assert tx_frames[0]["is_final"] is False
    assert tx_frames[1]["role"] == "user"
    assert tx_frames[1]["is_final"] is True
    assert tx_frames[0]["turn_id"] == tx_frames[1]["turn_id"]
    assert tx_frames[2]["role"] == "assistant"
    assert tx_frames[2]["is_final"] is True
    assert tx_frames[2]["turn_id"] == tx_frames[1]["turn_id"]
