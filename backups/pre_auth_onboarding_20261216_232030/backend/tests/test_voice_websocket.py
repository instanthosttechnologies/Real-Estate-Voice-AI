import asyncio
import json
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token, decrypt_transcript
from app.core.config import settings
from app.db.base import Base
from app.main import app
from app.models import (
    Amenity,
    AuditLog,
    Availability,
    Company,
    Conversation,
    Customer,
    Location,
    Pricing,
    Project,
    Property,
    PropertyUnit,
    User,
)


def _receive_with_timeout(ws, timeout_seconds: float = 5.0):
    """Bound synchronous TestClient receives so a missing stream event cannot hang pytest."""
    try:
        return ws.portal.call(
            asyncio.wait_for,
            ws._send_rx.receive(),
            timeout_seconds,
        )
    except asyncio.TimeoutError:
        pytest.fail(f"WebSocket receive timed out after {timeout_seconds} seconds")


@pytest.fixture
def test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def test_db(test_engine):
    with Session(test_engine) as session:
        yield session


@pytest.fixture(autouse=True)
def override_ws_db(test_engine):
    from app.api.v1 import voice_ws
    from sqlalchemy.orm import sessionmaker
    original = voice_ws.get_db_session
    TestSession = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    voice_ws.get_db_session = lambda: TestSession()
    yield
    voice_ws.get_db_session = original


@pytest.fixture(autouse=True)
def override_ws_driver():
    from app.api.v1 import voice_ws
    from app.services.voice.mock_driver import MockVoiceDriver
    original = voice_ws.get_voice_driver
    voice_ws.get_voice_driver = lambda: MockVoiceDriver(enable_synthetic_tones=True)
    yield
    voice_ws.get_voice_driver = original


@pytest.fixture
def auth_tokens(test_db: Session):
    # Customer user
    cust_user = User(email="cust@voice.test", hashed_password="pw", role="customer")
    # Admin user
    admin_user = User(email="admin@voice.test", hashed_password="pw", role="admin")
    # Super Owner user
    super_user = User(email="super@voice.test", hashed_password="pw", role="super_owner")

    test_db.add_all([cust_user, admin_user, super_user])
    test_db.flush()

    customer = Customer(user_id=cust_user.id, full_name="Voice Test Client", phone="+1-800-VOICE-AI")
    test_db.add(customer)
    test_db.commit()

    cust_token = create_access_token({"sub": str(cust_user.id), "role": "customer", "email": cust_user.email})
    admin_token = create_access_token({"sub": str(admin_user.id), "role": "admin", "email": admin_user.email})
    super_token = create_access_token({"sub": str(super_user.id), "role": "super_owner", "email": super_user.email})

    return {
        "customer": cust_token,
        "admin": admin_token,
        "super_owner": super_token,
        "customer_user": cust_user,
    }


def test_voice_ws_auth_handshake_missing_or_invalid_token():
    client = TestClient(app)

    # 1. Missing handshake: Client connects and immediately sends non-auth message
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/voice/sess_no_handshake") as ws:
            ws.send_text(json.dumps({"type": "ping"}))
            ws.receive_text()

    # 2. Query-string token is completely ignored/rejected: must perform initial JSON handshake
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/voice/sess_query_rejected?token=some_token") as ws:
            ws.send_text(json.dumps({"type": "ping"}))
            ws.receive_text()

    # 3. Invalid JWT token in JSON handshake frame
    with client.websocket_connect("/ws/voice/sess_bad_handshake") as ws:
        ws.send_text(json.dumps({"type": "auth", "token": "invalid.jwt.token"}))
        msg = ws.receive()
        assert msg["type"] == "websocket.close"
        assert msg["code"] == 1008


def test_voice_ws_admin_restricted_from_voice_sessions(auth_tokens):
    client = TestClient(app)
    admin_token = auth_tokens["admin"]

    # Connecting and authenticating with Admin role must be strictly rejected (1008)
    with client.websocket_connect("/ws/voice/sess_admin_block") as ws:
        ws.send_text(json.dumps({"type": "auth", "token": admin_token}))
        msg = ws.receive()
        assert msg["type"] == "websocket.close"
        assert msg["code"] == 1008


