"""Reusable async WebSocket client matching Brainmagic V4 voice protocol."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Dict, List, Optional

import websockets

from .config import AUDIO_CHUNK_BYTES, WS_VOICE_PATH_TEMPLATE


class V4VoiceWSClient:
    """Connects to /api/v1/ws/voice/{session_id}, sends auth, PCM audio, and text turns."""

    def __init__(
        self,
        base_ws_url: str,
        session_id: str,
        token: str,
        language: str = "en-IN",
        voice_id: Optional[str] = None,
    ) -> None:
        self.url = f"{base_ws_url.rstrip('/')}{WS_VOICE_PATH_TEMPLATE.format(session_id=session_id)}"
        self.session_id = session_id
        self.token = token
        self.language = language
        self.voice_id = voice_id or ("kiara" if language.lower().startswith("hi") else "matthew")
        self.ws = None
        self.events: List[Dict[str, Any]] = []
        self.audio_out = bytearray()

    async def __aenter__(self) -> "V4VoiceWSClient":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def connect(self, timeout: float = 10.0) -> List[Dict[str, Any]]:
        self.ws = await websockets.connect(self.url, open_timeout=timeout, max_size=8 * 1024 * 1024)
        auth_frame = {
            "type": "auth",
            "token": self.token,
            "language": self.language,
            "voice_id": self.voice_id,
        }
        await self.ws.send(json.dumps(auth_frame))
        # Drain initial session_started + greeting events briefly
        return await self._drain(idle_timeout=0.6, max_total=4.0)

    async def _drain(self, idle_timeout: float = 0.5, max_total: float = 5.0) -> List[Dict[str, Any]]:
        assert self.ws is not None
        collected: List[Dict[str, Any]] = []
        start = time.perf_counter()
        while (time.perf_counter() - start) < max_total:
            remaining = min(idle_timeout, max_total - (time.perf_counter() - start))
            if remaining <= 0:
                break
            try:
                raw = await asyncio.wait_for(self.ws.recv(), timeout=remaining)
            except asyncio.TimeoutError:
                break
            except Exception:
                break
            if isinstance(raw, bytes):
                self.audio_out.extend(raw)
            else:
                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    obj = {"type": "raw", "text": raw}
                collected.append(obj)
                self.events.append(obj)
        return collected

    async def stream_pcm_bytes(self, pcm_bytes: bytes, pace_seconds: float = 0.005) -> int:
        """Stream 24kHz s16le mono PCM bytes in exact application chunk size (8192 bytes)."""
        assert self.ws is not None
        frames = 0
        for i in range(0, len(pcm_bytes), AUDIO_CHUNK_BYTES):
            chunk = pcm_bytes[i : i + AUDIO_CHUNK_BYTES]
            await self.ws.send(chunk)
            frames += 1
            if pace_seconds > 0:
                await asyncio.sleep(pace_seconds)
        return frames

    async def send_text_turn(self, text: str, max_wait: float = 4.0) -> Dict[str, Any]:
        assert self.ws is not None
        t0 = time.perf_counter()
        await self.ws.send(json.dumps({"type": "text", "content": text}))
        pre_audio = len(self.audio_out)
        events = await self._drain(idle_timeout=0.55, max_total=max_wait)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        assistant_texts = [
            str(e.get("delta") or e.get("text") or e.get("content") or "")
            for e in events
            if e.get("type") in ("transcript_delta", "transcript")
            and str(e.get("role") or "").lower() == "assistant"
        ]
        tool_events = [e for e in events if str(e.get("type") or "").startswith("tool_call")]
        return {
            "events": events,
            "assistant_text": " ".join(x.strip() for x in assistant_texts if x.strip()),
            "tool_events": tool_events,
            "audio_out_bytes": len(self.audio_out) - pre_audio,
            "latency_ms": latency_ms,
        }

    async def send_json(self, payload: Dict[str, Any], wait: float = 0.8) -> List[Dict[str, Any]]:
        assert self.ws is not None
        await self.ws.send(json.dumps(payload))
        return await self._drain(idle_timeout=0.4, max_total=wait)

    async def close(self) -> None:
        if self.ws is not None:
            try:
                await self.ws.send(json.dumps({"type": "stop"}))
            except Exception:
                pass
            try:
                await self.ws.close()
            except Exception:
                pass
            self.ws = None
