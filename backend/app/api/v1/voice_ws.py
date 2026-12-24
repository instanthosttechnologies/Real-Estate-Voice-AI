import asyncio
import copy
from datetime import datetime, timedelta, timezone
import json
import logging
import threading
import uuid
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
import jwt

from app.core.config import settings
from app.core.development_auth import local_development_auto_login_allowed
from app.core.security import create_access_token, decode_access_token, decrypt_transcript
from app.db.session import SessionLocal
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.user import User
from app.services.voice.factory import get_voice_driver
from app.services.voice.orchestrator import VoiceSessionOrchestrator
from app.services.voice.recovery import read_recovery, capture_references

logger = logging.getLogger("voice_websocket")

router = APIRouter(tags=["Voice AI WebSocket"])

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}

# One writer per session within this worker. This is not a distributed lease.
_active_voice_sessions = set()
_active_voice_sessions_lock = threading.Lock()


def _claim_voice_session(session_id: str) -> bool:
    with _active_voice_sessions_lock:
        if session_id in _active_voice_sessions:
            return False
        _active_voice_sessions.add(session_id)
        return True


def _release_voice_session(session_id: str) -> None:
    with _active_voice_sessions_lock:
        _active_voice_sessions.discard(session_id)


async def _cancel_and_join(task, *, cancel=True) -> None:
    if task is None:
        return
    if cancel and not task.done():
        task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception("Voice session task failed during cleanup")


def is_loopback_client(host: Optional[str]) -> bool:
    """
    Checks if client host socket is strictly a local loopback address.
    Never trusts client-supplied forwarded headers (X-Forwarded-For, X-Real-IP).
    """
    if not host:
        return False
    return host in LOOPBACK_HOSTS


def get_db_session() -> SessionLocal:
    """Returns a database session for voice WebSocket processing. Overridable in tests."""
    return SessionLocal()


@router.post("/voice/local-test-session")
async def create_local_voice_test_session(request: Request):
    """
    Temporary Customer-Free Real-Time Voice Testing Mode.
    Provides short-lived authorized test sessions for local loopback development without registration/OTP.
    
    Security Controls:
    1. Only active when settings.LOCAL_VOICE_TEST_MODE is True.
    2. Strictly disabled in production (settings.ENVIRONMENT == 'production').
    3. Loopback restricted: strictly checks request.client.host in ('127.0.0.1', '::1', 'localhost').
       Does NOT trust client-supplied forwarded headers (X-Forwarded-For, etc.).
    4. Grants role 'local_tester' with zero access to CRM customer profiles, leads, or admin routes.
    """
    if not getattr(settings, "LOCAL_VOICE_TEST_MODE", False) or getattr(settings, "ENVIRONMENT", "").lower() == "production":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local voice test mode is disabled.",
        )

    client_host = request.client.host if request.client else None
    if not is_loopback_client(client_host):
        logger.warning(f"Forbidden local test session request from non-loopback IP: {client_host}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local voice test mode is strictly restricted to local loopback connections.",
        )

    session_id = f"test_session_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    token = create_access_token(
        data={
            "sub": f"local_tester_{uuid.uuid4().hex[:8]}",
            "role": "local_tester",
            "is_verified": True,
            "session_id": session_id,
            "is_local_test": True,
        },
        expires_delta=timedelta(minutes=15),
    )

    dataset_name = "Real Estate Master Portfolio (166 verified records)"
    try:
        from app.services.dataset.manager import get_active_dataset
        with get_db_session() as db:
            active_ds = get_active_dataset(db)
            if active_ds:
                dataset_name = f"{active_ds.name} ({active_ds.total_rows} verified records)"
    except Exception:
        pass

    driver_mode = "MOCK" if getattr(settings, "USE_MOCK_VOICE", True) else "LIVE"
    driver_message = (
        "Mock mode — real speech is disabled. Enable live Bedrock Nova Sonic testing to hear real spoken English."
        if driver_mode == "MOCK"
        else f"Live Amazon Nova 2.5 Sonic ({getattr(settings, 'BEDROCK_MODEL_ID', 'amazon.nova-2-5-sonic')}) active in {getattr(settings, 'AWS_REGION', 'ap-northeast-1')}."
    )

    return {
        "session_id": session_id,
        "token": token,
        "mode": "LOCAL_TEST_MODE",
        "dataset_name": dataset_name,
        "expires_in_seconds": 900,
        "driver_mode": driver_mode,
        "driver_message": driver_message,
        "model_id": getattr(settings, "BEDROCK_MODEL_ID", "amazon.nova-2-5-sonic"),
        "aws_region": getattr(settings, "AWS_REGION", "ap-northeast-1"),
    }