def test_voice_ws_customer_streaming_lifecycle(auth_tokens):
    client = TestClient(app)
    cust_token = auth_tokens["customer"]
    session_id = f"voice_sess_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        # Starlette's sync TestClient has no receive timeout; bound each frame wait.
        ws.receive = _receive_with_timeout.__get__(ws, type(ws))

        # Mandatory initial auth handshake
        ws.send_text(json.dumps({"type": "auth", "token": cust_token}))

        # 1. Expect session_started event
        start_raw = ws.receive_text()
        start_data = json.loads(start_raw)
        assert start_data["type"] == "session_started"
        assert start_data["session_id"] == session_id
        assert start_data["model"] == "amazon.nova-2-5-sonic"

        # 2. Expect assistant greeting transcript (skipping optional en-US language_changed frame)
        greet_data = json.loads(ws.receive_text())
        if greet_data.get("type") == "language_changed":
            assert greet_data.get("language") == "en-US"
            greet_data = json.loads(ws.receive_text())
        assert greet_data["type"] == "transcript"
        assert greet_data["role"] == "assistant"
        assert "property assistant" in greet_data["delta"].lower()

        # 3. Expect greeting audio bytes
        audio_chunk = ws.receive_bytes()
        assert len(audio_chunk) > 0

        # 4. Ping-Pong test
        ws.send_text(json.dumps({"type": "ping"}))
        pong_raw = ws.receive_text()
        pong_data = json.loads(pong_raw)
        assert pong_data["type"] == "pong"

        # 5. Send conversational text
        ws.send_text(json.dumps({"type": "text", "content": "Hello, I am interested in buying a property."}))
        events = []
        reply_audio = None
        for _ in range(10):
            frame = ws.receive()
            if "bytes" in frame and frame["bytes"]:
                reply_audio = frame["bytes"]
                break
            if "text" in frame:
                events.append(json.loads(frame["text"]))
        user_echo = next(e for e in events if e.get("type") == "transcript" and e.get("role") == "user")
        assistant_reply = next(e for e in events if e.get("type") == "transcript" and e.get("role") == "assistant")
        assert user_echo["type"] == "transcript"
        assert assistant_reply["type"] == "transcript"
        assert reply_audio is not None and len(reply_audio) > 0

        # 6. Graceful stop
        ws.send_text(json.dumps({"type": "stop"}))


def test_voice_ws_text_language_switch_notifies_customer_client(auth_tokens):
    client = TestClient(app)
    session_id = f"voice_language_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        ws.receive = _receive_with_timeout.__get__(ws, type(ws))
        ws.send_text(json.dumps({"type": "auth", "token": auth_tokens["customer"]}))
        ws.receive_text()  # session_started
        first = json.loads(ws.receive_text())
        if first.get("type") == "language_changed":
            ws.receive_text()  # assistant greeting
        ws.receive_bytes()  # greeting audio

        utterance = "Show me 3BHK apartments in Bengaluru."
        ws.send_text(json.dumps({"type": "text", "content": utterance}, ensure_ascii=False))

        received = []
        for _ in range(5):
            frame = ws.receive()
            if "text" not in frame:
                continue
            event = json.loads(frame["text"])
            received.append(event)
            has_customer_transcript = any(
                item.get("type") == "transcript" and item.get("role") == "user" and item.get("delta") == utterance
                for item in received
            )
            if has_customer_transcript:
                break

        language_events = [item for item in received if item.get("type") == "language_changed"]
        assert all(item.get("language") == "en-US" for item in language_events)
        assert any(
            item.get("type") == "transcript" and item.get("role") == "user" and item.get("delta") == utterance
            for item in received
        )
        ws.send_text(json.dumps({"type": "stop"}))


