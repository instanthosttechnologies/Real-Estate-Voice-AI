import asyncio
import base64
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.voice.base import (
    AudioFormat,
    AudioOutputPayload,
    TranscriptDeltaPayload,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.nova_sonic_driver import AmazonNovaSonicDriver
from app.services.voice.orchestrator import VoiceSessionOrchestrator


class _FakeConn:
    def __init__(self, events=None, gate: asyncio.Event | None = None, hold_open: asyncio.Event | None = None):
        self.sent = []
        self.closed = False
        self._events = list(events or [])
        self._gate = gate
        self._hold_open = hold_open

    async def send_event(self, evt):
        self.sent.append(evt)

    async def receive_events(self):
        if self._gate is not None:
            await self._gate.wait()
        for ev in self._events:
            yield ev
        if self._hold_open is not None:
            await self._hold_open.wait()

    async def close(self):
        self.closed = True
        if self._hold_open is not None:
            self._hold_open.set()


class _FakeTransport:
    def __init__(self, conns):
        self._conns = list(conns)
        self.opened = 0

    async def open_stream(self, model_id, region, session_id):
        conn = self._conns[self.opened]
        self.opened += 1
        return conn


@pytest.mark.asyncio
async def test_renew_stream_restores_streaming_phase_and_audio_forwarding():
    """After a transient stream error and renew_stream, lifecycle_phase must return to streaming so mic audio flows."""
    err_event = {
        "event": {
            "modelStreamErrorException": {
                "message": "Failed to read from stream.",
            }
        }
    }
    gate = asyncio.Event()
    conn1 = _FakeConn(events=[err_event], gate=gate)
    conn2 = _FakeConn(events=[])
    transport = _FakeTransport([conn1, conn2])
    driver = AmazonNovaSonicDriver(transport=transport)

    await driver.start_session(
        session_id="cont-sess-1",
        prompt_preamble="Base preamble",
        tools=[],
        audio_format=AudioFormat.PCM_24KHZ_16BIT_MONO,
    )
    gate.set()
    # Wait for conn1 listener to process err_event
    await asyncio.sleep(0.05)

    assert driver._active_sessions["cont-sess-1"]["lifecycle_phase"] == "error"
    assert "cont-sess-1" not in driver._active_live_session_ids

    renewed = await driver.renew_stream("cont-sess-1", updated_preamble="Continuation preamble")
    assert renewed is True
    assert driver._active_sessions["cont-sess-1"]["lifecycle_phase"] == "streaming"
    assert "cont-sess-1" in driver._active_live_session_ids

    # Sending audio chunk after renewal must reach conn2 (not be dropped!)
    await driver.send_audio_chunk("cont-sess-1", b"\x01\x02" * 160)
    audio_events = [e for e in conn2.sent if "audioInput" in e.get("event", {})]
    assert len(audio_events) >= 1

    await driver.end_session("cont-sess-1")


@pytest.mark.asyncio
async def test_unexpected_stream_eof_emits_recoverable_error():
    """If Bedrock stream exits silently (EOF) while streaming, _listen_stream emits StreamUnexpectedEOF."""
    gate = asyncio.Event()
    conn1 = _FakeConn(events=[], gate=gate)
    transport = _FakeTransport([conn1])
    driver = AmazonNovaSonicDriver(transport=transport)

    await driver.start_session(
        session_id="eof-sess-1",
        prompt_preamble="Base preamble",
        tools=[],
    )
    gate.set()
    await asyncio.sleep(0.05)

    events = []
    q = driver._session_queues["eof-sess-1"]
    while not q.empty():
        events.append(q.get_nowait())

    err_events = [e for e in events if e.event_type == VoiceEventType.ERROR]
    assert len(err_events) == 1
    assert err_events[0].data["error_type"] == "StreamUnexpectedEOF"

    await driver.end_session("eof-sess-1")


@pytest.mark.asyncio
async def test_orchestrator_recovers_stream_and_preserves_context_and_booking_safety():
    """Orchestrator recovers from modelStreamErrorException via renew_stream, emits session_notice + session_recovered, and preserves context."""
    driver = MagicMock()
    driver.model_id = "amazon.nova-2-5-sonic"
    driver.provider_name = "amazon_nova_sonic"
    driver.start_session = AsyncMock()
    driver.end_session = AsyncMock()
    driver.renew_stream = AsyncMock(return_value=True)

    async def fake_events(_sid):
        yield VoiceServerEvent(
            event_type=VoiceEventType.SESSION_STARTED,
            session_id="orch-rec-1",
            data={"model_id": "amazon.nova-2-5-sonic"},
        )
        yield VoiceServerEvent(
            event_type=VoiceEventType.ERROR,
            session_id="orch-rec-1",
            data={"error_type": "modelStreamErrorException", "message": "Failed to read from stream."},
        )
        yield VoiceServerEvent(
            event_type=VoiceEventType.SESSION_ENDED,
            session_id="orch-rec-1",
        )

    driver.receive_events = fake_events

    orch = VoiceSessionOrchestrator(
        session_id="orch-rec-1",
        driver=driver,
        db=None,
        customer_id=None,
        user_role="customer",
        is_verified=True,
    )
    orch.session_state.requirements.preferred_city = "Chennai"
    orch.session_state.requirements.configuration_type = "Villa"
    orch.transcript_entries.append("[Customer]: Show me villas in Chennai")
    orch.transcript_entries.append("[Assistant]: I found 4 villas in Chennai.")

    sent_texts = []
    async def send_text(msg):
        sent_texts.append(msg)

    async def send_bytes(_b):
        pass

    await orch.start()
    await orch.run_pipeline(send_text=send_text, send_bytes=send_bytes)

    driver.renew_stream.assert_awaited_once()
    preamble_arg = driver.renew_stream.call_args.kwargs["updated_preamble"]
    assert "Chennai" in preamble_arg
    assert "Villa" in preamble_arg
    assert "DO NOT greet the customer again" in preamble_arg
    assert "NEVER automatically replay or re-execute any site-visit booking" in preamble_arg

    assert any('"type": "session_notice"' in m for m in sent_texts)
    assert any('"type": "session_recovered"' in m for m in sent_texts)
    assert not any('"type": "error"' in m for m in sent_texts)


@pytest.mark.parametrize("minutes,expected_renewals", [(5, 0), (10, 1), (15, 2), (30, 4)])
@pytest.mark.asyncio
async def test_long_duration_continuous_conversation_renewals(minutes, expected_renewals):
    """Simulate 5, 10, 15, and 30-minute conversations with 6-minute Bedrock stream renewals preserving context."""
    conns = [_FakeConn(events=[]) for _ in range(expected_renewals + 1)]
    transport = _FakeTransport(conns)
    driver = AmazonNovaSonicDriver(transport=transport)

    await driver.start_session(
        session_id=f"long-{minutes}m",
        prompt_preamble="Initial preamble",
        tools=[],
    )
    meta = driver._active_sessions[f"long-{minutes}m"]
    assert meta["max_renewals"] >= 20
    assert meta["stream_max_duration"] == 360

    for i in range(expected_renewals):
        ok = await driver.renew_stream(
            f"long-{minutes}m",
            updated_preamble=f"Continuation #{i+1}: Chennai villas, no budget limit. DO NOT greet.",
        )
        assert ok is True
        assert meta["lifecycle_phase"] == "streaming"
        assert meta["renewals_count"] == i + 1
        # Verify audio still streams after each renewal
        await driver.send_audio_chunk(f"long-{minutes}m", b"\x10\x20" * 160)

    assert transport.opened == expected_renewals + 1
    await driver.end_session(f"long-{minutes}m")


@pytest.mark.asyncio
async def test_post_interruption_reused_provider_turn_id_does_not_drop_subsequent_audio():
    """Reused provider contentName/completionId after an interruption must NOT drop subsequent turns' audio."""
    driver = MagicMock()
    driver.model_id = "amazon.nova-2-5-sonic"
    driver.provider_name = "amazon_nova_sonic"
    driver.start_session = AsyncMock()
    driver.end_session = AsyncMock()

    async def fake_events(_sid):
        # Turn 1: user speaks -> assistant audio starts with provider id "assistant-audio" -> interrupted
        yield VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="int-audio-1",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Hello", is_final=True, turn_id="u1"),
        )
        yield VoiceServerEvent(
            event_type=VoiceEventType.AUDIO_OUTPUT,
            session_id="int-audio-1",
            audio_payload=AudioOutputPayload(audio_bytes=b"\x01\x02" * 80, sample_rate=24000, channels=1, format="pcm_s16le", turn_id="assistant-audio"),
        )
        yield VoiceServerEvent(
            event_type=VoiceEventType.INTERRUPTED,
            session_id="int-audio-1",
            data={"status": "interrupted"},
        )
        # Stale audio from interrupted turn 1 before next user turn -> MUST be dropped
        yield VoiceServerEvent(
            event_type=VoiceEventType.AUDIO_OUTPUT,
            session_id="int-audio-1",
            audio_payload=AudioOutputPayload(audio_bytes=b"\x99\x99" * 80, sample_rate=24000, channels=1, format="pcm_s16le", turn_id="assistant-audio"),
        )
        # Turn 2: new user utterance -> assistant audio with new turn_id -> MUST NOT be dropped
        yield VoiceServerEvent(
            event_type=VoiceEventType.TRANSCRIPT_DELTA,
            session_id="int-audio-1",
            transcript_payload=TranscriptDeltaPayload(role="user", delta="Show villas in Chennai", is_final=True, turn_id="u2"),
        )
        yield VoiceServerEvent(
            event_type=VoiceEventType.AUDIO_OUTPUT,
            session_id="int-audio-1",
            audio_payload=AudioOutputPayload(audio_bytes=b"\x03\x04" * 80, sample_rate=24000, channels=1, format="pcm_s16le", turn_id="assistant-audio-2"),
        )
        yield VoiceServerEvent(
            event_type=VoiceEventType.SESSION_ENDED,
            session_id="int-audio-1",
        )

    driver.receive_events = fake_events

    orch = VoiceSessionOrchestrator(
        session_id="int-audio-1",
        driver=driver,
        db=None,
        customer_id=None,
        user_role="customer",
        is_verified=True,
    )
    sent_bytes = []

    async def send_text(_m):
        pass

    async def send_bytes(b):
        sent_bytes.append(b)

    await orch.start()
    await orch.run_pipeline(send_text=send_text, send_bytes=send_bytes)

    assert len(sent_bytes) == 2
    assert sent_bytes[0] == b"\x01\x02" * 80
    assert sent_bytes[1] == b"\x03\x04" * 80


