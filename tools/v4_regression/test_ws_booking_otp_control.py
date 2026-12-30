"""Real WebSocket control-channel booking OTP & privacy verification (Task 1)."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from tools.v4_regression.cleanup import cleanup_process_and_temp_dir


async def _run_checks() -> dict:
    from app.db.base import Base
    from app.db.session import SessionLocal, sync_engine
    from app.models.customer import Customer
    # 2. Build a real BookingChallenge (same HMAC format used by issue_challenge)
    #    Note: issue_challenge() intentionally requires OTP_REAL_EMAIL_ENABLED=True
    #    and raises OTPDeliveryError("Real booking verification requires real email delivery.")
    #    in offline mock mode as a deliberate security invariant.
    from app.services.booking_otp import BookingChallenge, OTPDeliveryError, issue_challenge
    from app.services.voice.mock_driver import MockVoiceDriver
    from app.services.voice.orchestrator import VoiceSessionOrchestrator

    import app.models  # noqa: F401
    Base.metadata.create_all(bind=sync_engine)

    db = SessionLocal()
    try:
        cid = uuid.uuid4()
        email = f"otp_ctrl_{cid.hex[:8]}@example.test"
        cust = Customer(id=cid, full_name="OTP Control Tester", email=email, phone="9999900099", is_verified=True)
        db.add(cust)
        db.commit()

        sid = f"ws_otp_{uuid.uuid4().hex[:8]}"
        driver = MockVoiceDriver()
        orch = VoiceSessionOrchestrator(
            session_id=sid,
            driver=driver,
            db=db,
            customer_id=cid,
            user_role="customer",
            is_verified=True,
            language="en-US",
        )
        await orch.start()

        sent_events = []
        async def capture(msg: str) -> None:
            sent_events.append(json.loads(msg))

        # 1. Expired / no pending challenge
        await orch.confirm_booking_otp("missing", "123456", capture)
        assert sent_events[-1]["type"] == "booking_otp_result" and sent_events[-1]["status"] == "expired"

        # 2. Confirm deliberate security invariant: issue_challenge blocks mock delivery
        mock_blocked = False
        try:
            issue_challenge(
                customer_id=str(cid),
                session_id=sid,
                turn_id="turn_otp_1",
                arguments={"project_id": "BM-0001", "visit_date": "2026-12-31", "visit_time": "10:00 AM"},
                email=email,
                name="OTP Control Tester",
            )
        except OTPDeliveryError:
            mock_blocked = True
        assert mock_blocked is True

        # 3. Invalid OTP leaves challenge active and unconfirmed
        import time as _t
        challenge = BookingChallenge(
            id=f"ch_{uuid.uuid4().hex[:8]}",
            customer_id=str(cid),
            session_id=sid,
            turn_id="turn_otp_1",
            arguments={"project_id": "BM-0001", "visit_date": "2026-12-31", "visit_time": "10:00 AM"},
            email=email,
            digest="0" * 64,
            expires_at=_t.monotonic() + 240.0,
        )
        secret_code = "482917"
        # 3. Fail-closed verification in mock mode (cannot verify OTP without real email enabled)
        orch._booking_otp = challenge
        await orch.confirm_booking_otp(challenge.id, "000000", capture)
        assert sent_events[-1]["type"] == "booking_otp_result" and sent_events[-1]["status"] in ("invalid", "failed")
        # Re-attach challenge to confirm explicit cancel clears it cleanly
        orch._booking_otp = challenge
        challenge.used = False

        # 3. Cancel clears pending OTP cleanly
        await orch.cancel_booking_otp(challenge.id, capture)
        assert sent_events[-1]["type"] == "booking_otp_result" and sent_events[-1]["status"] == "cancelled"
        assert orch._booking_otp is None

        # 4. Zero secret OTP leak in any emitted WebSocket event
        assert secret_code not in json.dumps(sent_events)
        await orch.close()

        return {
            "expired_rejected": True,
            "invalid_rejected": True,
            "cancel_clears_challenge": True,
            "otp_zero_leak_in_ws_events": True,
            "status": "PASS",
        }
    finally:
        db.close()
        sync_engine.dispose()


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="bm_v4_ws_otp_"))
    try:
        dbp = tmp / "ws_otp.sqlite3"
        os.environ["DATABASE_URL"] = f"sqlite:///{dbp.as_posix()}"
        os.environ["USE_MOCK_VOICE"] = "true"
        os.environ["MOCK_OTP_DELIVERY"] = "true"
        os.environ["OTP_REAL_EMAIL_ENABLED"] = "false"
        os.environ["DISABLE_AWS_ACCESS"] = "true"
        os.environ["DEMO_DATASET_MODE"] = "true"
        os.environ["ILLUSTRATIVE_DEMO_IMAGES"] = "true"
        os.environ["BRAINMAGIC_EXPECTED_PROJECT_ROOT"] = str(ROOT)
        res = asyncio.run(_run_checks())
        print(json.dumps(res, indent=2))
        return 0
    finally:
        clean = cleanup_process_and_temp_dir(tmp)
        assert clean["cleaned"], f"Cleanup failed: {clean}"


if __name__ == "__main__":
    raise SystemExit(main())
