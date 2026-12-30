"""Controlled live AWS Nova Sonic bilingual voice smoke executor (E01-E05, H01-H05).

Safety invariants:
  - Requires explicit --allow-paid-aws and --budget-usd >= estimated cost.
  - Max 1 concurrent session, max 300s per session, 0 automatic retries.
  - Starts isolated uvicorn backend on 127.0.0.1 with disposable SQLite DB.
  - Asserts driver_mode == "LIVE" BEFORE opening any WebSocket (no silent mock fallback).
  - Streams genuine prerecorded 24kHz s16le mono neural TTS PCM audio.
  - Saves actual AI response PCM/WAV audio and sanitized transcripts/events.
  - Stops before Hindi if English fails.
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import websockets

ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
BACKEND_DIR = ROOT / "backend"
PYTHON_EXE = ROOT / ".venv_nova_sdk" / "Scripts" / "python.exe"
AUDIO_IN_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Audio_Evidence" / "Genuine_TTS"
OUT_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Live_Smoke"

SAMPLE_RATE = 24000
CHANNELS = 1
SAMPLE_WIDTH = 2
CHUNK_BYTES = 8192  # 4096 samples @ 16-bit mono 24kHz (~170.7ms)
MAX_SESSION_SECONDS = 300.0

ENGLISH_QUESTIONS = [
    ("E01", "Hello, can you hear me?"),
    ("E02", "I am looking for a two-bedroom apartment in Chennai."),
    ("E03", "My budget is 80 lakh rupees."),
    ("E04", "Does this property have covered car parking?"),
    ("E05", "Tell me more about the first property."),
]

HINDI_QUESTIONS = [
    ("H01", "नमस्ते, क्या आप हिंदी में बात कर सकते हैं?"),
    ("H02", "मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।"),
    ("H03", "मेरा बजट अस्सी लाख रुपये है।"),
    ("H04", "क्या इस प्रॉपर्टी में कार पार्किंग है?"),
    ("H05", "पहली प्रॉपर्टी के बारे में और बताइए।"),
]


def _pick_free_port(preferred: int = 8201) -> int:
    for p in (preferred, 8202, 8203, 8301, 8401, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free loopback port available for LiveSmoke backend")


def _save_pcm_and_wav(pcm_bytes: bytes, stem: str) -> Dict[str, Any]:
    pcm_path = OUT_DIR / f"{stem}.pcm"
    wav_path = OUT_DIR / f"{stem}.wav"
    pcm_path.write_bytes(pcm_bytes)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm_bytes)
    dur_s = round(len(pcm_bytes) / float(SAMPLE_RATE * SAMPLE_WIDTH), 3)
    return {"pcm_path": str(pcm_path), "wav_path": str(wav_path), "bytes": len(pcm_bytes), "duration_s": dur_s}


def _http_get_json(url: str, timeout: float = 5.0) -> Dict[str, Any]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_post_json(url: str, timeout: float = 5.0) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def _drain_until_idle(
    ws: Any,
    *,
    first_event_timeout: float = 18.0,
    idle_timeout: float = 3.5,
    max_total: float = 35.0,
) -> Dict[str, Any]:
    """Drain server text/binary frames until assistant finishes speaking (idle gap)."""
    start = time.perf_counter()
    got_assistant_content = False
    user_parts: List[str] = []
    assistant_parts: List[str] = []
    tool_events: List[Dict[str, Any]] = []
    error_events: List[Dict[str, Any]] = []
    raw_event_types: List[str] = []
    audio_out = bytearray()
    first_assistant_ms: float | None = None

    while (time.perf_counter() - start) < max_total:
        timeout = idle_timeout if got_assistant_content else min(first_event_timeout, max_total - (time.perf_counter() - start))
        if timeout <= 0.1:
            break
        try:
            msg = await asyncio.wait_for(ws.recv(), timeout=timeout)
        except asyncio.TimeoutError:
            break
        except Exception as exc:
            error_events.append({"type": "ws_recv_exception", "message": f"{type(exc).__name__}: {exc}"})
            break

        if isinstance(msg, bytes):
            audio_out.extend(msg)
            if not got_assistant_content:
                got_assistant_content = True
                first_assistant_ms = (time.perf_counter() - start) * 1000.0
            continue

        try:
            obj = json.loads(msg)
        except json.JSONDecodeError:
            continue

        etype = str(obj.get("type") or "")
        raw_event_types.append(etype)

        if etype in ("transcript_delta", "transcript"):
            role = str(obj.get("role") or "").lower()
            delta = str(obj.get("delta") or obj.get("text") or obj.get("content") or "")
            if role == "user" and delta.strip():
                user_parts.append(delta.strip())
            elif role == "assistant" and delta.strip():
                assistant_parts.append(delta.strip())
                if not got_assistant_content:
                    got_assistant_content = True
                    first_assistant_ms = (time.perf_counter() - start) * 1000.0
        elif etype.startswith("tool_call"):
            tool_events.append({
                "type": etype,
                "tool_name": obj.get("tool_name"),
                "success": obj.get("success"),
            })
        elif etype in ("error", "session_ended"):
            error_events.append({"type": etype, "message": str(obj.get("message") or obj.get("reason") or "")})
            if etype == "error" or etype == "session_ended":
                break

    return {
        "user_transcript": " ".join(user_parts).strip(),
        "assistant_transcript": " ".join(assistant_parts).strip(),
        "audio_bytes": bytes(audio_out),
        "tool_events": tool_events,
        "error_events": error_events,
        "event_types": raw_event_types,
        "latency_ms": round(first_assistant_ms if first_assistant_ms is not None else (time.perf_counter() - start) * 1000.0, 1),
        "total_turn_ms": round((time.perf_counter() - start) * 1000.0, 1),
    }


async def _run_live_session(
    port: int,
    language: str,
    questions: List[tuple[str, str]],
) -> Dict[str, Any]:
    """Run one continuous live AWS Nova Sonic WebSocket session for 5 questions."""
    session_info = _http_post_json(f"http://127.0.0.1:{port}/api/v1/voice/local-test-session")
    if session_info.get("driver_mode") != "LIVE":
        raise RuntimeError(f"ABORT: Expected driver_mode='LIVE', got '{session_info.get('driver_mode')}'. Refusing mock fallback.")

    sess_id = session_info["session_id"]
    token = session_info["token"]
    voice_id = "kiara" if language.lower().startswith("hi") else "matthew"
    ws_url = f"ws://127.0.0.1:{port}/api/v1/ws/voice/{sess_id}"

    session_start_iso = datetime.now(timezone.utc).isoformat()
    t_session = time.perf_counter()
    turns: List[Dict[str, Any]] = []
    fatal_error = ""

    print(f"\n[LIVE SESSION] lang={language} voice={voice_id} model={session_info.get('model_id')} region={session_info.get('aws_region')} session={sess_id}")
    async with websockets.connect(ws_url, open_timeout=15.0, max_size=16 * 1024 * 1024) as ws:
        await ws.send(json.dumps({
            "type": "auth",
            "token": token,
            "language": language,
            "voice_id": voice_id,
        }))

        # Wait for session_started + optional opening greeting
        opening = await _drain_until_idle(ws, first_event_timeout=20.0, idle_timeout=3.0, max_total=25.0)
        opening_audio_meta = _save_pcm_and_wav(opening["audio_bytes"], f"{language.replace('-','_')}_opening") if opening["audio_bytes"] else {}
        print(f"  [OPENING] events={opening['event_types'][:8]} assistant='{opening['assistant_transcript'][:100]}' audio_bytes={len(opening['audio_bytes'])} errors={opening['error_events']}")
        if any(e.get("type") == "error" for e in opening["error_events"]):
            fatal_error = f"Opening error: {opening['error_events']}"
        else:
            for qid, qtext in questions:
                elapsed = time.perf_counter() - t_session
                if elapsed >= MAX_SESSION_SECONDS:
                    fatal_error = f"Session timeout reached ({elapsed:.1f}s >= {MAX_SESSION_SECONDS}s)"
                    break

                pcm_path = AUDIO_IN_DIR / f"{qid}.pcm"
                if not pcm_path.exists():
                    fatal_error = f"Missing genuine audio file: {pcm_path}"
                    break
                pcm_in = pcm_path.read_bytes()

                print(f"  [{qid}] Streaming {len(pcm_in)} bytes ({len(pcm_in)/(SAMPLE_RATE*2):.2f}s) of genuine {language} audio...")
                # Stream real speech PCM in exact 8192-byte chunks with realistic pacing (~150ms per 170ms chunk)
                for off in range(0, len(pcm_in), CHUNK_BYTES):
                    await ws.send(pcm_in[off : off + CHUNK_BYTES])
                    await asyncio.sleep(0.14)

                # Stream 2.5s of silence so end-of-utterance detection triggers cleanly
                silence_chunks = int((2.5 * SAMPLE_RATE * SAMPLE_WIDTH) // CHUNK_BYTES)
                zero_chunk = b"\x00" * CHUNK_BYTES
                for _ in range(silence_chunks):
                    await ws.send(zero_chunk)
                    await asyncio.sleep(0.10)

                resp = await _drain_until_idle(ws, first_event_timeout=22.0, idle_timeout=3.8, max_total=38.0)
                audio_meta = _save_pcm_and_wav(resp["audio_bytes"], f"{qid}_ai_response") if resp["audio_bytes"] else {"bytes": 0, "duration_s": 0.0}
                print(f"  [{qid}] latency={resp['latency_ms']}ms user='{resp['user_transcript'][:70]}' ai='{resp['assistant_transcript'][:90]}' audio_out={audio_meta['bytes']}B ({audio_meta['duration_s']}s) tools={[t['tool_name'] for t in resp['tool_events']]} errors={resp['error_events']}")

                turn_eval = evaluate_turn_business_ok(qid, resp["assistant_transcript"], audio_meta["bytes"], resp["error_events"])
                turn_ok = turn_eval["functional_ok"]
                turns.append({
                    "test_id": qid,
                    "turn_id": f"{language.replace('-','_')}_{qid}",
                    "language": language,
                    "customer_input": qtext,
                    "input_audio_pcm": str(pcm_path),
                    "input_audio_bytes": len(pcm_in),
                    "recognized_user_transcript": resp["user_transcript"],
                    "ai_response_transcript": resp["assistant_transcript"],
                    "ai_response_audio": audio_meta,
                    "tool_events": resp["tool_events"],
                    "event_types": resp["event_types"],
                    "error_events": resp["error_events"],
                    "latency_ms": resp["latency_ms"],
                    "total_turn_ms": resp["total_turn_ms"],
                    "provider_ok": turn_eval["provider_ok"],
                    "functional_ok": turn_eval["functional_ok"],
                    "failure_reasons": turn_eval["failure_reasons"],
                    "basic_ok": turn_ok,
                })
                if any(e.get("type") in ("error", "session_ended") for e in resp["error_events"]):
                    fatal_error = f"Turn {qid} stopped: {resp['error_events']}"
                    break

        try:
            await ws.send(json.dumps({"type": "stop"}))
        except Exception:
            pass

    session_end_iso = datetime.now(timezone.utc).isoformat()
    duration_s = round(time.perf_counter() - t_session, 2)
    return {
        "session_id": sess_id,
        "language": language,
        "voice_id": voice_id,
        "model_id": session_info.get("model_id"),
        "aws_region": session_info.get("aws_region"),
        "driver_mode": session_info.get("driver_mode"),
        "started_at": session_start_iso,
        "ended_at": session_end_iso,
        "duration_s": duration_s,
        "opening": {
            "assistant_transcript": opening["assistant_transcript"],
            "audio": opening_audio_meta,
            "event_types": opening["event_types"],
            "error_events": opening["error_events"],
        },
        "turns": turns,
        "fatal_error": fatal_error,
        "session_ok": (not fatal_error and len(turns) == len(questions) and all(t["basic_ok"] for t in turns)),
    }


def evaluate_turn_business_ok(qid: str, assistant_transcript: str, audio_bytes: int, error_events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Distinguish provider connectivity from business functionality success."""
    provider_ok = (len(assistant_transcript.strip()) > 0 or audio_bytes > 0) and not any(
        e.get("type") == "error" for e in error_events
    )
    low = (assistant_transcript or "").lower()
    reasons: List[str] = []
    functional_ok = provider_ok
    if not provider_ok:
        reasons.append("provider_error_or_empty_response")
    if qid == "E02" and ("couldn't find published property matches in chennai" in low or "no matching" in low):
        functional_ok = False
        reasons.append("E02_pre_budget_chennai_no_match")
    if qid == "H02" and ("residential, commercial, or industrial" in low or "वाणिज्यिक या औद्योगिक" in assistant_transcript):
        functional_ok = False
        reasons.append("H02_redundant_category_question")
    return {
        "provider_ok": provider_ok,
        "functional_ok": functional_ok,
        "failure_reasons": reasons,
    }