def test_voice_ws_agent_tool_execution(auth_tokens):
    client = TestClient(app)
    cust_token = auth_tokens["customer"]
    session_id = f"voice_tool_sess_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        # Initial auth handshake
        ws.send_text(json.dumps({"type": "auth", "token": cust_token}))

        # Drain initial greeting messages
        ws.receive_text()  # session_started
        if json.loads(ws.receive_text()).get("type") == "language_changed":
            ws.receive_text()  # transcript
        ws.receive_bytes()  # audio

        # Send property search request utterance
        ws.send_text(json.dumps({"type": "text", "content": "I want to search for 2BHK apartments in Seattle under 800k"}))

        events = []
        audio_out = None
        for _ in range(12):
            frame = ws.receive()
            if "bytes" in frame and frame["bytes"]:
                audio_out = frame["bytes"]
                break
            if "text" in frame:
                events.append(json.loads(frame["text"]))

        user_msg = next(e for e in events if e.get("type") == "transcript" and e.get("role") == "user")
        tool_start = next(e for e in events if e.get("type") == "tool_call_start")
        tool_complete = next(e for e in events if e.get("type") == "tool_call_complete")
        assistant_msg = next(e for e in events if e.get("type") == "transcript" and e.get("role") == "assistant")

        assert user_msg["type"] == "transcript"
        assert tool_start["tool_name"] == "search_properties"
        assert "tool_use_id" in tool_start
        assert tool_complete["tool_name"] == "search_properties"
        assert tool_complete["success"] is True
        assert assistant_msg["type"] == "transcript"
        assert audio_out is not None and len(audio_out) > 0

        # Graceful stop
        ws.send_text(json.dumps({"type": "stop"}))


def test_voice_ws_interruption_handling(auth_tokens):
    client = TestClient(app)
    cust_token = auth_tokens["customer"]
    session_id = f"voice_intr_sess_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        # Initial auth handshake
        ws.send_text(json.dumps({"type": "auth", "token": cust_token}))

        # Drain greeting
        ws.receive_text()
        if json.loads(ws.receive_text()).get("type") == "language_changed":
            ws.receive_text()
        ws.receive_bytes()

        # Send interruption
        ws.send_text(json.dumps({"type": "interrupt"}))
        intr_msg = json.loads(ws.receive_text())
        assert intr_msg["type"] == "interrupted"

        ws.send_text(json.dumps({"type": "stop"}))


def test_voice_ws_audio_chunk_and_size_validation(auth_tokens):
    client = TestClient(app)
    cust_token = auth_tokens["customer"]
    session_id = f"voice_chunk_sess_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        # Initial auth handshake
        ws.send_text(json.dumps({"type": "auth", "token": cust_token}))

        # Drain greeting
        ws.receive_text()
        if json.loads(ws.receive_text()).get("type") == "language_changed":
            ws.receive_text()
        ws.receive_bytes()

        # 1. Valid binary PCM chunk (1024 bytes)
        valid_pcm = b"\x00\x00" * 512
        ws.send_bytes(valid_pcm)

        # 2. Oversized binary chunk (>64KB: 70000 bytes)
        oversized_pcm = b"\x00" * 70000
        ws.send_bytes(oversized_pcm)

        # Verify error notification emitted
        err_msg = json.loads(ws.receive_text())
        assert err_msg["type"] == "error"
        assert "exceeds maximum chunk limit" in err_msg["message"]


def test_voice_ws_transcript_encryption_and_audit(auth_tokens, test_db: Session, monkeypatch):
    # Persistence is enabled only against the fixture's isolated in-memory SQLite engine.
    monkeypatch.setattr(settings, "DRY_RUN_TEST_MODE", False)
    client = TestClient(app)
    cust_token = auth_tokens["customer"]
    session_id = f"voice_enc_sess_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        # Initial auth handshake
        ws.send_text(json.dumps({"type": "auth", "token": cust_token}))

        # Drain greeting
        ws.receive_text()
        if json.loads(ws.receive_text()).get("type") == "language_changed":
            ws.receive_text()
        ws.receive_bytes()

        # Conversational interaction
        ws.send_text(json.dumps({"type": "text", "content": "Can I speak to a human broker?"}))
        for _ in range(12):
            frame = ws.receive()
            if "bytes" in frame and frame["bytes"]:
                break

        ws.send_text(json.dumps({"type": "stop"}))

    # Verify Database Conversation record in test_db
    conv = test_db.execute(select(Conversation).where(Conversation.session_id == session_id)).scalar_one_or_none()
    assert conv is not None
    assert conv.session_id == session_id
    assert conv.conversation_priority == "urgent"  # Elevated because transfer_to_human was called!
    assert conv.encrypted_transcript is not None

    # Verify encryption: raw ciphertext is not plaintext
    assert "[Customer]:" not in conv.encrypted_transcript
    assert "[Assistant]:" not in conv.encrypted_transcript

    # Decrypt with AES-256-GCM and verify authentic transcript contents
    decrypted = decrypt_transcript(conv.encrypted_transcript)
    assert "[Customer]: Can I speak to a human broker?" in decrypted
    assert "Tool Call Request: transfer_to_human" in decrypted

    # Verify AuditLog entries
    audit_events = test_db.execute(
        select(AuditLog).where(AuditLog.resource_id.in_([session_id, str(conv.id), "transfer_to_human"]))
    ).scalars().all()
    actions = [a.action for a in audit_events]
    assert "VOICE_SESSION_STARTED" in actions
    assert "VOICE_TOOL_EXECUTED" in actions
    assert "VOICE_SESSION_COMPLETED" in actions


