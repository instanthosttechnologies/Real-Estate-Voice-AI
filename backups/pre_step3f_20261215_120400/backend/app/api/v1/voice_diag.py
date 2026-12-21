import asyncio
import base64
import io
import json
import logging
import math
import struct
import wave
from typing import Any, Dict, List

from fastapi import APIRouter, Response, WebSocket, WebSocketDisconnect, status

from app.core.config import settings
from app.core.security import decode_access_token
from app.services.voice.base import VoiceEventType
from app.services.voice.factory import get_voice_driver

logger = logging.getLogger("voice_diag")

router = APIRouter(tags=["Voice Diagnostic"])


def _pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 24000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _measure_pcm16(pcm_bytes: bytes, chunks: int, sample_rate: int = 24000) -> Dict[str, Any]:
    total_samples = len(pcm_bytes) // 2
    if total_samples == 0:
        return {
            "chunks": chunks,
            "bytes": 0,
            "sample_rate": sample_rate,
            "format": "PCM16_LE",
            "samples": 0,
            "nonzero_pct": 0.0,
            "rms": 0.0,
            "peak": 0,
            "duration_sec": 0.0,
        }
    samples = struct.unpack(f"<{total_samples}h", pcm_bytes[: total_samples * 2])
    nonzero = 0
    sum_sq = 0.0
    peak = 0
    for s in samples:
        if s != 0:
            nonzero += 1
        ab = abs(s)
        if ab > peak:
            peak = ab
        norm = s / 32768.0
        sum_sq += norm * norm
    rms = math.sqrt(sum_sq / total_samples)
    return {
        "chunks": chunks,
        "bytes": len(pcm_bytes),
        "sample_rate": sample_rate,
        "format": "PCM16_LE",
        "samples": total_samples,
        "nonzero_pct": round((nonzero / total_samples) * 100.0, 2),
        "rms": round(rms, 5),
        "peak": peak,
        "duration_sec": round(total_samples / float(sample_rate), 3),
    }


@router.get("/voice-diag/test-wav")
async def get_diagnostic_test_wav():
    """Returns a 0.8s 440Hz PCM16 24kHz mono WAV for independent browser <audio> verification."""
    sample_rate = 24000
    duration_sec = 0.8
    freq = 440.0
    total_samples = int(sample_rate * duration_sec)
    pcm = bytearray()
    for i in range(total_samples):
        val = int(0.35 * 32767 * math.sin(2.0 * math.pi * freq * i / sample_rate))
        pcm.extend(struct.pack("<h", val))
    wav_bytes = _pcm16_to_wav_bytes(bytes(pcm), sample_rate=sample_rate)
    return Response(content=wav_bytes, media_type="audio/wav")


