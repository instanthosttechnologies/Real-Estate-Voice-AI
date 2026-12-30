"""Fresh HTTP API & WebSocket security/lifecycle verification script."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="bm_api_ws_") as td:
        dbp = Path(td) / "api_ws.sqlite3"
        os.environ["DATABASE_URL"] = f"sqlite:///{dbp.as_posix()}"
        os.environ["USE_MOCK_VOICE"] = "true"
        os.environ["MOCK_OTP_DELIVERY"] = "true"
        os.environ["OTP_REAL_EMAIL_ENABLED"] = "false"
        os.environ["DISABLE_AWS_ACCESS"] = "true"
        os.environ["DEMO_DATASET_MODE"] = "true"
        os.environ["ILLUSTRATIVE_DEMO_IMAGES"] = "true"
        os.environ["LOCAL_VOICE_TEST_MODE"] = "true"
        os.environ["ENVIRONMENT"] = "development"

        from fastapi.testclient import TestClient
        from app.core.security import create_access_token
        from app.db.base import Base
        from app.db.session import sync_engine
        from app.main import app

        Base.metadata.create_all(bind=sync_engine)
        client = TestClient(app)

        paths = app.openapi().get("paths", {})
        ops = [
            (m.upper(), p)
            for p, meta in paths.items()
            for m in meta.keys()
            if m.lower() in ("get", "post", "put", "patch", "delete")
        ]
        health = client.get("/api/v1/health")
        no_auth = client.get("/api/v1/customers")
        not_found = client.get("/api/v1/does-not-exist-v4-reg")

        ws_checks = {}
        sid = f"ws_{uuid.uuid4().hex[:10]}"

        # Missing auth handshake -> closed (1008)
        with client.websocket_connect(f"/api/v1/ws/voice/{sid}") as ws:
            ws.send_text(json.dumps({"type": "ping"}))
            msg = ws.receive()
            ws_checks["reject_missing_auth"] = msg.get("type") == "websocket.close" and msg.get("code") == 1008

        # Invalid JWT -> closed (1008)
        with client.websocket_connect(f"/api/v1/ws/voice/{sid}") as ws:
            ws.send_text(json.dumps({"type": "auth", "token": "invalid.jwt.token"}))
            msg = ws.receive()
            ws_checks["reject_invalid_jwt"] = msg.get("type") == "websocket.close" and msg.get("code") == 1008

        # Admin role blocked from voice WS -> closed (1008)
        admin_tok = create_access_token({"sub": str(uuid.uuid4()), "role": "admin", "is_verified": True})
        with client.websocket_connect(f"/api/v1/ws/voice/{sid}") as ws:
            ws.send_text(json.dumps({"type": "auth", "token": admin_tok}))
            msg = ws.receive()
            ws_checks["reject_admin_role"] = msg.get("type") == "websocket.close" and msg.get("code") == 1008

        # Valid local_tester sessions (en-IN & hi-IN): auth + 24kHz PCM frame + ping/pong + stop
        for lang in ("en-IN", "hi-IN"):
            slug = lang.replace("-", "")
            lsid = f"ws_{slug}_{uuid.uuid4().hex[:8]}"
            tok = create_access_token(
                {
                    "sub": f"local_tester_{uuid.uuid4().hex[:8]}",
                    "role": "local_tester",
                    "is_verified": True,
                    "session_id": lsid,
                    "is_local_test": True,
                }
            )
            with client.websocket_connect(f"/api/v1/ws/voice/{lsid}") as ws:
                ws.send_text(json.dumps({"type": "auth", "token": tok, "language": lang}))
                ws.receive()
                ws.send_bytes(b"\x00" * 8192)
                ws.send_text(json.dumps({"type": "ping"}))
                pong_seen = False
                for _ in range(10):
                    try:
                        m = ws.receive()
                        if m.get("text") and "pong" in m["text"]:
                            pong_seen = True
                            break
                    except Exception:
                        break
                ws_checks[f"valid_init_pcm_ping_{lang}"] = pong_seen
                ws.send_text(json.dumps({"type": "stop"}))

        summary = {
            "http_paths": len(paths),
            "http_ops": len(ops),
            "health_status": health.status_code,
            "unauth_protected_status": no_auth.status_code,
            "not_found_status": not_found.status_code,
            "ws_checks": ws_checks,
            "ws_all_passed": all(ws_checks.values()),
        }
        out_p = ROOT / "V4_Verification" / "Automated_Regression" / "API" / "fresh_api_ws_check.json"
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2))
        sync_engine.dispose()
        return 0 if summary["ws_all_passed"] and health.status_code == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