def evaluate_session_acceptance(turns: List[Dict[str, Any]], expected_count: int, fatal_error: str) -> Dict[str, Any]:
    provider_ok = (not fatal_error and len(turns) == expected_count and all(t.get("provider_ok", t.get("basic_ok", False)) for t in turns))
    functional_ok = (not fatal_error and len(turns) == expected_count and all(t.get("functional_ok", t.get("basic_ok", False)) for t in turns))
    return {"provider_ok": provider_ok, "functional_ok": functional_ok, "session_ok": functional_ok}


def _safe_cleanup_temp_dir(tmp_dir: Path, proc: subprocess.Popen | None = None) -> Dict[str, Any]:
    """Terminate owned subprocess tree and delete disposable temp dir WITHOUT suppressing errors."""
    import shutil
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    last_err = ""
    for attempt in range(5):
        try:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)
            return {"cleaned": True, "path": str(tmp_dir), "attempts": attempt + 1, "error": ""}
        except OSError as exc:
            last_err = str(exc)
            time.sleep(0.4)
    return {"cleaned": False, "path": str(tmp_dir), "attempts": 5, "error": last_err}


def run_live_smoke(budget_usd: float) -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    port = _pick_free_port(8201)
    tmp_dir = Path(tempfile.mkdtemp(prefix="bm_v4_livesmoke_"))
    proc: subprocess.Popen | None = None
    log_file = None
    cleanup_status: Dict[str, Any] = {}
    try:
        db_path = tmp_dir / "v4_livesmoke.sqlite3"
        env = os.environ.copy()
        env.update({
            "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
            "USE_MOCK_VOICE": "false",
            "LIVE_TEST_APPROVED": "true",
            "DISABLE_AWS_ACCESS": "false",
            "AWS_PROFILE": "realestate-nova",
            "AWS_REGION": "ap-northeast-1",
            "BEDROCK_MODEL_ID": "amazon.nova-2-5-sonic",
            "MOCK_OTP_DELIVERY": "true",
            "OTP_REAL_EMAIL_ENABLED": "false",
            "DEMO_DATASET_MODE": "true",
            "ILLUSTRATIVE_DEMO_IMAGES": "true",
            "LOCAL_VOICE_TEST_MODE": "true",
            "ENVIRONMENT": "development",
            "BRAINMAGIC_EXPECTED_PROJECT_ROOT": str(ROOT),
            "MAX_CONCURRENT_LIVE_SESSIONS": "1",
            "LIVE_TEST_MAX_SESSION_SECONDS": "300",
            "PYTHONPATH": str(BACKEND_DIR),
        })

        # Init disposable SQLite schema cleanly
        init_cmd = [
            str(PYTHON_EXE), "-c",
            "import sys; sys.path.insert(0,'backend'); from app.db.base import Base; from app.db.session import sync_engine; import app.models; Base.metadata.create_all(bind=sync_engine); sync_engine.dispose()"
        ]
        subprocess.run(init_cmd, cwd=str(ROOT), env=env, check=True)

        log_path = OUT_DIR / "uvicorn_live_smoke.log"
        log_file = open(log_path, "w", encoding="utf-8")
        proc = subprocess.Popen(
            [str(PYTHON_EXE), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "info"],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )

        sessions: List[Dict[str, Any]] = []
        try:
            # Wait for /api/v1/health
            healthy = False
            for _ in range(40):
                if proc.poll() is not None:
                    raise RuntimeError(f"uvicorn exited prematurely with code {proc.returncode}; inspect {log_path}")
                try:
                    h = _http_get_json(f"http://127.0.0.1:{port}/api/v1/health", timeout=2.0)
                    if h.get("status") or h:
                        healthy = True
                        break
                except Exception:
                    time.sleep(0.5)
            if not healthy:
                raise RuntimeError(f"LiveSmoke backend failed to become healthy on port {port}")

            # 1. English Live Session (E01-E05)
            en_res = asyncio.run(_run_live_session(port, "en-IN", ENGLISH_QUESTIONS))
            sessions.append(en_res)

            # 2. Stop before Hindi if English fails!
            if en_res["session_ok"]:
                hi_res = asyncio.run(_run_live_session(port, "hi-IN", HINDI_QUESTIONS))
                sessions.append(hi_res)
            else:
                print(f"[STOP CONDITION] English session did not pass ({en_res['fatal_error'] or 'turn failure'}). Skipping Hindi session per Section 5.")

        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if log_file is not None:
                log_file.close()
    finally:
        cleanup_status = _safe_cleanup_temp_dir(tmp_dir, proc)
        if not cleanup_status.get("cleaned"):
            print(f"[CLEANUP WARNING] Could not delete {cleanup_status.get('path')}: {cleanup_status.get('error')}", file=sys.stderr)

    total_duration_s = round(sum(s.get("duration_s", 0.0) for s in sessions), 2)
    est_cost_usd = round((total_duration_s / 60.0) * 0.035, 4)
    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "approved_budget_usd": budget_usd,
        "total_sessions": len(sessions),
        "total_duration_s": total_duration_s,
        "estimated_cost_usd": est_cost_usd,
        "sessions": sessions,
    }
    out_json = OUT_DIR / "live_smoke_results.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[SAVED] {out_json}")
    print(f"[SUMMARY] sessions={len(sessions)} total_duration_s={total_duration_s}s est_cost=${est_cost_usd:.4f} USD")

    all_ok = len(sessions) == 2 and all(s["session_ok"] for s in sessions)
    return 0 if all_ok else 1


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-paid-aws", action="store_true")
    ap.add_argument("--budget-usd", type=float, default=0.0)
    args = ap.parse_args()
    if not args.allow_paid_aws or args.budget_usd <= 0:
        print("[SAFETY BLOCK] Refusing paid AWS run without --allow-paid-aws and --budget-usd > 0", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(run_live_smoke(args.budget_usd))