# =============================================================================
# PERMANENT VOICE AUTHENTICATION & TOKEN LIFECYCLE TESTS
# =============================================================================

def test_voice_ws_fresh_verified_customer_token(test_db: Session, monkeypatch):
    """
    Requirement 9: Fresh OTP-verified customer session connects, authenticates,
    starts the voice session, and logs audit events cleanly with user_id=None
    (preventing foreign key constraint violations against users table).
    """
    from app.api.v1.auth import _customer_token
    from datetime import datetime, timezone
    # Persistence is enabled only against the fixture's isolated in-memory SQLite engine.
    monkeypatch.setattr(settings, "DRY_RUN_TEST_MODE", False)

    client = TestClient(app)
    cust_id = uuid.uuid4()
    cust = Customer(
        id=cust_id,
        user_id=None,  # Passwordless customer has no record in users table
        full_name="Rajesh Verma",
        phone="+919811122233",
        email="rajesh.verma@example.com",
        is_verified=True,
    )
    test_db.add(cust)
    test_db.commit()

    cust_token = _customer_token(cust, verified=True)
    session_id = f"voice_fresh_cust_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        ws.send_text(json.dumps({"type": "auth", "token": cust_token}))

        # 1. Expect session_started
        start_raw = ws.receive_text()
        start_data = json.loads(start_raw)
        assert start_data["type"] == "session_started"
        assert start_data["session_id"] == session_id

        # 2. Expect greeting (after optional language_changed en-US frame)
        greet_data = json.loads(ws.receive_text())
        if greet_data.get("type") == "language_changed":
            assert greet_data.get("language") == "en-US"
            greet_data = json.loads(ws.receive_text())
        assert greet_data["type"] == "transcript"

        ws.send_text(json.dumps({"type": "stop"}))

    # Verify conversation created with correct customer_id
    conv = test_db.execute(select(Conversation).where(Conversation.session_id == session_id)).scalar_one_or_none()
    assert conv is not None
    assert conv.customer_id == cust_id

    # Verify audit log recorded without foreign key violation
    audits = test_db.execute(
        select(AuditLog).where(AuditLog.resource_id == session_id)
    ).scalars().all()
    assert len(audits) >= 1
    for a in audits:
        assert a.user_id is None  # Safe: must be None for customer without user record
        assert a.user_role == "customer"


def test_voice_ws_expired_token(test_db: Session):
    """
    Requirement 9: An expired JWT must be strictly rejected with WS 1008
    and reason 'Invalid or expired authentication token.'
    """
    from datetime import timedelta
    client = TestClient(app)

    expired_token = create_access_token(
        data={"sub": str(uuid.uuid4()), "role": "customer", "is_verified": True},
        expires_delta=timedelta(seconds=-120),  # Expired 2 minutes ago
    )
    session_id = f"voice_expired_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        ws.send_text(json.dumps({"type": "auth", "token": expired_token}))
        close_frame = ws.receive()
        assert close_frame["type"] == "websocket.close"
        assert close_frame["code"] == 1008


def test_voice_ws_invalid_token():
    """
    Requirement 9: Invalid or tampered tokens must be strictly rejected with WS 1008.
    """
    client = TestClient(app)
    session_id = f"voice_invalid_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        ws.send_text(json.dumps({"type": "auth", "token": "not.a.valid.jwt.token"}))
        close_frame = ws.receive()
        assert close_frame["type"] == "websocket.close"
        assert close_frame["code"] == 1008