@router.websocket("/ws/voice-diag/{session_id}")
async def voice_diagnostic_websocket(websocket: WebSocket, session_id: str):
    """
    Minimal isolated AWS Nova Sonic bidirectional streaming diagnostic.
    Bypasses property dataset, tools, booking gate, and custom orchestrator logic.
    """
    if getattr(settings, "ENVIRONMENT", "").lower() == "production":
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Diagnostic disabled in production.")
        return

    await websocket.accept()

    try:
        init_msg = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
        data = json.loads(init_msg)
        auth_token = data.get("token") if isinstance(data, dict) and data.get("type") == "auth" else None
        if not auth_token:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Missing auth frame.")
            return
        decode_access_token(auth_token)
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid auth.")
        return

    driver = get_voice_driver()
    if driver.provider_name == "mock":
        await websocket.send_text(json.dumps({
            "type": "error",
            "message": "Diagnostic requires live AWS Nova Sonic; mock driver is active.",
        }))
        await websocket.close(code=1008, reason="Mock driver rejected in live diagnostic.")
        return

    turn_pcm = bytearray()
    turn_chunks = 0
    turn_index = 0

    async def _flush_turn_wav():
        nonlocal turn_pcm, turn_chunks, turn_index
        if turn_chunks == 0 or len(turn_pcm) == 0:
            return
        raw_bytes = bytes(turn_pcm)
        metrics = _measure_pcm16(raw_bytes, turn_chunks, sample_rate=settings.NOVA_SONIC_OUTPUT_SAMPLE_RATE)
        wav_b64 = base64.b64encode(
            _pcm16_to_wav_bytes(raw_bytes, sample_rate=settings.NOVA_SONIC_OUTPUT_SAMPLE_RATE)
        ).decode("ascii")
        turn_index += 1
        logger.warning("[VoiceDiag] turn=%s metrics=%s", turn_index, metrics)
        await websocket.send_text(json.dumps({
            "type": "turn_wav",
            "turn": turn_index,
            "metrics": metrics,
            "wav_base64": wav_b64,
        }))
        turn_pcm = bytearray()
        turn_chunks = 0

    preamble = (
        "You are a helpful voice assistant running a direct audio diagnostic. "
        "Greet the user warmly in one clear sentence and answer their questions naturally and clearly in English."
    )

    try:
        await driver.start_session(
            session_id=session_id,
            prompt_preamble=preamble,
            tools=[],
            language="en-US",
            voice_id=getattr(settings, "NOVA_SONIC_VOICE_ID", "matthew"),
        )
    except Exception as exc:
        await websocket.send_text(json.dumps({
            "type": "error",
            "message": f"Nova Sonic start_session failed: {exc}",
        }))
        await websocket.close(code=1011, reason="Provider init failed")
        return

    async def _pump_provider():
        nonlocal turn_chunks
        async for evt in driver.receive_events(session_id):
            if evt.event_type == VoiceEventType.SESSION_STARTED:
                await websocket.send_text(json.dumps({
                    "type": "session_started",
                    "session_id": session_id,
                    "provider": driver.provider_name,
                    "model": driver.model_id,
                    "voice_id": getattr(settings, "NOVA_SONIC_VOICE_ID", "matthew"),
                    "output_sample_rate": settings.NOVA_SONIC_OUTPUT_SAMPLE_RATE,
                    "input_sample_rate": settings.NOVA_SONIC_INPUT_SAMPLE_RATE,
                }))
            elif evt.event_type == VoiceEventType.AUDIO_OUTPUT and evt.audio_payload:
                chunk = evt.audio_payload.audio_bytes
                turn_pcm.extend(chunk)
                turn_chunks += 1
                await websocket.send_bytes(chunk)
            elif evt.event_type == VoiceEventType.TRANSCRIPT_DELTA and evt.transcript_payload:
                tp = evt.transcript_payload
                await websocket.send_text(json.dumps({
                    "type": "transcript",
                    "role": tp.role,
                    "delta": tp.delta,
                    "is_final": bool(tp.is_final),
                }))
                if tp.role == "assistant" and tp.is_final:
                    await _flush_turn_wav()
            elif evt.event_type == VoiceEventType.INTERRUPTED:
                await _flush_turn_wav()
                await websocket.send_text(json.dumps({"type": "interrupted"}))
            elif evt.event_type == VoiceEventType.ERROR:
                msg = (evt.data or {}).get("message", "Provider error")
                await websocket.send_text(json.dumps({"type": "error", "message": msg}))
                break
            elif evt.event_type == VoiceEventType.SESSION_ENDED:
                await _flush_turn_wav()
                await websocket.send_text(json.dumps({"type": "session_ended"}))
                break

    pump_task = asyncio.create_task(_pump_provider())
    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                await driver.send_audio_chunk(session_id, msg["bytes"])
            elif msg.get("text") is not None:
                try:
                    payload = json.loads(msg["text"])
                except Exception:
                    continue
                if payload.get("type") == "stop":
                    break
                elif payload.get("type") == "interrupt":
                    await driver.interrupt(session_id)
    except WebSocketDisconnect:
        pass
    finally:
        pump_task.cancel()
        try:
            await pump_task
        except (asyncio.CancelledError, Exception):
            pass
        try:
            await driver.end_session(session_id)
        except Exception:
            pass
