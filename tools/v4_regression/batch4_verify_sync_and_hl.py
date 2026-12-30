"""Batch 4 Live Verification: event-driven turn sync + fixed Hinglish STT cities."""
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
from tools.v4_regression.ws_event_sync import drain_until_assistant_final

TS = datetime.now().strftime("%Y%m%d_%H%M%S")
FA_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Final_Acceptance"
IN_DIR = FA_DIR / "Batch3_Audio_In"
OUT_DIR = FA_DIR / f"Batch4_SyncVerify_{TS}"

SAMPLE_RATE = 24000
CHUNK_BYTES = 8192

TURNS = [
    ("B3_HL_CBE", "Coimbatore mein available properties kaun si hain?"),
    ("B3_HL_PUN", "Pune mein swimming pool aur gym wala flat chahiye."),
    ("B3_HL_DEL", "New Delhi mein 4 BHK residential property dikhaiye."),
]


def _free_port() -> int:
    for p in (8201, 8202, 8301, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try: s.bind(("127.0.0.1", p)); return s.getsockname()[1]
            except OSError: continue
    raise RuntimeError("No free port")


def _get(url: str) -> Dict[str, Any]:
    with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=3.0) as r:
        return json.loads(r.read().decode("utf-8"))


def _post(url: str) -> Dict[str, Any]:
    with urllib.request.urlopen(urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"}, method="POST"), timeout=5.0) as r:
        return json.loads(r.read().decode("utf-8"))


async def _run(port: int) -> Dict[str, Any]:
    sinfo = _post(f"http://127.0.0.1:{port}/api/v1/voice/local-test-session")
    assert sinfo.get("driver_mode") == "LIVE"
    sid, tok = sinfo["session_id"], sinfo["token"]
    t0 = time.perf_counter(); rows = []
    async with websockets.connect(f"ws://127.0.0.1:{port}/api/v1/ws/voice/{sid}", open_timeout=15.0, max_size=16 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"type": "auth", "token": tok, "language": "hi-IN", "voice_id": "kiara"}))
        op = await drain_until_assistant_final(ws, first_event_timeout=16.0, trailing_audio_timeout=1.4, max_total=22.0)
        print(f"[OPENING] turn_id={op['turn_id']} final={op['assistant_final_seen']} bytes={len(op['audio'])}")
        for tid, text in TURNS:
            pcm = (IN_DIR / f"{tid}.pcm").read_bytes()
            for off in range(0, len(pcm), CHUNK_BYTES):
                await ws.send(pcm[off : off + CHUNK_BYTES]); await asyncio.sleep(0.13)
            z = b"\x00" * CHUNK_BYTES
            for _ in range(int((2.0 * SAMPLE_RATE * 2) // CHUNK_BYTES)):
                await ws.send(z); await asyncio.sleep(0.09)
            r = await drain_until_assistant_final(ws)
            if r["audio"]:
                with wave.open(str(OUT_DIR / f"{tid}_ai.wav"), "wb") as wf:
                    wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SAMPLE_RATE); wf.writeframes(r["audio"])
            print(f"  [{tid}] turn_id={r['turn_id']} final={r['assistant_final_seen']} tools={[x['tool_name'] for x in r['tools']]} user={r['user']!r} ai={r['ai'][:110]!r}")
            rows.append({"test_id": tid, "input": text, "turn_id": r["turn_id"], "assistant_final_seen": r["assistant_final_seen"], "user": r["user"], "ai": r["ai"], "tools": r["tools"], "audio_bytes": len(r["audio"]), "latency_ms": r["latency_ms"]})
        try: await ws.send(json.dumps({"type": "stop"}))
        except Exception: pass
    dur = round(time.perf_counter() - t0, 2)
    return {"session_id": sid, "duration_s": dur, "est_cost_usd": round((dur / 60.0) * 0.035, 4), "turns": rows}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    src_db = Path(os.environ["TEMP"]) / "bm_v4_acceptance_isolated.sqlite3"
    tmp = Path(tempfile.mkdtemp(prefix="bm_v4_b4_"))
    port = _free_port(); proc = None; log_f = None
    try:
        db_p = tmp / "b4.sqlite3"; shutil.copy2(src_db, db_p)
        env = os.environ.copy()
        env.update({
            "DATABASE_URL": f"sqlite:///{db_p.as_posix()}",
            "USE_MOCK_VOICE": "false", "LIVE_TEST_APPROVED": "true", "DISABLE_AWS_ACCESS": "false",
            "AWS_PROFILE": "realestate-nova", "AWS_REGION": "ap-northeast-1", "BEDROCK_MODEL_ID": "amazon.nova-2-5-sonic",
            "MOCK_OTP_DELIVERY": "true", "OTP_REAL_EMAIL_ENABLED": "false",
            "DEMO_DATASET_MODE": "true", "ILLUSTRATIVE_DEMO_IMAGES": "true", "LOCAL_VOICE_TEST_MODE": "true",
            "ENVIRONMENT": "development", "BRAINMAGIC_EXPECTED_PROJECT_ROOT": str(ROOT), "PYTHONPATH": str(BACKEND_DIR),
        })
        log_f = open(OUT_DIR / "uvicorn_b4.log", "w", encoding="utf-8")
        proc = subprocess.Popen([str(PYTHON_EXE), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=str(BACKEND_DIR), env=env, stdout=log_f, stderr=subprocess.STDOUT)
        for _ in range(40):
            try:
                if _get(f"http://127.0.0.1:{port}/api/v1/health"): break
            except Exception: time.sleep(0.5)
        res = asyncio.run(_run(port))
        (OUT_DIR / "batch4_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[SAVED] dur={res['duration_s']}s est_cost=${res['est_cost_usd']}")
        return 0
    finally:
        cl = cleanup_process_and_temp_dir(tmp, proc, log_f)
        print(f"[SHARED CLEANUP] {cl}")


if __name__ == "__main__":
    raise SystemExit(main())