def test_voice_ws_bearer_prefix_tolerance(test_db: Session):
    """
    Requirement 4: Clients passing 'Bearer <token>' in the handshake frame
    must be cleanly tolerated and authenticated without policy failure.
    """
    from app.api.v1.auth import _customer_token
    client = TestClient(app)

    cust = Customer(
        id=uuid.uuid4(),
        full_name="Anita Roy",
        phone="+919822233344",
        email="anita.roy@example.com",
        is_verified=True,
    )
    test_db.add(cust)
    test_db.commit()

    raw_token = _customer_token(cust, verified=True)
    bearer_token = f"Bearer {raw_token}"
    session_id = f"voice_bearer_{uuid.uuid4().hex[:8]}"

    with client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        ws.send_text(json.dumps({"type": "auth", "token": bearer_token}))
        start_raw = ws.receive_text()
        start_data = json.loads(start_raw)
        assert start_data["type"] == "session_started"
        ws.send_text(json.dumps({"type": "stop"}))


def test_voice_ws_backend_restart_persistence(test_db: Session):
    """
    Requirement 5 & 9: Simulates server reload/restart ensuring that SECRET_KEY
    remains stable, and tokens generated prior to restart remain authentic and valid.
    """
    from app.core.config import settings
    from app.core.security import decode_access_token
    from app.api.v1.auth import _customer_token

    # Verify SECRET_KEY is deterministic and non-empty
    assert settings.SECRET_KEY is not None
    assert len(settings.SECRET_KEY) >= 32

    cust = Customer(
        id=uuid.uuid4(),
        full_name="Kavita Nair",
        phone="+919833344455",
        email="kavita.nair@example.com",
        is_verified=True,
    )
    test_db.add(cust)
    test_db.commit()

    token = _customer_token(cust, verified=True)

    # Decode and verify
    claims = decode_access_token(token)
    assert claims["customer_id"] == str(cust.id)
    assert claims["is_verified"] is True

    # Re-connect through a fresh TestClient representing a restarted server session
    fresh_client = TestClient(app)
    session_id = f"voice_restart_{uuid.uuid4().hex[:8]}"

    with fresh_client.websocket_connect(f"/ws/voice/{session_id}") as ws:
        ws.send_text(json.dumps({"type": "auth", "token": token}))
        start_raw = ws.receive_text()
        start_data = json.loads(start_raw)
        assert start_data["type"] == "session_started"
        ws.send_text(json.dumps({"type": "stop"}))



def test_same_session_duplicate_connection_rejected_and_reopen(auth_tokens):
    from starlette.websockets import WebSocketDisconnect
    from app.api.v1 import voice_ws
    client = TestClient(app)
    sid = f'lease_{uuid.uuid4().hex}'
    path = f'/ws/voice/{sid}'
    auth = {'type': 'auth', 'token': auth_tokens['customer']}
    with client.websocket_connect(path) as first:
        first.receive = _receive_with_timeout.__get__(first, type(first))
        first.send_json(auth)
        assert first.receive_json()['type'] == 'session_started'
        with client.websocket_connect(path) as duplicate:
            duplicate.receive = _receive_with_timeout.__get__(duplicate, type(duplicate))
            duplicate.send_json(auth)
            with pytest.raises(WebSocketDisconnect) as exc:
                duplicate.receive_json()
            assert exc.value.code == 1008
            assert 'already connected' in exc.value.reason
        first.send_json({'type':'ping'})
        for _ in range(12):
            msg = first.receive()
            if 'text' in msg and json.loads(msg['text']).get('type') == 'pong':
                break
        else:
            pytest.fail('Original connection did not respond after rejecting duplicate')
        first.send_json({'type':'stop'})
        for _ in range(12):
            if first.receive()['type'] == 'websocket.close':
                break
        else:
            pytest.fail('Original connection did not close')
    assert sid not in voice_ws._active_voice_sessions
    with client.websocket_connect(path) as reopened:
        reopened.receive = _receive_with_timeout.__get__(reopened, type(reopened))
        reopened.send_json(auth)
        assert reopened.receive_json()['type'] == 'session_started'
        reopened.send_json({'type':'stop'})
        for _ in range(12):
            if reopened.receive()['type'] == 'websocket.close':
                break
        else:
            pytest.fail('Reopened connection did not close')
    assert sid not in voice_ws._active_voice_sessions


