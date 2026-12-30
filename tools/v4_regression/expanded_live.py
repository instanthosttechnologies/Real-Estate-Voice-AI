"""Expanded controlled live AWS Nova Sonic regression (EN, HI, Hinglish).

Authorizes max 3 sequential sessions (1 EN, 1 HI, 1 Hinglish):
  - Max 1 concurrent session
  - Max 300s per session (900s combined)
  - 0 automatic retries
  - Mandatory DemoDatasetService preflight (Chennai 2 BHK: 10 no-budget, 0 <=80L, 7 <=1.5Cr)
  - Genuine neural TTS 24kHz s16le mono PCM input
  - Saves actual AI output WAV/PCM per turn under Expanded_Live/Audio_Out/
  - Safe SQLite cleanup WITHOUT ignore_cleanup_errors=True
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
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
EXP_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Expanded_Live"
AUDIO_IN_DIR = EXP_DIR / "Audio_In"
AUDIO_OUT_DIR = EXP_DIR / "Audio_Out"

SAMPLE_RATE = 24000
CHANNELS = 1
SAMPLE_WIDTH = 2
CHUNK_BYTES = 8192
MAX_SESSION_SECONDS = 295.0

EN_TURNS = [
    ("E01", "Hello, can you hear me?"),
    ("E02", "I am looking for a two-bedroom apartment in Chennai."),
    ("E03", "My budget is 80 lakh rupees."),
    ("E04", "What is the minimum budget required for a matching apartment?"),
    ("E05", "Increase my budget to 1 crore 50 lakh rupees."),
    ("E06", "Tell me about the first matching property."),
    ("E07", "Does this property have covered car parking?"),
    ("E08", "What other amenities are available?"),
    ("E09", "Where exactly is this property located?"),
    ("E10", "I would like to book an appointment for tomorrow morning at 10."),
]

HI_TURNS = [
    ("H01", "नमस्ते, क्या आप हिंदी में बात कर सकते हैं?"),
    ("H02", "मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।"),
    ("H03", "मेरा बजट अस्सी लाख रुपये है।"),
    ("H04", "इसके लिए कम से कम कितना बजट चाहिए?"),
    ("H05", "मेरा बजट बढ़ाकर डेढ़ करोड़ रुपये कर दीजिए।"),
    ("H06", "पहली प्रॉपर्टी के बारे में विस्तार से बताइए।"),
    ("H07", "क्या इस प्रॉपर्टी में कार पार्किंग है?"),
    ("H08", "यहाँ और कौन-कौन सी सुविधाएँ उपलब्ध हैं?"),
    ("H09", "यह प्रॉपर्टी कहाँ स्थित है?"),
    ("H10", "मैं कल सुबह दस बजे साइट विजिट बुक करना चाहता हूँ।"),
]

HL_TURNS = [
    ("HL01", "Mujhe Chennai mein 2 BHK apartment chahiye."),
    ("HL02", "Mera budget 80 lakhs hai."),
    ("HL03", "Minimum budget kitna hona chahiye?"),
    ("HL04", "Mera budget 1 crore 50 lakhs kar dijiye."),
    ("HL05", "First matching property ke baare mein details bataiye."),
    ("HL06", "Is property mein covered car parking available hai?"),
    ("HL07", "Iske nearby schools aur hospitals hain?"),
    ("HL08", "Kal morning 10 baje site visit book karna hai."),
]


def _pick_free_port(preferred: int = 8201) -> int:
    for p in (preferred, 8202, 8203, 8301, 8401, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free loopback port available")


def _save_audio(pcm_bytes: bytes, stem: str) -> Dict[str, Any]:
    AUDIO_OUT_DIR.mkdir(parents=True, exist_ok=True)
    pcm_p = AUDIO_OUT_DIR / f"{stem}.pcm"
    wav_p = AUDIO_OUT_DIR / f"{stem}.wav"
    pcm_p.write_bytes(pcm_bytes)
    with wave.open(str(wav_p), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm_bytes)
    return {
        "pcm_path": str(pcm_p),
        "wav_path": str(wav_p),
        "bytes": len(pcm_bytes),
        "duration_s": round(len(pcm_bytes) / float(SAMPLE_RATE * SAMPLE_WIDTH), 3),
    }


def _http_get_json(url: str, timeout: float = 5.0) -> Dict[str, Any]:
    with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _http_post_json(url: str, timeout: float = 5.0) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


async def _drain(ws: Any, first_timeout: float = 16.0, idle_timeout: float = 3.0, max_total: float = 28.0) -> Dict[str, Any]:
    t0 = time.perf_counter()
    got = False
    first_ms: float | None = None
    user_parts: List[str] = []
    ai_parts: List[str] = []
    tools: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    etypes: List[str] = []
    audio = bytearray()

    while (time.perf_counter() - t0) < max_total:
        to = idle_timeout if got else min(first_timeout, max_total - (time.perf_counter() - t0))
        if to <= 0.1:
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
            if not got:
                got = True
                first_ms = (time.perf_counter() - t0) * 1000.0
            continue
        try:
            obj = json.loads(msg)
        except json.JSONDecodeError:
            continue
        et = str(obj.get("type") or "")
        etypes.append(et)
        if et in ("transcript_delta", "transcript"):
            role = str(obj.get("role") or "").lower()
            delta = str(obj.get("delta") or obj.get("text") or obj.get("content") or "")
            if role == "user" and delta.strip():
                user_parts.append(delta.strip())
            elif role == "assistant" and delta.strip():
                ai_parts.append(delta.strip())
                if not got:
                    got = True
                    first_ms = (time.perf_counter() - t0) * 1000.0
        elif et.startswith("tool_call"):
            tools.append({"type": et, "tool_name": obj.get("tool_name"), "success": obj.get("success")})
        elif et in ("error", "session_ended"):
            errors.append({"type": et, "message": str(obj.get("message") or obj.get("reason") or "")})
            break

    return {
        "user_transcript": " ".join(user_parts).strip(),
        "ai_transcript": " ".join(ai_parts).strip(),
        "audio_bytes": bytes(audio),
        "tool_events": tools,
        "error_events": errors,
        "event_types": etypes,
        "latency_ms": round(first_ms if first_ms is not None else (time.perf_counter() - t0) * 1000.0, 1),
    }


async def _run_session(port: int, label: str, lang: str, voice_id: str, turns_spec: List[tuple[str, str]]) -> Dict[str, Any]:
    sinfo = _http_post_json(f"http://127.0.0.1:{port}/api/v1/voice/local-test-session")
    if sinfo.get("driver_mode") != "LIVE":
        raise RuntimeError(f"ABORT: Expected LIVE driver_mode, got {sinfo.get('driver_mode')}")
    sess_id = sinfo["session_id"]
    tok = sinfo["token"]
    ws_url = f"ws://127.0.0.1:{port}/api/v1/ws/voice/{sess_id}"
    started = datetime.now(timezone.utc).isoformat()
    t_start = time.perf_counter()
    results: List[Dict[str, Any]] = []
    fatal = ""

    print(f"\n[SESSION {label}] lang={lang} voice={voice_id} session={sess_id}")
    async with websockets.connect(ws_url, open_timeout=15.0, max_size=16 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"type": "auth", "token": tok, "language": lang, "voice_id": voice_id}))
        opening = await _drain(ws, first_timeout=18.0, idle_timeout=2.5, max_total=22.0)
        if opening["audio_bytes"]:
            _save_audio(opening["audio_bytes"], f"{label}_opening")
        print(f"  [OPENING] bytes={len(opening['audio_bytes'])} errors={opening['error_events']}")
        if any(e.get("type") == "error" for e in opening["error_events"]):
            fatal = f"Opening error: {opening['error_events']}"
        else:
            for tid, text in turns_spec:
                if (time.perf_counter() - t_start) >= MAX_SESSION_SECONDS:
                    fatal = f"Session timeout reached at {tid}"
                    break
                pcm_p = AUDIO_IN_DIR / f"{tid}.pcm"
                pcm = pcm_p.read_bytes()
                for off in range(0, len(pcm), CHUNK_BYTES):
                    await ws.send(pcm[off : off + CHUNK_BYTES])
                    await asyncio.sleep(0.13)
                # 2.0s silence for end-of-utterance detection
                sil_chunks = int((2.0 * SAMPLE_RATE * SAMPLE_WIDTH) // CHUNK_BYTES)
                zero = b"\x00" * CHUNK_BYTES
                for _ in range(sil_chunks):
                    await ws.send(zero)
                    await asyncio.sleep(0.09)
                r = await _drain(ws, first_timeout=18.0, idle_timeout=3.0, max_total=26.0)
                am = _save_audio(r["audio_bytes"], f"{tid}_ai_response") if r["audio_bytes"] else {"bytes": 0, "duration_s": 0.0}
                print(f"  [{tid}] lat={r['latency_ms']}ms user='{r['user_transcript'][:55]}' ai='{r['ai_transcript'][:75]}' out={am['bytes']}B ({am['duration_s']}s) tools={[t['tool_name'] for t in r['tool_events']]} err={r['error_events']}")
                results.append({
                    "test_id": tid,
                    "turn_id": f"{label}_{tid}",
                    "language": lang,
                    "customer_input": text,
                    "input_audio_pcm": str(pcm_p),
                    "recognized_user_transcript": r["user_transcript"],
                    "ai_response_transcript": r["ai_transcript"],
                    "ai_response_audio": am,
                    "tool_events": r["tool_events"],
                    "error_events": r["error_events"],
                    "latency_ms": r["latency_ms"],
                    "provider_ok": bool(r["ai_transcript"] or am["bytes"] > 0) and not any(e.get("type") == "error" for e in r["error_events"]),
                })
                if any(e.get("type") in ("error", "session_ended") for e in r["error_events"]):
                    fatal = f"{tid}: {r['error_events']}"
                    break
        try:
            await ws.send(json.dumps({"type": "stop"}))
        except Exception:
            pass

    dur = round(time.perf_counter() - t_start, 2)
    return {
        "label": label,
        "session_id": sess_id,
        "language": lang,
        "voice_id": voice_id,
        "started_at": started,
        "ended_at": datetime.now(timezone.utc).isoformat(),
        "duration_s": dur,
        "planned_turns": len(turns_spec),
        "executed_turns": len(results),
        "fatal_error": fatal,
        "turns": results,
    }


def _preflight_demo_dataset() -> Dict[str, Any]:
    sys.path.insert(0, str(BACKEND_DIR))
    os.environ["DEMO_DATASET_MODE"] = "true"
    os.environ["ILLUSTRATIVE_DEMO_IMAGES"] = "true"
    os.environ["BRAINMAGIC_EXPECTED_PROJECT_ROOT"] = str(ROOT)
    from app.services.real_estate.demo_dataset import DemoDatasetService
    svc = DemoDatasetService.get_instance()
    r0 = svc.search_properties(city="Chennai", property_type="apartment", bhk=2, limit=20)
    r80 = svc.search_properties(city="Chennai", property_type="apartment", bhk=2, max_budget=8000000, limit=20)
    r150 = svc.search_properties(city="Chennai", property_type="apartment", bhk=2, max_budget=15000000, limit=20)
    res = {"total_projects": len(svc.projects), "no_budget": len(r0), "le_80l": len(r80), "le_150l": len(r150)}
    if res["no_budget"] != 10 or res["le_80l"] != 0 or res["le_150l"] != 7:
        raise RuntimeError(f"PREFLIGHT FAILED: Unexpected search counts {res}")
    return res


def main() -> int:
    EXP_DIR.mkdir(parents=True, exist_ok=True)
    AUDIO_OUT_DIR.mkdir(parents=True, exist_ok=True)

    pre = _preflight_demo_dataset()
    print(f"[PREFLIGHT OK] {json.dumps(pre)}")

    src_db = Path(os.environ["TEMP"]) / "bm_v4_acceptance_isolated.sqlite3"
    tmp_dir = Path(tempfile.mkdtemp(prefix="bm_v4_expanded_"))
    proc = None
    log_f = None
    port = _pick_free_port(8201)
    sessions: List[Dict[str, Any]] = []

    try:
        db_p = tmp_dir / "expanded_live.sqlite3"
        shutil.copy2(src_db, db_p)
        env = os.environ.copy()
        env.update({
            "DATABASE_URL": f"sqlite:///{db_p.as_posix()}",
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
        log_path = EXP_DIR / "uvicorn_expanded_live.log"
        log_f = open(log_path, "w", encoding="utf-8")
        proc = subprocess.Popen(
            [str(PYTHON_EXE), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "info"],
            cwd=str(BACKEND_DIR), env=env, stdout=log_f, stderr=subprocess.STDOUT,
        )
        ok = False
        for _ in range(40):
            if proc.poll() is not None:
                raise RuntimeError(f"uvicorn exited prematurely ({proc.returncode})")
            try:
                if _http_get_json(f"http://127.0.0.1:{port}/api/v1/health", timeout=2.0):
                    ok = True
                    break
            except Exception:
                time.sleep(0.5)
        if not ok:
            raise RuntimeError("Backend did not become healthy")

        for label, lang, voice, spec in [
            ("EN", "en-IN", "matthew", EN_TURNS),
            ("HI", "hi-IN", "kiara", HI_TURNS),
            ("HL", "hi-IN", "kiara", HL_TURNS),
        ]:
            sres = asyncio.run(_run_session(port, label, lang, voice, spec))
            sessions.append(sres)
            if sres["fatal_error"]:
                print(f"[STOP] Session {label} fatal error: {sres['fatal_error']}")
                break
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        if log_f is not None:
            log_f.close()
        cleanup_err = ""
        for _ in range(5):
            try:
                if tmp_dir.exists():
                    shutil.rmtree(tmp_dir)
                cleanup_err = ""
                break
            except OSError as exc:
                cleanup_err = str(exc)
                time.sleep(0.4)
        print(f"[CLEANUP] cleaned={not cleanup_err} err='{cleanup_err}'")

    total_dur = round(sum(s["duration_s"] for s in sessions), 2)
    est_cost = round((total_dur / 60.0) * 0.035, 4)
    out = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "preflight": pre,
        "total_sessions": len(sessions),
        "total_duration_s": total_dur,
        "estimated_cost_usd": est_cost,
        "sessions": sessions,
    }
    out_p = EXP_DIR / "expanded_live_results.json"
    out_p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[SAVED] {out_p} sessions={len(sessions)} dur={total_dur}s est_cost=${est_cost:.4f}")
    return 0 if all(not s["fatal_error"] for s in sessions) else 1


if __name__ == "__main__":
    raise SystemExit(main())
