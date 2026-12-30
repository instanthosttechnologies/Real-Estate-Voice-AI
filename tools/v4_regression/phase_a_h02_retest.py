"""Phase A Focused Live Retest for Hindi H02 (uses existing authorized budget, ~$0.03-$0.04)."""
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
EXP_IN = ROOT / "V4_Verification" / "Automated_Regression" / "Expanded_Live" / "Audio_In"
FA_IN = ROOT / "V4_Verification" / "Automated_Regression" / "Final_Acceptance" / "Audio_In"
TS = datetime.now().strftime("%Y%m%d_%H%M%S")
OUT_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Final_Acceptance" / f"PhaseA_H02_Retest_{TS}"

SAMPLE_RATE = 24000
CHUNK_BYTES = 8192

TURNS = [
    ("H02", EXP_IN / "H02.pcm", "मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।"),
    ("B1_HI_3BHK", FA_IN / "B1_HI_3BHK.pcm", "मुझे चेन्नई में डेढ़ करोड़ रुपये के अंदर तीन बेडरूम का फ्लैट दिखाइए।"),
    ("H06", EXP_IN / "H06.pcm", "पहली प्रॉपर्टी के बारे में विस्तार से बताइए।"),
]


def _free_port() -> int:
    for p in (8201, 8202, 8301, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free port")


def _save_wav(pcm: bytes, stem: str) -> int:
    (OUT_DIR / f"{stem}.pcm").write_bytes(pcm)
    with wave.open(str(OUT_DIR / f"{stem}.wav"), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)
    return len(pcm)


def _get(url: str) -> Dict[str, Any]:
    with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=3.0) as r:
        return json.loads(r.read().decode("utf-8"))


def _post(url: str) -> Dict[str, Any]:
    with urllib.request.urlopen(urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"}, method="POST"), timeout=5.0) as r:
        return json.loads(r.read().decode("utf-8"))


async def _drain(ws: Any, first_t: float = 16.0, idle_t: float = 3.0, max_t: float = 28.0) -> Dict[str, Any]:
    t0 = time.perf_counter()
    got = False
    ai_parts: List[str] = []
    user_parts: List[str] = []
    tools: List[str] = []
    audio = bytearray()
    while (time.perf_counter() - t0) < max_t:
        to = idle_t if got else min(first_t, max_t - (time.perf_counter() - t0))
        if to <= 0.1:
            break
        try:
            msg = await asyncio.wait_for(ws.recv(), timeout=to)
        except asyncio.TimeoutError:
            break
        if isinstance(msg, bytes):
            audio.extend(msg)
            got = True
            continue
        obj = json.loads(msg)
        et = str(obj.get("type") or "")
        if et in ("transcript_delta", "transcript"):
            r = str(obj.get("role") or "").lower()
            d = str(obj.get("delta") or obj.get("text") or "")
            if r == "user" and d.strip():
                user_parts.append(d.strip())
            elif r == "assistant" and d.strip():
                ai_parts.append(d.strip())
                got = True
        elif et.startswith("tool_call") and obj.get("tool_name"):
            tools.append(str(obj.get("tool_name")))
        elif et in ("error", "session_ended"):
            break
    return {
        "user": " ".join(user_parts),
        "ai": " ".join(ai_parts),
        "tools": tools,
        "audio": bytes(audio),
    }


async def _run(port: int) -> Dict[str, Any]:
    sinfo = _post(f"http://127.0.0.1:{port}/api/v1/voice/local-test-session")
    assert sinfo.get("driver_mode") == "LIVE"
    sid, tok = sinfo["session_id"], sinfo["token"]
    t0 = time.perf_counter()
    rows = []
    async with websockets.connect(f"ws://127.0.0.1:{port}/api/v1/ws/voice/{sid}", open_timeout=15.0, max_size=16 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"type": "auth", "token": tok, "language": "hi-IN", "voice_id": "kiara"}))
        op = await _drain(ws, first_t=16.0, idle_t=2.5, max_t=20.0)
        if op["audio"]:
            _save_wav(op["audio"], "opening")
        for tid, pcm_p, text in TURNS:
            pcm = pcm_p.read_bytes()
            for off in range(0, len(pcm), CHUNK_BYTES):
                await ws.send(pcm[off : off + CHUNK_BYTES])
                await asyncio.sleep(0.13)
            z = b"\x00" * CHUNK_BYTES
            for _ in range(int((2.0 * SAMPLE_RATE * 2) // CHUNK_BYTES)):
                await ws.send(z)
                await asyncio.sleep(0.09)
            r = await _drain(ws)
            ab = _save_wav(r["audio"], f"{tid}_ai") if r["audio"] else 0
            redundant = ("वाणिज्यिक" in r["ai"] or "औद्योगिक" in r["ai"] or "commercial" in r["ai"].lower())
            print(f"  [{tid}] tools={r['tools']} redundant_cat={redundant} out={ab}B ai='{r['ai'][:120]}'")
            rows.append({"test_id": tid, "input": text, "user": r["user"], "ai": r["ai"], "tools": r["tools"], "audio_bytes": ab, "redundant_category_question": redundant})
        try:
            await ws.send(json.dumps({"type": "stop"}))
        except Exception:
            pass
    dur = round(time.perf_counter() - t0, 2)
    return {"session_id": sid, "duration_s": dur, "est_cost_usd": round((dur / 60.0) * 0.035, 4), "turns": rows}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    src_db = Path(os.environ["TEMP"]) / "bm_v4_acceptance_isolated.sqlite3"
    tmp = Path(tempfile.mkdtemp(prefix="bm_v4_h02_"))
    port = _free_port()
    proc = None
    log_f = None
    try:
        db_p = tmp / "h02.sqlite3"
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
            "PYTHONPATH": str(BACKEND_DIR),
        })
        log_f = open(OUT_DIR / "uvicorn_h02.log", "w", encoding="utf-8")
        proc = subprocess.Popen([str(PYTHON_EXE), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=str(BACKEND_DIR), env=env, stdout=log_f, stderr=subprocess.STDOUT)
        for _ in range(40):
            try:
                if _get(f"http://127.0.0.1:{port}/api/v1/health"):
                    break
            except Exception:
                time.sleep(0.5)
        res = asyncio.run(_run(port))
        (OUT_DIR / "h02_retest_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[SAVED] {OUT_DIR / 'h02_retest_results.json'} dur={res['duration_s']}s est=${res['est_cost_usd']}")
        return 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        if log_f is not None:
            log_f.close()
        shutil.rmtree(tmp)
        print(f"[CLEANUP] cleaned={not tmp.exists()}")


if __name__ == "__main__":
    raise SystemExit(main())