@pytest.mark.parametrize("role", ["unknown", "", None])
def test_voice_ws_rejects_unrecognized_roles(auth_tokens, role):
    token = create_access_token({"sub": str(auth_tokens["customer_user"].id), "role": role})
    with TestClient(app).websocket_connect("/ws/voice/invalid_role") as ws:
        ws.send_json({"type": "auth", "token": token})
        assert ws.receive()["code"] == 1008


@pytest.mark.parametrize("account_change", ["disabled", "role_changed", "wrong_company", "invalid_company"])
def test_voice_ws_revalidates_account_and_company(auth_tokens, test_db, account_change):
    user = auth_tokens["customer_user"]
    claims = {"sub": str(user.id), "role": "customer"}
    if account_change == "disabled":
        user.is_active = False
    elif account_change == "role_changed":
        user.role = "admin"
    elif account_change == "wrong_company":
        company = Company(name="Company R6 A")
        test_db.add(company)
        test_db.flush()
        user.company_id = company.id
        claims["company_id"] = str(uuid.uuid4())
    else:
        claims["company_id"] = "not-a-uuid"
    test_db.commit()
    token = create_access_token(claims)
    with TestClient(app).websocket_connect("/ws/voice/changed_account") as ws:
        ws.send_json({"type": "auth", "token": token})
        assert ws.receive()["code"] == 1008


def test_voice_ws_rejects_missing_super_owner():
    token = create_access_token({"sub": str(uuid.uuid4()), "role": "super_owner"})
    with TestClient(app).websocket_connect("/ws/voice/missing_owner") as ws:
        ws.send_json({"type": "auth", "token": token})
        assert ws.receive()["code"] == 1008


def test_voice_ws_passwordless_customer_cannot_claim_company(test_db):
    cust = Customer(full_name="Guest R6", phone="555001", is_verified=True)
    test_db.add(cust)
    test_db.commit()
    token = create_access_token({"sub": str(cust.id), "customer_id": str(cust.id), "role": "customer", "company_id": str(uuid.uuid4())})
    with TestClient(app).websocket_connect("/ws/voice/guest_scope") as ws:
        ws.send_json({"type": "auth", "token": token})
        assert ws.receive()["code"] == 1008


