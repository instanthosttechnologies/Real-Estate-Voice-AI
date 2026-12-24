import asyncio
from datetime import datetime, timedelta, timezone
import pytest

from app.services.voice.base import AudioFormat
from app.services.voice.nova_sonic_driver import AmazonNovaSonicDriver


class FakeConnection:
    def __init__(self):
        self.events = []

    async def send_event(self, event):
        self.events.append(event)


def setup():
    driver = AmazonNovaSonicDriver(transport=object())
    sid = "h02b2a"

    old = FakeConnection()
    new = FakeConnection()

    meta = {
        "connection": old,
        "prompt_name": "old-prompt",
        "audio_content_name": "old-audio",
        "stream_gen": 1,
        "lifecycle_phase": "streaming",
        "stream_lock": asyncio.Lock(),
        "format": AudioFormat.PCM_16KHZ_16BIT_MONO,
        "last_audio_input_at": (
            datetime.now(timezone.utc) - timedelta(seconds=120)
        ),
    }

    driver._active_sessions[sid] = meta
    driver._session_queues[sid] = asyncio.Queue()

    return driver, sid, meta, old, new


def rotate(meta, new):
    meta.update(
        connection=new,
        prompt_name="new-prompt",
        audio_content_name="new-audio",
        stream_gen=2,
        last_audio_input_at=datetime.now(timezone.utc),
    )


@pytest.mark.asyncio
async def test_queued_writes_cannot_cross_stream_generation():
    driver, sid, meta, old, new = setup()

    async with meta["stream_lock"]:
        audio = asyncio.create_task(
            driver.send_audio_chunk(sid, b"\x00\x00")
        )

        text = asyncio.create_task(
            driver.send_text_input(sid, "old text")
        )

        tool = asyncio.create_task(
            driver.send_tool_result(sid, "old-tool", {"ok": True})
        )

        await asyncio.sleep(0)
        rotate(meta, new)

    results = await asyncio.gather(
        audio, text, tool,
        return_exceptions=True,
    )

    assert results[0] is None
    assert isinstance(results[1], RuntimeError)
    assert isinstance(results[2], RuntimeError)
    assert not old.events
    assert not new.events
    assert driver._session_queues[sid].empty()


@pytest.mark.asyncio
async def test_current_stream_writes_and_echo_still_work():
    driver, sid, meta, old, new = setup()

    rotate(meta, new)

    await driver.send_audio_chunk(sid, b"\x00\x00")
    await driver.send_text_input(sid, "current text")

    await driver.send_tool_result(
        sid, "current-tool", {"ok": True}
    )

    assert not old.events
    assert len(new.events) == 7

    assert all(
        e["event"][next(iter(e["event"]))].get("promptName")
        == "new-prompt"
        for e in new.events
    )

    assert driver._session_queues[sid].qsize() == 1


@pytest.mark.asyncio
async def test_keepalive_does_not_write_old_stream():
    driver, sid, meta, old, new = setup()

    async with meta["stream_lock"]:
        task = asyncio.create_task(
            driver._keepalive_audio_stream(sid, 60, 0)
        )

        await asyncio.sleep(0)
        await asyncio.sleep(0)

        rotate(meta, new)

    try:
        await asyncio.sleep(0)
        await asyncio.sleep(0)

        assert not old.events
        assert not new.events

    finally:
        task.cancel()
        await asyncio.gather(
            task,
            return_exceptions=True,
        )
