import asyncio
import pytest
from app.services.voice.nova_sonic_driver import AmazonNovaSonicDriver


class FakeConnection:
    def __init__(self, fail=False):
        self.events = []
        self.closed = False
        self.fail = fail

    async def send_event(self, event):
        if self.fail and "promptStart" in event.get("event", {}):
            raise RuntimeError("Synthetic handshake failure")
        self.events.append(event)

    async def close(self):
        self.closed = True

    async def receive_events(self):
        await asyncio.Event().wait()
        if False:
            yield {}


class FakeTransport:
    def __init__(self, fail=False):
        self.connections = []
        self.fail = fail

    async def open_stream(self, **kwargs):
        conn = FakeConnection(self.fail)
        self.connections.append(conn)
        return conn


def setup(fail=False):
    transport = FakeTransport(fail)
    driver = AmazonNovaSonicDriver(transport=transport)

    sid = "h02b1-test"
    old = FakeConnection()

    meta = {
        "connection": old,
        "language": "en-US",
        "voice_id": "matthew",
        "preamble": "Context: Chennai.",
        "stream_lock": asyncio.Lock(),
        "lifecycle_phase": "streaming",
        "is_in_turn": False,
        "max_renewals": 4,
        "stream_gen": 1,
    }

    driver._active_sessions[sid] = meta
    driver._session_queues[sid] = asyncio.Queue()

    return driver, sid, meta, old, transport


async def cleanup(driver, sid, meta):
    receiver = meta.get("receiver_task")

    if receiver:
        receiver.cancel()
        await asyncio.gather(
            receiver,
            return_exceptions=True,
        )

    driver.release_session(sid)


@pytest.mark.asyncio
async def test_provider_switch_roundtrip():
    driver, sid, meta, old, transport = setup()

    try:
        assert await driver.switch_language(
            sid, "hi-IN", "kiara",
            "Hindi. Context: Chennai.",
        )

        assert old.closed

        assert (
            meta["language"],
            meta["voice_id"],
            meta["stream_gen"],
        ) == ("hi-IN", "kiara", 2)

        prompt = next(
            e["event"]["promptStart"]
            for e in transport.connections[0].events
            if "promptStart" in e["event"]
        )

        assert prompt["audioOutputConfiguration"]["voiceId"] == "kiara"

        assert await driver.switch_language(
            sid, "en-IN", "matthew",
            "English. Context: Chennai.",
        )

        assert (
            meta["language"],
            meta["voice_id"],
            meta["stream_gen"],
        ) == ("en-US", "matthew", 3)

        assert transport.connections[0].closed

    finally:
        await cleanup(driver, sid, meta)


@pytest.mark.asyncio
async def test_provider_switch_rejects_busy_or_invalid():
    driver, sid, meta, old, transport = setup()

    try:
        assert not await driver.switch_language(
            sid, "fr-FR", "kiara", "Context"
        )

        assert not await driver.switch_language(
            sid, "hi-IN", "matthew", "Context"
        )

        meta["is_in_turn"] = True

        assert not await driver.switch_language(
            sid, "hi-IN", "kiara", "Context"
        )

        assert not old.closed
        assert not transport.connections

    finally:
        await cleanup(driver, sid, meta)


@pytest.mark.asyncio
async def test_provider_switch_failure_is_not_success():
    driver, sid, meta, old, transport = setup(fail=True)

    try:
        assert not await driver.switch_language(
            sid, "hi-IN", "kiara", "Context"
        )

        assert meta["language"] == "en-US"
        assert meta["voice_id"] == "matthew"
        assert meta["lifecycle_phase"] == "error"
        assert meta["connection"] is None
        assert transport.connections[0].closed

        assert not await driver.renew_stream(sid)

    finally:
        await cleanup(driver, sid, meta)
