"""Batch 3 Live Multi-City Regression (Hyderabad, Coimbatore, Mumbai, Pune, New Delhi x 3 langs).

15 brand-new scenarios (5 EN + 5 HI + 5 HL). Uses shared cleanup.py, NO real emails,
max 1 concurrent, max 300s/session, 0 retries, generous idle gap to avoid turn overlap.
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
sys.path.insert(0, str(ROOT))
from tools.v4_regression.cleanup import cleanup_process_and_temp_dir

TS = datetime.now().strftime("%Y%m%d_%H%M%S")
FA_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Final_Acceptance"
IN_DIR = FA_DIR / "Batch3_Audio_In"
OUT_DIR = FA_DIR / f"Batch3_Live_{TS}"

SAMPLE_RATE = 24000
CHUNK_BYTES = 8192

SESSIONS = [
    ("B3_EN", "en-IN", "matthew", [
        ("B3_EN_HYD", "Show me 3 BHK apartments in Hyderabad."),
        ("B3_EN_CBE", "Do you have any properties available in Coimbatore?"),
        ("B3_EN_MUM", "What is the starting price for apartments in Mumbai?"),
        ("B3_EN_PUN", "Show me options in Pune with swimming pool and gym."),
        ("B3_EN_DEL", "Do you have 4 BHK residential properties in New Delhi?"),
    ]),
    ("B3_HI", "hi-IN", "kiara", [
        ("B3_HI_HYD", "हैदराबाद में तीन बेडरूम के अपार्टमेंट दिखाइए।"),
        ("B3_HI_CBE", "कोयंबटूर में कौन सी प्रॉपर्टी उपलब्ध हैं?"),
        ("B3_HI_MUM", "मुंबई में अपार्टमेंट की शुरुआती कीमत कितनी है?"),
        ("B3_HI_PUN", "पुणे में स्विमिंग पूल और जिम वाला घर दिखाइए।"),
        ("B3_HI_DEL", "नई दिल्ली में चार बेडरूम प्रॉपर्टी बताइए।"),
    ]),
    ("B3_HL", "hi-IN", "kiara", [
        ("B3_HL_HYD", "Hyderabad mein 3 BHK flat options dikhao."),
        ("B3_HL_CBE", "Coimbatore mein available properties kaun si hain?"),
        ("B3_HL_MUM", "Mumbai mein apartment ka starting price kya hai?"),
        ("B3_HL_PUN", "Pune mein swimming pool aur gym wala flat chahiye."),
        ("B3_HL_DEL", "New Delhi mein 4 BHK residential property dikhaiye."),
    ]),
]


def _free_port() -> int:
    for p in (8201, 8202, 8301, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try: s.bind(("127.0.0.1", p)); return s.getsockname()[1]
            except OSError: continue
    raise RuntimeError("No free port")


def _save_wav(pcm: bytes, stem: str) -> int:
    (OUT_DIR / f"{stem}.pcm").write_bytes(pcm)
    with wave.open(str(OUT_DIR / f"{stem}.wav"), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SAMPLE_RATE); wf.writeframes(pcm)
    return len(pcm)


def _get(url: str) -> Dict[str, Any]:
    with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=3.0) as r:
        return json.loads(r.read().decode("utf-8"))


def _post(url: str) -> Dict[str, Any]:
    with urllib.request.urlopen(urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"}, method="POST"), timeout=5.0) as r:
        return json.loads(r.read().decode("utf-8"))


async def _drain(ws: Any, first_t: float = 18.0, idle_t: float = 4.2, max_t: float = 34.0) -> Dict[str, Any]:
    t0 = time.perf_counter(); got = False; ai_p: List[str] = []; u_p: List[str] = []; tools: List[str] = []; audio = bytearray(); errs: List[str] = []
    while (time.perf_counter() - t0) < max_t:
        to = idle_t if got else min(first_t, max_t - (time.perf_counter() - t0))
        if to <= 0.1: break
        try: msg = await asyncio.wait_for(ws.recv(), timeout=to)
        except asyncio.TimeoutError: break
        except Exception as e: errs.append(str(e)); break
        if isinstance(msg, bytes): audio.extend(msg); got = True; continue
        obj = json.loads(msg); et = str(obj.get("type") or "")
        if et in ("transcript_delta", "transcript"):
            role = str(obj.get("role") or "").lower(); d = str(obj.get("delta") or obj.get("text") or "")
            if role == "user" and d.strip(): u_p.append(d.strip())
            elif role == "assistant" and d.strip(): ai_p.append(d.strip()); got = True
        elif et.startswith("tool_call") and obj.get("tool_name"): tools.append(str(obj.get("tool_name")))
        elif et in ("error", "session_ended"): errs.append(et); break
    return {"user": " ".join(u_p), "ai": " ".join(ai_p), "tools": tools, "audio": bytes(audio), "errors": errs}


async def _run_one(port: int, label: str, lang: str, voice: str, spec: List[tuple[str, str]]) -> Dict[str, Any]:
    sinfo = _post(f"http://127.0.0.1:{port}/api/v1/voice/local-test-session")
    assert sinfo.get("driver_mode") == "LIVE"
    sid, tok = sinfo["session_id"], sinfo["token"]
    t0 = time.perf_counter(); rows = []
    print(f"\n[SESSION {label}] lang={lang} voice={voice}")
    async with websockets.connect(f"ws://127.0.0.1:{port}/api/v1/ws/voice/{sid}", open_timeout=15.0, max_size=16 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"type": "auth", "token": tok, "language": lang, "voice_id": voice}))
        op = await _drain(ws, first_t=16.0, idle_t=3.0, max_t=22.0)
        if op["audio"]: _save_wav(op["audio"], f"{label}_opening")
        for tid, text in spec:
            pcm = (IN_DIR / f"{tid}.pcm").read_bytes()
            for off in range(0, len(pcm), CHUNK_BYTES):
                await ws.send(pcm[off : off + CHUNK_BYTES]); await asyncio.sleep(0.13)
            z = b"\x00" * CHUNK_BYTES
            for _ in range(int((2.2 * SAMPLE_RATE * 2) // CHUNK_BYTES)):
                await ws.send(z); await asyncio.sleep(0.09)
            r = await _drain(ws)
            ab = _save_wav(r["audio"], f"{tid}_ai") if r["audio"] else 0
            print(f"  [{tid}] tools={r['tools']} out={ab}B err={r['errors']} ai='{r['ai'][:95]}'")
            rows.append({"test_id": tid, "language": lang, "input": text, "user": r["user"], "ai": r["ai"], "tools": r["tools"], "audio_bytes": ab, "errors": r["errors"], "provider_ok": bool(r["ai"] or ab > 0) and not r["errors"]})
        try: await ws.send(json.dumps({"type": "stop"}))
        except Exception: pass
    dur = round(time.perf_counter() - t0, 2)
    return {"label": label, "session_id": sid, "language": lang, "duration_s": dur, "est_cost_usd": round((dur / 60.0) * 0.035, 4), "turns": rows}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    src_db = Path(os.environ["TEMP"]) / "bm_v4_acceptance_isolated.sqlite3"
    tmp = Path(tempfile.mkdtemp(prefix="bm_v4_b3_"))
    port = _free_port(); proc = None; log_f = None; sessions = []
    try:
        db_p = tmp / "b3.sqlite3"; shutil.copy2(src_db, db_p)
        env = os.environ.copy()
        env.update({
            "DATABASE_URL": f"sqlite:///{db_p.as_posix()}",
            "USE_MOCK_VOICE": "false", "LIVE_TEST_APPROVED": "true", "DISABLE_AWS_ACCESS": "false",
            "AWS_PROFILE": "realestate-nova", "AWS_REGION": "ap-northeast-1", "BEDROCK_MODEL_ID": "amazon.nova-2-5-sonic",
            "MOCK_OTP_DELIVERY": "true", "OTP_REAL_EMAIL_ENABLED": "false",
            "DEMO_DATASET_MODE": "true", "ILLUSTRATIVE_DEMO_IMAGES": "true", "LOCAL_VOICE_TEST_MODE": "true",
            "ENVIRONMENT": "development", "BRAINMAGIC_EXPECTED_PROJECT_ROOT": str(ROOT), "PYTHONPATH": str(BACKEND_DIR),
        })
        log_f = open(OUT_DIR / "uvicorn_batch3.log", "w", encoding="utf-8")
        proc = subprocess.Popen([str(PYTHON_EXE), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=str(BACKEND_DIR), env=env, stdout=log_f, stderr=subprocess.STDOUT)
        for _ in range(40):
            try:
                if _get(f"http://127.0.0.1:{port}/api/v1/health"): break
            except Exception: time.sleep(0.5)
        for label, lang, voice, spec in SESSIONS:
            sessions.append(asyncio.run(_run_one(port, label, lang, voice, spec)))
    finally:
        cl = cleanup_process_and_temp_dir(tmp, proc, log_f)
        print(f"[SHARED CLEANUP] {cl}")

    td = round(sum(s["duration_s"] for s in sessions), 2)
    tc = round(sum(s["est_cost_usd"] for s in sessions), 4)
    out = {"timestamp": datetime.now(timezone.utc).isoformat(), "total_sessions": len(sessions), "total_duration_s": td, "est_cost_usd": tc, "sessions": sessions}
    (OUT_DIR / "batch3_live_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SAVED] {OUT_DIR / 'batch3_live_results.json'} dur={td}s est_cost=${tc:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
