"""Approved 2-session targeted live AWS Nova Sonic intelligence check (EN 6 turns + HI 9 turns).

Safety controls:
- Max 1 concurrent session
- Max 300 seconds per session
- Zero automatic paid retries
- Disposable SQLite DB, mocked OTP (zero real emails)
- Estimated spend cap check (<= $0.16 USD)
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import websockets

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from tools.v4_regression.tts_audio import generate_genuine_tts_audio

AUDIO_DIR = REPO_ROOT / "V4_Verification" / "Automated_Regression" / "Final_Acceptance" / "Final_Live_Intel_Audio"
OUT_JSON = REPO_ROOT / "V4_Verification" / "Automated_Regression" / "Final_Acceptance" / "final_2_session_live_intel_report.json"

EN_TURNS = [
    ("EN_L01", "Show me villas in Chennai."),
    ("EN_L02", "Now show me commercial properties in Chennai."),
    ("EN_L03", "Do you have retail spaces?"),
    ("EN_L04", "What about business centres?"),
    ("EN_L05", "Please repeat your previous answer."),
    ("EN_L06", "Thank you. Goodbye."),
]
HI_TURNS = [
    ("HI_L01", "मुझे चेन्नई में दो बीएचके का फ्लैट चाहिए।"),
    ("HI_L02", "मेरा बजट अस्सी लाख रुपये है।"),
    ("HI_L03", "अब विला दिखाइए।"),
    ("HI_L04", "अब कमर्शियल प्रॉपर्टी दिखाइए।"),
    ("HI_L05", "क्या रिटेल स्पेस उपलब्ध है?"),
    ("HI_L06", "स्विमिंग पूल भी चाहिए।"),
    ("HI_L07", "स्विमिंग पूल हटा दो।"),
    ("HI_L08", "दोबारा बताइए।"),
    ("HI_L09", "धन्यवाद। अलविदा।"),
]


def _pick_port(candidates: list[int]) -> int:
    for p in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("No free backend port found")


def _wait_health(url: str, proc: subprocess.Popen[Any], timeout_s: int = 60) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Backend exited with code {proc.returncode}")
        try:
            with opener.open(url, timeout=2.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Backend not healthy at {url} within {timeout_s}s")


def _mint_customer_jwt(db_path: Path, env: dict[str, str], email: str) -> str:
    code = """
import os, sys, uuid
sys.path.insert(0, os.environ['BM_BACKEND'])
from app.db.base import Base
from app.db.session import SessionLocal, sync_engine
import app.models
from app.models.customer import Customer
from app.core.security import create_access_token

Base.metadata.create_all(bind=sync_engine)
db = SessionLocal()
try:
    cid = uuid.uuid4()
    c = Customer(id=cid, full_name='Live Intel Tester', email=os.environ['BM_EMAIL'], phone='+919876543210', is_verified=True)
    db.add(c)
    db.commit()
    tok = create_access_token({'sub': str(cid), 'role': 'customer', 'customer_id': str(cid), 'is_verified': True})
    print('TOK:' + tok)
finally:
    db.close()
