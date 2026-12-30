"""Event-driven WebSocket turn synchronization for V4 automated live runners (Task 01).

Synchronizes on the server's actual completion signal:
  type in ('transcript', 'transcript_delta') and role == 'assistant' and is_final is True
followed by a short trailing audio flush (never sends the next utterance mid-turn).
Includes exact turn_id attribution for transcripts, tool events, and PCM audio.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Dict, List


async def drain_until_assistant_final(
    ws: Any,
    *,
    first_event_timeout: float = 18.0,
    trailing_audio_timeout: float = 1.4,
    fallback_idle_timeout: float = 4.0,
    max_total: float = 36.0,
    ignore_turn_ids: set[str] | None = None,
) -> Dict[str, Any]:
    """Wait deterministically for assistant is_final=True + trailing audio flush.

    Ignores late final transcripts belonging to previous turns (e.g. `:opening`
    or prior `:turn:N` arriving after Nova Sonic emits `userSpeechStart`) and
    records them separately in `late_transcripts_by_turn` so they never
    contaminate the current customer turn.
    """
    t0 = time.perf_counter()
    got_any_assistant = False
    assistant_final = False
    active_turn_id: str | None = None
    first_ms: float | None = None
    tool_pending = 0
    saw_tool_since_final = False
    user_parts: List[str] = []
    ai_finals: List[str] = []
    ai_partials: List[str] = []
    late_transcripts_by_turn: Dict[str, str] = {}
    tools: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    audio = bytearray()
    ignored = set(ignore_turn_ids or ())

    while (time.perf_counter() - t0) < max_total:
        if assistant_final and tool_pending == 0:
            to = min(trailing_audio_timeout, max_total - (time.perf_counter() - t0))
        elif got_any_assistant or tool_pending > 0:
            to = min(fallback_idle_timeout, max_total - (time.perf_counter() - t0))
        else:
            to = min(first_event_timeout, max_total - (time.perf_counter() - t0))
        if to <= 0.05:
            break
        try:
            msg = await asyncio.wait_for(ws.recv(), timeout=to)
        except asyncio.TimeoutError:
            break
        except Exception as exc:
            errors.append({"type": "ws_exception", "message": f"{type(exc).__name__}: {exc}"})
            break

        if isinstance(msg, bytes):
            audio.extend(msg)
            if not got_any_assistant:
                got_any_assistant = True
                first_ms = (time.perf_counter() - t0) * 1000.0
            continue

        try:
            obj = json.loads(msg)
        except json.JSONDecodeError:
            continue

        et = str(obj.get("type") or "")
        if et in ("transcript_delta", "transcript"):
            role = str(obj.get("role") or "").lower()
            delta = str(obj.get("delta") or obj.get("text") or obj.get("content") or "").strip()
            is_final = obj.get("is_final") is True
            tid = str(obj.get("turn_id")) if obj.get("turn_id") else None
            if tid and role == "assistant" and (tid in ignored or tid.endswith(":opening") and ignored):
                # Late FINAL transcript from a previous turn — never attribute to current turn!
                if is_final and delta:
                    late_transcripts_by_turn[tid] = delta
                continue
            if tid and role == "assistant":
                active_turn_id = tid
            if role in ("user", "customer") and delta:
                if is_final:
                    user_parts = [delta]
                else:
                    user_parts.append(delta)
            elif role == "assistant" and delta:
                if not got_any_assistant:
                    got_any_assistant = True
                    first_ms = (time.perf_counter() - t0) * 1000.0
                if is_final:
                    if delta not in ai_finals:
                        ai_finals.append(delta)
                    ai_partials.clear()
                    if tool_pending == 0:
                        assistant_final = True
                        saw_tool_since_final = False
                else:
                    ai_partials.append(delta)
                    if saw_tool_since_final:
                        assistant_final = False
        elif et == "tool_call_start":
            tool_pending += 1
            saw_tool_since_final = True
            assistant_final = False
            if obj.get("tool_name"):
                tools.append({"tool_name": str(obj["tool_name"]), "turn_id": obj.get("turn_id")})
        elif et == "tool_call_complete":
            tool_pending = max(0, tool_pending - 1)
        elif et.startswith("tool_call") and obj.get("tool_name"):
            tools.append({"tool_name": str(obj["tool_name"]), "turn_id": obj.get("turn_id")})
        elif et in ("error", "session_ended"):
            errors.append({"type": et, "message": str(obj.get("message") or obj.get("reason") or "")})
            break

    final_ai = " ".join(ai_finals if ai_finals else ai_partials).strip()
    if ai_finals and ai_partials:
        tail = " ".join(ai_partials).strip()
        if tail and tail not in final_ai:
            final_ai = f"{final_ai} {tail}".strip()

    return {
        "turn_id": active_turn_id,
        "assistant_final_seen": assistant_final,
        "user": " ".join(user_parts).strip(),
        "ai": final_ai,
        "late_transcripts_by_turn": late_transcripts_by_turn,
        "tools": tools,
        "audio": bytes(audio),
        "errors": errors,
        "latency_ms": round(first_ms if first_ms is not None else (time.perf_counter() - t0) * 1000.0, 1),
    }