@router.websocket("/ws/voice/{session_id}")
async def voice_websocket_endpoint(
    websocket: WebSocket,
    session_id: str,
):
    """
    Bidirectional streaming WebSocket endpoint for real-time voice interactions.
    Supports binary PCM audio frames, JSON control messages, speech-to-text transcript deltas,
    interruption signaling, and agent tool execution.
    
    Security & RBAC:
    - MANDATORY: Initial JSON handshake frame {"type": "auth", "token": "..."} within 5.0 seconds.
      Query-string tokens are completely removed to prevent credential leakage in server/proxy logs.
    - Customer role: interacts with their own voice session.
    - Super Owner role: authorized with audit logging.
    - Admin role: strictly blocked (HTTP/WS 1008 policy violation) from private voice audio/transcripts.
    """
    await websocket.accept()

    # 1. Mandatory Initial Authentication Handshake
    auth_token = None
    initial_language = "en-US"
    initial_voice_id = None
    allow_language_switch = False
    resume_requested = False
    active_source = None
    try:
        # Wait up to 5.0 seconds for initial auth handshake frame: {"type": "auth", "token": "...", "language": "hi-IN", "voice_id": "kiara"}
        init_msg = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
        data = json.loads(init_msg)
        if isinstance(data, dict) and data.get("type") == "auth":
            auth_token = data.get("token")
            resume_requested = data.get("resume_read_context") is True
            active_source = data.get("recover_preferences_from_session")
            from app.services.voice.languages import resolve_language_config
            req_lang_cfg = resolve_language_config(data.get("language"))
            initial_language = req_lang_cfg.provider_locale
            initial_voice_id = (
                data.get("voice_id")
                if req_lang_cfg.locale == "hi-IN" and data.get("voice_id") in ("kiara", "arjun")
                else req_lang_cfg.default_voice_id if req_lang_cfg.locale == "hi-IN" else None
            )
            allow_language_switch = data.get("allow_language_switch") is True
            session_english_only = req_lang_cfg.locale != "hi-IN"
        else:
            await websocket.close(
                code=status.WS_1008_POLICY_VIOLATION,
                reason="First message must be an auth handshake: {'type': 'auth', 'token': '...'}",
            )
            return
    except (asyncio.TimeoutError, json.JSONDecodeError, WebSocketDisconnect):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Authentication handshake timeout.")
        return

    if not auth_token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Missing authentication token.")
        return

    if isinstance(auth_token, str):
        auth_token = auth_token.strip()
        if auth_token.startswith("Bearer "):
            auth_token = auth_token[7:].strip()

    # Validate JWT Token
    try:
        payload = decode_access_token(auth_token)
        if payload.get("development_only") is True and not local_development_auto_login_allowed(websocket.scope):
            await websocket.close(
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Development test session is not valid in this environment.",
            )
            return
        user_id_str = payload.get("sub")
        user_role = payload.get("role")
        user_id = None
        if user_id_str:
            try:
                user_id = uuid.UUID(user_id_str)
            except (ValueError, TypeError):
                user_id = None
    except (jwt.PyJWTError, ValueError) as exc:
        logger.warning(f"WebSocket auth failed for session {session_id}: {exc}")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid or expired authentication token.")
        return

    # 2. RBAC Policy Enforcement: Admin is strictly prohibited from accessing private voice sessions
    if user_role == "admin":
        logger.warning(f"Forbidden voice session access attempt by Admin user {user_id}")
        await websocket.close(
            code=status.WS_1008_POLICY_VIOLATION,
            reason="Admins are restricted from accessing live voice audio or customer transcripts.",
        )
        return

    if user_role not in ("customer", "super_owner", "local_tester"):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid voice session role.")
        return

    # Check local_tester authorization
    if user_role == "local_tester":
        if payload.get("is_local_test") is not True or (payload.get("session_id") is not None and payload.get("session_id") != session_id):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid local test session scope.")
            return
        if not getattr(settings, "LOCAL_VOICE_TEST_MODE", False) or getattr(settings, "ENVIRONMENT", "").lower() == "production":
            logger.warning("Rejected local_tester session: LOCAL_VOICE_TEST_MODE is disabled.")
            await websocket.close(
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Local voice test mode is disabled.",
            )
            return

        client_host = websocket.client.host if websocket.client else None
        if not is_loopback_client(client_host):
            logger.warning(f"Rejected non-loopback local test connection from {client_host}")
            await websocket.close(
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Local voice test mode is strictly restricted to local loopback connections.",
            )
            return

    # 3. Setup Session Dependencies
    db = get_db_session()

    # Determine customer id and audit user_id
    customer_id = None
    audit_user_id = None
    is_verified = bool(payload.get("is_verified", False))
    cust = None

    if user_role == "customer":
        cid_str = payload.get("customer_id")
        if cid_str:
            try:
                customer_id = uuid.UUID(str(cid_str))
                if customer_id == user_id:
                    cust = db.get(Customer, customer_id)
            except (ValueError, TypeError):
                cust = None
        elif user_id:
            cust = db.query(Customer).filter(Customer.user_id == user_id).one_or_none()
            if cust:
                customer_id = cust.id
        if cust is None:
            db.close()
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid customer session.")
            return
        is_verified = bool(payload.get("is_verified") is True and cust.is_verified)
        if payload.get("registration_otp") is True or payload.get("guest_onboarding") is True:
            db.close()
            await websocket.close(
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Email OTP verification is required before starting a voice session.",
            )
            return

        # Only link audit user_id if the customer has an underlying User account in users table
        if cust and cust.user_id:
            audit_user_id = cust.user_id
    elif user_role == "local_tester":
        customer_id = None
        audit_user_id = None
        is_verified = True
    else:
        audit_user_id = user_id

    # Derive the namespace from the current account, not a stale token claim.
    # Passwordless customers and local test sessions have no company account.
    company_id: Optional[uuid.UUID] = None
    if audit_user_id is not None or user_role == "super_owner":
        user_rec = db.get(User, audit_user_id) if audit_user_id else None
        if not user_rec or not user_rec.is_active or user_rec.role != user_role:
            db.close()
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Voice account is no longer authorized.")
            return
        company_id = user_rec.company_id

    if payload.get("company_id") is not None:
        try:
            claimed_company = uuid.UUID(str(payload["company_id"]))
        except (ValueError, TypeError):
            claimed_company = None
        if claimed_company is None or claimed_company != company_id:
            db.close()
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid voice company scope.")
            return

    # 4. Anti-Hijacking / Session Ownership Enforcement
    existing_conv = db.query(Conversation).filter(Conversation.session_id == session_id).first()
    if existing_conv:
        if user_role != "customer":
            db.close()
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Existing customer history cannot be reopened by this role.")
            return
        if existing_conv.customer_id is None or existing_conv.customer_id != customer_id:
            logger.warning(
                f"Unauthorized session access attempt: Customer {customer_id} tried to hijack session {session_id} "
                f"owned by Customer {existing_conv.customer_id}"
            )
            db.close()
            await websocket.close(
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Session does not belong to the authenticated customer.",
            )
            return

    if existing_conv and existing_conv.encrypted_transcript:
        try:
            decrypt_transcript(existing_conv.encrypted_transcript)
        except Exception:
            logger.warning("Cannot safely append to existing voice history; start a new session.")
            db.close()
            await websocket.close(code=1008, reason="Previous history unavailable. Start a new conversation.")
            return

    if active_source is not None and (
        not isinstance(active_source,str) or not 1<=len(active_source)<=255 or not active_source.isprintable()
        or active_source==session_id or resume_requested or existing_conv is not None
        or user_role!='customer' or not is_verified or company_id is not None or customer_id is None
        or not settings.VOICE_SHARED_READ_RECOVERY or not settings.VOICE_ACTIVE_READ_SNAPSHOTS or settings.DRY_RUN_TEST_MODE
    ):
        db.close()
        await websocket.close(code=1008,reason="Fresh-session read recovery unavailable.")
        return

    if not _claim_voice_session(session_id):
        db.close()
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION,
                              reason="Voice session is already connected.")
        return

    recovery_scope = (customer_id, audit_user_id, company_id, is_verified)
    eligible_recovery = user_role == "customer" and company_id is None and customer_id is not None
    checkpoint = None
    shared = None
    if user_role == "customer" and customer_id is not None and getattr(settings, "VOICE_SHARED_READ_RECOVERY", False) and not settings.DRY_RUN_TEST_MODE:
        from app.services.voice.shared_recovery import SharedReadRecovery
        # Release the authentication read transaction before taking a shared write claim.
        db.rollback()
        shared = SharedReadRecovery(db.get_bind(), session_id, recovery_scope)
        accepted, checkpoint = shared.claim_from_active(active_source) if active_source is not None else shared.claim(resume_requested)
        if not accepted:
            db.close()
            _release_voice_session(session_id)
            await websocket.close(code=1008, reason="Shared voice recovery or session claim unavailable. Start a new conversation.")
            return
    elif resume_requested:
        checkpoint = read_recovery.take(session_id, recovery_scope) if eligible_recovery else None
        if checkpoint is None:
            db.close()
            _release_voice_session(session_id)
            await websocket.close(code=1008, reason="Recovery unavailable. Start a new conversation.")
            return
    elif eligible_recovery:
        read_recovery.discard(session_id, recovery_scope)

    orchestrator = None
    driver = None
    recovery_snapshot = None
    pipeline_task = None
    receive_task = None
    client_disconnected = False
    try:
        driver = get_voice_driver()
        orchestrator = VoiceSessionOrchestrator(
            session_id=session_id,
            driver=driver,
            db=db,
            customer_id=customer_id,
            user_role=user_role,
            user_id=audit_user_id,
            is_verified=is_verified,
            company_id=company_id,
            language=initial_language,
            voice_id=initial_voice_id,
            english_only=(session_english_only and not (allow_language_switch and driver.provider_name == "mock")),
        )
        orchestrator._enforce_current_voice_scope = True
        orchestrator._company_model_voice_loopback = bool(websocket.client and websocket.client.host in ("127.0.0.1", "::1"))
        if checkpoint is not None:
            orchestrator.restore_read_preferences(checkpoint)
        await orchestrator.start()

        # Helper callbacks for sending text/binary across WebSocket
        last_saved_turn = None
        async def send_text_msg(msg: str) -> None:
            nonlocal last_saved_turn
            # Optional active checkpoints are written only after a current successful
            # read tool. Never store raw text, selected property, OTP or action state.
            if shared is not None and eligible_recovery and is_verified and settings.VOICE_ACTIVE_READ_SNAPSHOTS:
                try:
                    event=json.loads(msg)
                    if (event.get('type')=='tool_call_complete' and event.get('success') is True
                        and event.get('tool_name') in ('search_properties','query_active_dataset','query_business_dataset','get_property_details','compare_properties')
                        and event.get('turn_epoch')==orchestrator._turn_epoch and event.get('turn_id')==orchestrator._active_turn_id
                        and last_saved_turn!=event.get('turn_id') and event.get('turn_id') not in orchestrator._cancelled_turn_ids
                        and orchestrator._pending_user_turn_id is None and orchestrator.current_voice_scope_valid()):
                        snap=(orchestrator.session_state.requirements.model_copy(deep=True),orchestrator._turn_counter,orchestrator._turn_epoch,
                            {'initial':copy.deepcopy(orchestrator.session_state.initial_requirements),'previous':copy.deepcopy(orchestrator.session_state.previous_search_requirements),
                             'removed':copy.deepcopy(orchestrator.session_state.removed_requirements)},capture_references(orchestrator.session_state.recommended_properties))
                        # Do not commit or roll back the orchestrator transaction here.
                        # A checkpoint writer must use an independent connection.
                        if not db.new and not db.dirty and not db.deleted:
                            if shared.store_active(snap):last_saved_turn=event.get('turn_id')
                except Exception:
                    logger.warning('Optional active read checkpoint unavailable.')
            try:
                await websocket.send_text(msg)
            except Exception:
                pass

        async def send_binary_bytes(b: bytes) -> None:
            try:
                await websocket.send_bytes(b)
            except Exception:
                pass

        orchestrator.language_event_callback = send_text_msg
        orchestrator.allow_language_switch = allow_language_switch

        # Launch consumer pipeline
        pipeline_task = asyncio.create_task(
            orchestrator.run_pipeline(send_text=send_text_msg, send_bytes=send_binary_bytes)
        )

        audio_frames_received = 0

        # 4. Bidirectional Ingestion Loop
        client_disconnected = False
        while True:
            if not orchestrator.is_active or (pipeline_task.done() and not pipeline_task.cancelled()):
                logger.info(f"[VoiceWS] Session {session_id[:8]}... is no longer active. Halting audio ingestion.")
                try:
                    await websocket.send_text(json.dumps({
                        "type": "session_ended",
                        "session_id": session_id,
                        "recoverable": True,
                        "reason": "Voice stream ended.",
                    }))
                except Exception:
                    pass
                break

            receive_task = asyncio.create_task(websocket.receive())
            done, pending = await asyncio.wait(
                {receive_task, pipeline_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if pipeline_task in done and receive_task not in done:
                receive_task.cancel()
                try:
                    await receive_task
                except (asyncio.CancelledError, Exception):
                    pass
                logger.info(f"[VoiceWS] Pipeline ended for session {session_id[:8]}... notifying client.")
                try:
                    await websocket.send_text(json.dumps({
                        "type": "session_ended",
                        "session_id": session_id,
                        "recoverable": True,
                        "reason": "Voice stream ended.",
                    }))
                except Exception:
                    pass
                break

            msg = receive_task.result()
            if msg.get("type") == "websocket.disconnect":
                client_disconnected = True
                if eligible_recovery and msg.get("code") not in (1000, 1001) and orchestrator.is_active and orchestrator.current_voice_scope_valid():
                    # Copy only the schema and counters, before pipeline cleanup clears state.
                    recovery_snapshot = (orchestrator.session_state.requirements.model_copy(deep=True),
                                         orchestrator._turn_counter, orchestrator._turn_epoch,
                                         {"initial": copy.deepcopy(orchestrator.session_state.initial_requirements),
                                          "previous": copy.deepcopy(orchestrator.session_state.previous_search_requirements),
                                          "removed": copy.deepcopy(orchestrator.session_state.removed_requirements)},
                                         capture_references(orchestrator.session_state.recommended_properties))
                logger.info(
                    f"[VoiceWS] Client disconnected from session {session_id[:8]}... "
                    f"Total audio frames received: {audio_frames_received}"
                )
                break

            # Process binary audio chunks
            if "bytes" in msg and msg["bytes"]:
                if not orchestrator.is_active:
                    break

                audio_frames_received += 1
                if audio_frames_received <= 3 or audio_frames_received % 25 == 0:
                    logger.info(
                        f"[VoiceWS] Session {session_id[:8]}... received audio frame #{audio_frames_received} "
                        f"({len(msg['bytes'])} bytes)"
                    )
                try:
                    await orchestrator.handle_incoming_audio(msg["bytes"])
                except (ValueError, RuntimeError) as err:
                    await websocket.send_text(json.dumps({"type": "error", "message": str(err)}))
                    break

            # Process JSON control / text messages
            elif "text" in msg and msg["text"]:
                if not orchestrator.current_voice_scope_valid():
                    await websocket.send_text(json.dumps({"type":"error","message":"Account access changed. Sign in again."}))
                    break
                try:
                    payload_json = json.loads(msg["text"])
                    msg_type = payload_json.get("type", "text")

                    if msg_type == "booking_otp":
                        await orchestrator.confirm_booking_otp(str(payload_json.get("challenge_id", "")), str(payload_json.get("code", "")), send_text_msg)
                    elif msg_type == "booking_otp_cancel":
                        await orchestrator.cancel_booking_otp(str(payload_json.get("challenge_id", "")), send_text_msg)
                    elif msg_type == "text":
                        content = payload_json.get("content", "")
                        if len(content) > 10000:
                            await websocket.send_text(json.dumps({"type": "error", "message": "Text frame exceeds maximum length limit (10,000 characters)."}))
                            continue
                        await orchestrator.handle_incoming_text(content)

                    elif msg_type == "select_property":
                        proj_id = payload_json.get("project_id")
                        if proj_id:
                            selected = await orchestrator.handle_select_property(str(proj_id))
                            if selected:
                                await websocket.send_text(
                                    json.dumps({
                                        "type": "property_selected",
                                        "project_id": selected.get("project_id"),
                                        "project_name": selected.get("project_name"),
                                    })
                                )

                    elif msg_type == "set_language":
                        new_lang = payload_json.get("language", "en-US")
                        new_voice = payload_json.get("voice_id")
                        request_id = payload_json.get("request_id")

                        if request_id is not None and (
                            not isinstance(request_id, str)
                            or not 1 <= len(request_id) <= 80
                            or not request_id.isascii()
                            or not request_id.replace("-", "").replace("_", "").isalnum()
                        ):
                            await send_text_msg(json.dumps({
                                "type": "language_change_rejected",
                                "message": "Invalid language request identifier.",
                            }))
                            continue

                        await orchestrator.set_language(
                            new_lang,
                            new_voice,
                            from_client_control=request_id is not None,
                            request_id=request_id,
                        )

                        if not orchestrator.is_active:
                            break

                    elif msg_type == "interrupt":
                        await orchestrator.handle_interruption()

                    elif msg_type == "audio_quality":
                        await orchestrator.handle_audio_quality(payload_json, send_text_msg)

                    elif msg_type == "ping":
                        await websocket.send_text(json.dumps({"type": "pong"}))

                    elif msg_type == "stop":
                        logger.info(f"Client requested graceful session stop for {session_id}")
                        break

                except json.JSONDecodeError:
                    # Raw plain text message
                    if len(msg["text"]) > 10000:
                        await websocket.send_text(json.dumps({"type": "error", "message": "Text frame exceeds maximum length limit (10,000 characters)."}))
                        continue
                    await orchestrator.handle_incoming_text(msg["text"])

    except WebSocketDisconnect:
        logger.info(f"Client disconnected from voice session {session_id}")
    except Exception as exc:
        logger.error(f"Error in voice websocket {session_id}: {exc}")
    finally:
        try:
            # The pipeline itself persists its transcript in finally. Join it
            # before closing the database or releasing this session's lease.
            await _cancel_and_join(receive_task)
            await _cancel_and_join(pipeline_task, cancel=not getattr(orchestrator, "_is_closed", False))
            if orchestrator is not None:
                await orchestrator.close()
            if shared is not None:
                if not shared.release(recovery_snapshot):
                    logger.warning("Shared voice claim cleanup requires reconciliation.")
            elif recovery_snapshot is not None:
                read_recovery.save(session_id, recovery_scope, *recovery_snapshot)
        except Exception as e:
            logger.warning(f"Error closing orchestrator for {session_id}: {e}")
        finally:
            try:
                if not client_disconnected:
                    try:
                        await websocket.close(code=1000, reason="Voice session ended")
                    except Exception:
                        pass
                if hasattr(driver, "release_session"):
                    driver.release_session(session_id)
            finally:
                try:
                    db.close()
                finally:
                    _release_voice_session(session_id)
