"""Permanent automated regression tests for V4 Hindi/Hinglish booking date, confirmation, OTP, and utterance helpers."""
import datetime
import pytest

from app.services.real_estate.booking_date import extract_hindi_time_period, resolve_booking_date
from app.services.real_estate.utterance import extract_property_ordinal, normalize_property_terms
from app.services.voice.booking_confirmation import BookingConfirmationGate
from app.services.booking_otp import normalize_spoken_otp_digits

ANCHOR = datetime.date(2026, 12, 28)  # Monday


@pytest.mark.parametrize(
    "text,expected",
    [
        ("आज", datetime.date(2026, 12, 28)),
        ("कल", datetime.date(2026, 12, 29)),
        ("परसों", datetime.date(2026, 12, 30)),
        ("aaj", datetime.date(2026, 12, 28)),
        ("kal", datetime.date(2026, 12, 29)),
        ("parso", datetime.date(2026, 12, 30)),
        ("मंगलवार", datetime.date(2026, 12, 29)),
        ("बुधवार", datetime.date(2026, 12, 30)),
        ("शुक्रवार", datetime.date(2027, 1, 1)),
        ("शनिवार", datetime.date(2027, 1, 2)),
        ("रविवार", datetime.date(2027, 1, 3)),
        ("३० दिसंबर", datetime.date(2026, 12, 30)),
        ("2 जनवरी", datetime.date(2027, 1, 2)),
    ],
)
def test_hindi_and_hinglish_booking_dates(text, expected):
    assert resolve_booking_date(text, today=ANCHOR) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("सुबह 10 बजे", "morning"),
        ("subah", "morning"),
        ("दोपहर 2 बजे", "afternoon"),
        ("dopahar", "afternoon"),
        ("शाम 5 बजे", "evening"),
        ("shaam", "evening"),
        ("रात 8 बजे", "night"),
    ],
)
def test_hindi_time_period_extraction(text, expected):
    assert extract_hindi_time_period(text) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("एक दो तीन चार पांच छह", "123456"),
        ("४५६७८९", "456789"),
        ("ek do teen char panch che", "123456"),
        ("शून्य सात आठ नौ एक दो", "078912"),
        ("zero four five six seven eight", "045678"),
    ],
)
def test_spoken_hindi_and_devanagari_otp_normalization(text, expected):
    assert normalize_spoken_otp_digits(text) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("हाँ बुक कर दीजिए", True),
        ("जी हाँ कन्फर्म", True),
        ("haan book kar dijiye", True),
        ("नहीं रुकिए", False),
        ("haan confirm kar do?", False),
        ("शायद बाद में", False),
    ],
)
def test_hindi_booking_confirmation_gate(text, expected):
    gate = BookingConfirmationGate()
    proposal = {
        "project_id": "BM0001",
        "property_name": "Test Villa",
        "visit_date": "2026-12-29",
        "visit_time": "10:00 AM",
    }
    gate.prepare(proposal, turn_id="t1")
    gate.observe_assistant(
        "Test Villa on 2026-12-29 at 10:00 AM. Shall I confirm your appointment?",
        turn_id="t1",
    )
    assert gate.observe_customer(text, turn_id="t2") is expected


def test_hindi_utterance_cities_amenities_and_ordinals():
    q1 = normalize_property_terms("हैदराबाद में दो बीएचके फ्लैट और जिम चाहिए।")
    assert "hyderabad" in q1 and "two" in q1 and "bhk" in q1 and "apartment" in q1 and "gym" in q1

    q2 = normalize_property_terms("कोयंबटूर में प्लॉट और पार्किंग चाहिए।")
    assert "coimbatore" in q2 and "plot" in q2 and "parking" in q2

    assert extract_property_ordinal("चौथी प्रॉपर्टी दिखाइए") == 4
    assert extract_property_ordinal("पांचवीं प्रॉपर्टी") == 5


@pytest.mark.parametrize(
    "text,expected",
    [
        ("कल सुबह दस बजे", "10:00 AM"),
        ("आज शाम पांच बजे", "05:00 PM"),
        ("परसों दोपहर दो बजे", "02:00 PM"),
        ("Kal subah 10 baje", "10:00 AM"),
        ("Shaam ko 5 baje", "05:00 PM"),
        ("कल सुबह", None),
        ("meeting tomorrow", None),
    ],
)
def test_resolve_hindi_time_slot_runtime_helper(text, expected):
    from app.services.real_estate.booking_date import resolve_hindi_time_slot
    assert resolve_hindi_time_slot(text) == expected


@pytest.mark.asyncio
async def test_spoken_otp_privacy_never_enters_transcript_or_logs(caplog):
    import json
    from unittest.mock import patch
    from app.services.voice.mock_driver import MockVoiceDriver
    from app.services.voice.orchestrator import VoiceSessionOrchestrator
    from app.services.booking_otp import BookingChallenge
    import time

    sent = []

    async def capture(msg):
        sent.append(msg)

    orch = VoiceSessionOrchestrator("otp-priv-sess", MockVoiceDriver(), None, language="hi-IN", voice_id="kiara")
    orch.is_active = True
    orch.customer_id = "cust-123"
    challenge = BookingChallenge(
        id="ch-1", customer_id="cust-123", session_id="otp-priv-sess", turn_id="t1",
        arguments={"project_id": "BM0001"}, email="test@example.com", digest="deadbeef",
        expires_at=time.monotonic() + 300,
    )
    orch._booking_otp = challenge

    with caplog.at_level("DEBUG"):
        await orch.confirm_booking_otp("ch-1", "एक दो तीन चार पांच छह", capture)

    assert len(sent) == 1
    payload = json.loads(sent[0])
    assert payload["type"] == "booking_otp_result"
    # Raw OTP digits (English or Hindi) must NEVER leak into response payload, transcripts, or logs
    assert "123456" not in json.dumps(sent)
    assert "एक दो तीन" not in json.dumps(sent)
    assert "123456" not in caplog.text
    assert "एक दो तीन" not in caplog.text
    assert all("123456" not in str(e) for e in getattr(orch, "transcript_entries", []))