@pytest.mark.asyncio
async def test_exact_reproduction_4_turns_2_interruptions_turn6_turn7_and_renewal():
    """
    Exact reproduction of customer_session_1797481747799:
    - Turns 1-4: audio generated & forwarded
    - Turn 5: two interruption events (client interrupt + Bedrock interrupted=true)
    - Turns 6-7: Bedrock reuses same stream-wide completionId ('10d6127e-394a-469c-8940-3ddbc4562a78')
      and contentName=None; audio MUST be forwarded, while stale Turn 5 audio stays rejected
    - Stream renewal after interruption continues forwarding Turn 8 audio cleanly.
    """
    shared_completion_id = "10d6127e-394a-469c-8940-3ddbc4562a78"

    def _b64_pcm(tag: int) -> str:
        return base64.b64encode(bytes([tag, tag + 1]) * 80).decode("ascii")

    def _turn_events(user_text: str, tag: int, *, include_audio: bool = True):
        evts = [
            {"event": {"contentStart": {"role": "USER", "type": "TEXT"}}},
            {"event": {"textOutput": {"role": "USER", "content": user_text}}},
            {"event": {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}}},
        ]
        if include_audio:
            evts.extend([
                {"event": {"contentStart": {"role": "ASSISTANT", "type": "AUDIO"}}},
                {"event": {"audioOutput": {"content": _b64_pcm(tag), "sampleRateHertz": 24000, "completionId": shared_completion_id}}},
                {"event": {"contentEnd": {"type": "AUDIO", "stopReason": "END_TURN"}}},
                {"event": {"contentStart": {"role": "ASSISTANT", "type": "TEXT"}}},
                {"event": {"textOutput": {"role": "ASSISTANT", "content": f"Response {tag}"}}},
                {"event": {"contentEnd": {"type": "TEXT", "stopReason": "END_TURN"}}},
            ])
        return evts

    stream1_events = []
    for idx, tag in enumerate((11, 13, 15, 17), start=1):
        stream1_events.extend(_turn_events(f"Customer turn {idx}", tag))

    # Turn 5: starts speaking, then TWO interruption events
    stream1_events.extend([
        {"event": {"contentStart": {"role": "USER", "type": "TEXT"}}},
        {"event": {"textOutput": {"role": "USER", "content": "Customer turn 5"}}},
        {"event": {"contentEnd": {"type": "TEXT", "stopReason": "PARTIAL_TURN"}}},
        {"event": {"contentStart": {"role": "ASSISTANT", "type": "AUDIO"}}},
        {"event": {"audioOutput": {"content": _b64_pcm(19), "sampleRateHertz": 24000, "completionId": shared_completion_id}}},
        {"event": {"contentEnd": {"type": "AUDIO", "stopReason": "PARTIAL_TURN"}}},
        {"event": {"contentStart": {"role": "ASSISTANT", "type": "TEXT"}}},
        # Interruption #1 + Interruption #2 from Bedrock
        {"event": {"textOutput": {"role": "ASSISTANT", "content": '{"interrupted": true}'}}},
        {"event": {"contentEnd": {"type": "TEXT", "stopReason": "INTERRUPTED"}}},
        # Stale audio chunk from Turn 5 after interruption -> MUST be rejected
        {"event": {"audioOutput": {"content": _b64_pcm(99), "sampleRateHertz": 24000, "completionId": shared_completion_id}}},
    ])

    # Turn 6 & Turn 7: reuse exact same completionId -> MUST be forwarded!
    stream1_events.extend(_turn_events("Customer turn 6", 21))
    stream1_events.extend(_turn_events("Customer turn 7", 23))

    gate1 = asyncio.Event()
    hold1 = asyncio.Event()
    hold2 = asyncio.Event()
    conn1 = _FakeConn(events=stream1_events, gate=gate1, hold_open=hold1)
    conn2 = _FakeConn(events=_turn_events("Customer turn 8 after renewal", 25), hold_open=hold2)
    transport = _FakeTransport([conn1, conn2])
    driver = AmazonNovaSonicDriver(transport=transport)

    orch = VoiceSessionOrchestrator(
        session_id="repro-1797481747799",
        driver=driver,
        db=None,
        customer_id=None,
        user_role="customer",
        is_verified=True,
    )
    sent_bytes = []
    sent_texts = []

    async def send_text(m):
        sent_texts.append(m)

    async def send_bytes(b):
        sent_bytes.append(b)

    await orch.start()
    task = asyncio.create_task(orch.run_pipeline(send_text=send_text, send_bytes=send_bytes))
    gate1.set()
    await asyncio.sleep(0.15)

    # Trigger stream renewal after interruption & Turns 6-7
    renewed = await driver.renew_stream("repro-1797481747799", updated_preamble="Continue without greeting")
    assert renewed is True
    await asyncio.sleep(0.1)
    await orch.close()
    await asyncio.wait_for(task, timeout=3.0)

    expected_chunks = [
        bytes([tag, tag + 1]) * 80
        for tag in (11, 13, 15, 17, 19, 21, 23, 25)
    ]
    assert sent_bytes == expected_chunks
    assert bytes([99, 100]) * 80 not in sent_bytes