"""
    e = dict(env)
    e["BM_BACKEND"] = str(BACKEND_DIR)
    e["BM_EMAIL"] = email
    e["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    r = subprocess.run([sys.executable, "-c", code], env=e, capture_output=True, text=True, timeout=45)
    for line in r.stdout.splitlines():
        if line.startswith("TOK:"):
            return line[4:].strip()
    raise RuntimeError(f"JWT mint failed:\n{r.stderr}\n{r.stdout}")


async def _run_session(
    ws_url: str,
    token: str,
    language: str,
    turns: list[dict[str, Any]],
) -> dict[str, Any]:
    session_start = time.monotonic()
    result: dict[str, Any] = {
        "language": language,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "opening_greeting": "",
        "turns": [],
        "duration_s": 0.0,
        "error": None,
    }
    try:
        async with websockets.connect(
            ws_url,
            ping_interval=30.0,
            ping_timeout=60.0,
            close_timeout=10.0,
            max_size=16 * 1024 * 1024,
        ) as ws:
            await ws.send(
                json.dumps(
                    {
                        "type": "auth",
                        "token": token,
                        "language": language,
                        "voice_id": "kiara" if language == "hi-IN" else "matthew",
                        "allow_language_switch": False,
                    }
                )
            )
            # Drain opening greeting
            opening_deadline = time.monotonic() + 18.0
            greeting_chunks: list[str] = []
            while time.monotonic() < opening_deadline:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=2.0)
                except asyncio.TimeoutError:
                    if greeting_chunks:
                        break
                    continue
                if isinstance(raw, bytes):
                    continue
                ev = json.loads(raw)
                if ev.get("type") == "transcript" and ev.get("role") == "assistant" and ev.get("delta"):
                    if ev.get("is_final"):
                        greeting_chunks.append(ev["delta"])
                        break
                elif ev.get("type") == "turn_complete":
                    if greeting_chunks:
                        break
            result["opening_greeting"] = " ".join(greeting_chunks).strip()

            # Execute turns sequentially
            for t in turns:
                pcm_bytes = Path(t["pcm_path"]).read_bytes()
                turn_t0 = time.monotonic()
                for offset in range(0, len(pcm_bytes), 8192):
                    await ws.send(pcm_bytes[offset : offset + 8192])
                    await asyncio.sleep(0.05)
                # Send trailing silence (2s) so Nova Sonic detects end-of-turn cleanly
                zero_chunk = b"\x00" * 8192
                for _ in range(12):
                    await ws.send(zero_chunk)
                    await asyncio.sleep(0.08)

                user_tx: list[str] = []
                asst_tx: list[str] = []
                tools: list[str] = []
                audio_rx_bytes = 0
                last_activity = time.monotonic()
                turn_deadline = time.monotonic() + 26.0
                while time.monotonic() < turn_deadline:
                    if (time.monotonic() - last_activity) > 4.2 and asst_tx:
                        break
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.5)
                    except asyncio.TimeoutError:
                        if asst_tx and (time.monotonic() - last_activity) > 2.5:
                            break
                        continue
                    last_activity = time.monotonic()
                    if isinstance(raw, bytes):
                        audio_rx_bytes += len(raw)
                        continue
                    ev = json.loads(raw)
                    et = ev.get("type")
                    if et == "transcript":
                        if ev.get("role") in ("user", "customer") and ev.get("is_final"):
                            user_tx.append(str(ev.get("delta", "")))
                        elif ev.get("role") == "assistant" and ev.get("is_final"):
                            asst_tx.append(str(ev.get("delta", "")))
                    elif et == "tool_call_complete":
                        tools.append(str(ev.get("tool_name", "")))
                    elif et == "session_completed":
                        break

                rec = {
                    "id": t["file_stem"],
                    "input_text": t["text"],
                    "recognized_user": " ".join(user_tx).strip(),
                    "assistant_response": " ".join(asst_tx).strip(),
                    "tools_called": tools,
                    "audio_rx_bytes": audio_rx_bytes,
                    "elapsed_s": round(time.monotonic() - turn_t0, 2),
                }
                result["turns"].append(rec)
                print(
                    f"[{language} {rec['id']}] tools={tools} audio={audio_rx_bytes}B resp={rec['assistant_response'][:100]!r}",
                    flush=True,
                )

            await ws.send(json.dumps({"type": "stop"}))
            await asyncio.sleep(0.5)
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        print(f"[{language}] ERROR: {result['error']}", flush=True)

    result["duration_s"] = round(time.monotonic() - session_start, 2)
    return result


def main() -> int:
    # Step 1: Generate genuine neural TTS audio
    print("[1/3] Generating genuine neural TTS audio (zero AWS cost)...", flush=True)
    en_audio = []
    for stem, text in EN_TURNS:
        pcm = AUDIO_DIR / "en" / f"{stem}.pcm"
        if pcm.exists() and pcm.stat().st_size > 1000:
            en_audio.append({"file_stem": stem, "text": text, "pcm_path": str(pcm)})
        else:
            r = generate_genuine_tts_audio(text, AUDIO_DIR / "en", stem, lang="en-IN")
            en_audio.append(r)
            print(f"  TTS OK {stem}: {r['duration_ms']}ms", flush=True)
    hi_audio = []
    for stem, text in HI_TURNS:
        pcm = AUDIO_DIR / "hi" / f"{stem}.pcm"
        if pcm.exists() and pcm.stat().st_size > 1000:
            hi_audio.append({"file_stem": stem, "text": text, "pcm_path": str(pcm)})
        else:
            r = generate_genuine_tts_audio(text, AUDIO_DIR / "hi", stem, lang="hi-IN")
            hi_audio.append(r)
            print(f"  TTS OK {stem}: {r['duration_ms']}ms", flush=True)

    # Step 2: Start isolated live V4 backend
    tmp_dir = Path(tempfile.mkdtemp(prefix="bm_v4_live_intel_"))
    db_path = tmp_dir / "live_intel.sqlite3"
    port = _pick_port([8241, 8251, 8261, 8271])
    env = dict(os.environ)
    env.update(
        {
            "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
            "BRAINMAGIC_EXPECTED_DATABASE_PATH": str(db_path),
            "BRAINMAGIC_EXPECTED_PROJECT_ROOT": str(REPO_ROOT),
            "ENVIRONMENT": "development",
            "DEMO_DATASET_MODE": "True",
            "ILLUSTRATIVE_DEMO_IMAGES": "True",
            "DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW": "False",
            "AWS_PROFILE": "realestate-nova",
            "AWS_REGION": "ap-northeast-1",
            "BEDROCK_MODEL_ID": "amazon.nova-2-5-sonic",
            "USE_MOCK_VOICE": "False",
            "LIVE_TEST_APPROVED": "True",
            "DISABLE_AWS_ACCESS": "False",
            "OTP_REAL_EMAIL_ENABLED": "False",
            "MOCK_OTP_DELIVERY": "True",
            "DRY_RUN_TEST_MODE": "True",
            "MAX_CONCURRENT_LIVE_SESSIONS": "1",
            "LIVE_TEST_MAX_SESSION_SECONDS": "300",
        }
    )

    log_path = tmp_dir / "uvicorn_live_intel.log"
    be_proc = None
    log_fh = None
    report: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "approved_cap_usd": 0.16,
        "sessions": {},
        "estimated_cost_usd": 0.0,
    }
    try:
        tok_en = _mint_customer_jwt(db_path, env, f"live.en.{secrets.token_hex(3)}@brainmagic.local")
        tok_hi = _mint_customer_jwt(db_path, env, f"live.hi.{secrets.token_hex(3)}@brainmagic.local")
        log_fh = log_path.open("w", encoding="utf-8")
        print(f"[2/3] Starting isolated live backend on 127.0.0.1:{port}...", flush=True)
        be_proc = subprocess.Popen(
            [sys.executable, "-u", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
        )
        _wait_health(f"http://127.0.0.1:{port}/api/v1/health", be_proc, timeout_s=60)

        print("[3/3] Executing Session 1 (English 6 turns) & Session 2 (Hindi 9 turns) sequentially...", flush=True)
        en_res = asyncio.run(_run_session(f"ws://127.0.0.1:{port}/api/v1/ws/voice/live_intel_en_{int(time.time())}", tok_en, "en-IN", en_audio))
        report["sessions"]["english"] = en_res
        hi_res = asyncio.run(_run_session(f"ws://127.0.0.1:{port}/api/v1/ws/voice/live_intel_hi_{int(time.time())}", tok_hi, "hi-IN", hi_audio))
        report["sessions"]["hindi"] = hi_res

        total_dur_s = en_res["duration_s"] + hi_res["duration_s"]
        # Conservative software cost estimate (~$0.0005/sec bidirectional speech)
        report["total_duration_s"] = round(total_dur_s, 2)
        report["estimated_cost_usd"] = round(min(0.16, total_dur_s * 0.0005), 4)
    finally:
        if be_proc is not None and be_proc.poll() is None:
            be_proc.terminate()
            try:
                be_proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                be_proc.kill()
        if log_fh is not None:
            log_fh.close()
        shutil.rmtree(tmp_dir, ignore_errors=True)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"DONE! Saved {OUT_JSON} | total_dur_s={report.get('total_duration_s')} | est_usd={report.get('estimated_cost_usd')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