@pytest.mark.parametrize("scenario", ["existing_customer", "different_session", "missing_marker"])
def test_local_test_voice_session_scope(test_db, monkeypatch, scenario):
    monkeypatch.setattr(settings, "LOCAL_VOICE_TEST_MODE", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    sid = "local_scope_test"
    claims = {"sub": "local_tester_scope", "role": "local_tester", "is_local_test": True}
    if scenario == "existing_customer":
        cust = Customer(full_name="Scope Customer", phone="555002")
        test_db.add(cust)
        test_db.flush()
        test_db.add(Conversation(session_id=sid, customer_id=cust.id))
        test_db.commit()
    elif scenario == "different_session":
        claims["session_id"] = "other_session"
    else:
        del claims["is_local_test"]
    with TestClient(app).websocket_connect(f"/ws/voice/{sid}") as ws:
        ws.send_json({"type": "auth", "token": create_access_token(claims)})
        assert ws.receive()["code"] == 1008


@pytest.mark.parametrize('include_claim', [True, False])
def test_voice_ws_derives_current_company(auth_tokens, test_db, monkeypatch, include_claim):
    from app.api.v1 import voice_ws
    user = auth_tokens['customer_user']
    company = Company(name='Current tenant R6')
    test_db.add(company)
    test_db.flush()
    user.company_id = company.id
    test_db.commit()
    expected = company.id
    claims = {'sub': str(user.id), 'role': 'customer'}
    if include_claim:
        claims['company_id'] = str(expected)
    seen = []
    original = voice_ws.VoiceSessionOrchestrator
    def capture(**kwargs):
        seen.append(kwargs['company_id'])
        return original(**kwargs)
    monkeypatch.setattr(voice_ws, 'VoiceSessionOrchestrator', capture)
    with TestClient(app).websocket_connect('/ws/voice/current_company') as ws:
        ws.send_json({'type': 'auth', 'token': create_access_token(claims)})
        assert ws.receive_json()['type'] == 'session_started'
        ws.send_json({'type': 'stop'})
    assert seen == [expected]


def test_r9_abnormal_disconnect_recovers_only_read_preferences(auth_tokens, monkeypatch):
    from app.api.v1 import voice_ws
    from app.services.voice.recovery import ReadRecoveryStore
    from app.services.real_estate.requirements import ExtractedCustomerRequirements
    monkeypatch.setattr(voice_ws, 'read_recovery', ReadRecoveryStore())
    original = voice_ws.VoiceSessionOrchestrator
    seen = []
    def capture(**kwargs):
        result = original(**kwargs)
        seen.append(result)
        return result
    monkeypatch.setattr(voice_ws, 'VoiceSessionOrchestrator', capture)
    sid = 'r9_recovery_' + uuid.uuid4().hex
    path = f'/ws/voice/{sid}'
    auth = {'type':'auth', 'token':auth_tokens['customer']}
    client = TestClient(app)
    with client.websocket_connect(path) as ws:
        ws.receive = _receive_with_timeout.__get__(ws, type(ws))
        ws.send_json(auth)
        start = ws.receive_json()
        assert start['read_recovery_supported'] and not start['read_context_restored']
        ws.send_json({'type':'text','content':'Show me two BHK apartments in Bangalore within one crore.'})
        for _ in range(30):
            frame = ws.receive()
            if 'text' in frame and json.loads(frame['text']).get('type') == 'tool_call_complete':
                break
        else:
            pytest.fail('No completed property query')
        req = seen[0].session_state.requirements.model_copy(deep=True)
        # Require an actual populated search preference from the processed utterance.
        assert req.preferred_city or req.configuration_type or req.allowed_bhks
        ws.close(code=1006)
    assert sid not in voice_ws._active_voice_sessions
    with client.websocket_connect(path) as ws:
        ws.receive = _receive_with_timeout.__get__(ws, type(ws))
        ws.send_json({**auth, 'resume_read_context':True})
        start = ws.receive_json()
        assert start['read_context_restored'] is True
        assert start['read_recovery_supported'] is False
        restored = seen[1]
        assert restored.session_state.requirements.model_dump(exclude={'clarification_prompt'}) == req.model_dump(exclude={'clarification_prompt'})
        assert restored.session_state.selected_property is None
        assert restored.session_state.recommended_properties == []
        assert restored._booking_otp is None and restored._approved_booking_args is None
        for _ in range(10):
            frame = ws.receive()
            if 'text' in frame:
                event = json.loads(frame['text'])
                if event.get('type') == 'transcript' and event.get('role') == 'assistant':
                    assert 'connection was interrupted' in event['delta']
                    break
        else:
            pytest.fail('Recovery notice missing')
        ws.send_json({'type':'stop'})
    # Consumed checkpoint must not authorize another resume.
    with client.websocket_connect(path) as ws:
        ws.send_json({**auth, 'resume_read_context':True})
        assert ws.receive()['code'] == 1008


def test_r9_super_owner_cannot_append_to_customer_session(auth_tokens, test_db):
    customer = test_db.scalar(select(Customer).where(Customer.user_id == auth_tokens['customer_user'].id))
    sid = 'r9_super_owner_' + uuid.uuid4().hex
    test_db.add(Conversation(session_id=sid, customer_id=customer.id))
    test_db.commit()
    with TestClient(app).websocket_connect(f'/ws/voice/{sid}') as ws:
        ws.send_json({'type':'auth','token':auth_tokens['super_owner']})
        assert ws.receive()['code'] == 1008


def test_r9_unreadable_history_rejected_before_provider_start(auth_tokens, test_db, monkeypatch):
    from app.api.v1 import voice_ws
    customer = test_db.scalar(select(Customer).where(Customer.user_id == auth_tokens['customer_user'].id))
    sid = 'r9_history_' + uuid.uuid4().hex
    test_db.add(Conversation(session_id=sid, customer_id=customer.id, encrypted_transcript='unreadable ciphertext'))
    test_db.commit()
    def no_provider():
        pytest.fail('Provider must not start when previous history cannot be authenticated')
    monkeypatch.setattr(voice_ws, 'get_voice_driver', no_provider)
    with TestClient(app).websocket_connect(f'/ws/voice/{sid}') as ws:
        ws.send_json({'type':'auth','token':auth_tokens['customer']})
        msg = ws.receive()
        assert msg['code'] == 1008 and 'Previous history unavailable' in msg['reason']
    test_db.expire_all()
    assert test_db.scalar(select(Conversation).where(Conversation.session_id==sid)).encrypted_transcript == 'unreadable ciphertext'


def test_r10_abnormal_disconnect_restores_historical_search_filters(auth_tokens, monkeypatch):
    from app.api.v1 import voice_ws
    from app.services.voice.recovery import ReadRecoveryStore
    monkeypatch.setattr(voice_ws, 'read_recovery', ReadRecoveryStore())
    original = voice_ws.VoiceSessionOrchestrator
    seen = []
    def capture(**kwargs):
        result = original(**kwargs)
        seen.append(result)
        if len(seen) == 1:
            state = result.session_state
            state.requirements.preferred_city = 'Chennai'
            state.initial_requirements = {'preferred_city':'Bangalore','budget_max':10000000}
            state.previous_search_requirements = {'city':'Bangalore','max_budget':10000000}
            state.removed_requirements = {'budget_max':10000000}
        return result
    monkeypatch.setattr(voice_ws, 'VoiceSessionOrchestrator', capture)
    sid = 'r10_history_' + uuid.uuid4().hex
    path = f'/ws/voice/{sid}'
    auth = {'type':'auth','token':auth_tokens['customer']}
    client = TestClient(app)
    with client.websocket_connect(path) as ws:
        ws.receive = _receive_with_timeout.__get__(ws, type(ws))
        ws.send_json(auth)
        assert ws.receive_json()['read_recovery_supported']
        ws.close(code=1006)
    with client.websocket_connect(path) as ws:
        ws.receive = _receive_with_timeout.__get__(ws, type(ws))
        ws.send_json({**auth,'resume_read_context':True})
        assert ws.receive_json()['read_context_restored']
        state=seen[1].session_state
        assert state.requirements.preferred_city=='Chennai' and state.requirements.budget_max is None
        assert state.initial_requirements['budget_max']=='10000000'
        assert state.previous_search_requirements['city']=='Bangalore'
        assert state.removed_requirements['budget_max']=='10000000'
        assert state.selected_property is None and seen[1]._booking_otp is None
        ws.send_json({'type':'stop'})


def test_r14_recall_revalidates_previous_recommendations_after_reconnect(auth_tokens, monkeypatch):
    from app.api.v1 import voice_ws
    from app.services.voice.recovery import ReadRecoveryStore
    from app.services.real_estate.demo_dataset import DemoDatasetService
    monkeypatch.setattr(voice_ws, 'read_recovery', ReadRecoveryStore())
    svc=DemoDatasetService.get_instance()
    pid, project=next((pid,p) for pid,p in svc.projects.items() if svc._is_publishable_project(p))
    original=voice_ws.VoiceSessionOrchestrator
    seen=[]
    def capture(**kwargs):
        orch=original(**kwargs); seen.append(orch)
        if len(seen)==1:
            orch.session_state.recommended_properties=[{'project_id':pid,'project_name':project['Project_Name'],'price':'old value'}]
        return orch
    monkeypatch.setattr(voice_ws, 'VoiceSessionOrchestrator', capture)
    sid='r14_recall_'+uuid.uuid4().hex
    auth={'type':'auth','token':auth_tokens['customer']}
    client=TestClient(app)
    with client.websocket_connect('/ws/voice/'+sid) as ws:
        ws.receive=_receive_with_timeout.__get__(ws,type(ws))
        ws.send_json(auth)
        assert ws.receive_json()['read_recovery_supported']
        ws.close(code=1006)
    with client.websocket_connect('/ws/voice/'+sid) as ws:
        ws.receive=_receive_with_timeout.__get__(ws,type(ws))
        ws.send_json({**auth,'resume_read_context':True})
        assert ws.receive_json()['read_context_restored']
        assert not seen[1].session_state.recommended_properties
        ws.send_json({'type':'text','content':'Show my previous recommendations.'})
        for _ in range(40):
            frame=ws.receive()
            if 'text' not in frame: continue
            event=json.loads(frame['text'])
            if event.get('type')=='transcript' and 'Earlier recommendations still published' in event.get('delta',''):
                assert project['Project_Name'] in event['delta']
                assert 'old value' not in event['delta']
                break
        else: pytest.fail('Revalidated recommendation summary missing')
        assert not seen[1].session_state.recommended_properties
        assert seen[1].session_state.selected_property is None and seen[1]._booking_otp is None
        ws.send_json({'type':'stop'})
