import pytest

from app.services.voice.booking_confirmation import (
    BookingConfirmationGate,
)


def booking_args():
    return {
        "project_id": "BM-TEST",
        "property_name": "Example Residence",
        "customer_id": "test-customer",
        "customer_name": "Demo Visitor",
        "contact_number": "9999999999",
        "visit_date": "2026-12-08",
        "visit_time": "05:00 PM",
    }


def prepare_gate():
    gate = BookingConfirmationGate()
    gate.prepare(booking_args(), "turn-1")

    gate.observe_assistant(
        "Your requested visit is to Example Residence "
        "on 2026-12-08 at 05:00 PM. "
        "Shall I confirm your appointment?",
        "turn-1",
    )

    return gate


def test_booking_cannot_commit_without_approval():
    gate = prepare_gate()
    assert gate.consume("turn-1") is None


@pytest.mark.parametrize(
    "reply",
    [
        "Yes",
        "Okay",
        "Yes, please confirm.",
        "Okay, book it.",
        "Go ahead",
        "Yeah, please confirm.",
        "Confirm.",
        "Yeah, confirm, book this.",
        "Yeah, it's confirmed.",
        "Please book this appointment.",
        "Go ahead and confirm.",
        "Yes, confirm my appointment.",
    ],
)
def test_explicit_confirmation(reply):
    gate = prepare_gate()
    gate.observe_customer(reply, "turn-2")

    approved = gate.consume("turn-2")

    assert approved is not None
    assert approved["project_id"] == "BM-TEST"
    assert approved["visit_date"] == "2026-12-08"


@pytest.mark.parametrize(
    "reply",
    [
        "No",
        "Don't book it",
        "Let me think",
        "Yes, but change it to 4 PM",
        "I want another apartment",
        "Not now",
        "Can you show amenities first?",
        "Wait a minute.",
        "Not tomorrow.",
        "Is it confirmed?",
        "I haven't confirmed it.",
        "Yes, but change the property.",
        "Yes, but change it to 4 PM.",
    ],
)
def test_rejection_or_correction_invalidates_request(reply):
    gate = prepare_gate()
    gate.observe_customer(reply, "turn-2")

    assert gate.pending is None
    assert gate.consume("turn-2") is None


def test_confirmation_is_single_use():
    gate = prepare_gate()
    gate.observe_customer("Yes", "turn-2")

    assert gate.consume("turn-2") is not None
    assert gate.consume("turn-2") is None


def test_same_turn_cannot_authorize_booking():
    gate = prepare_gate()
    gate.observe_customer("Yes", "turn-1")

    assert gate.consume("turn-1") is None


def test_confirmation_without_question_is_rejected():
    gate = BookingConfirmationGate()
    gate.prepare(booking_args(), "turn-1")
    gate.observe_customer("Yes", "turn-2")

    assert gate.consume("turn-2") is None


def test_wrong_turn_cannot_consume_approval():
    gate = prepare_gate()
    gate.observe_customer("Yes", "turn-2")

    assert gate.consume("turn-3") is None


def test_original_booking_details_are_frozen():
    gate = BookingConfirmationGate()

    arguments = booking_args()
    gate.prepare(arguments, "turn-1")

    arguments["visit_time"] = "11:00 AM"

    assert gate.pending["visit_time"] == "05:00 PM"


def test_confirmation_expiry():
    gate = prepare_gate()
    gate.created_at -= 181

    gate.observe_customer("Yes", "turn-2")

    assert gate.consume("turn-2") is None


def test_sessions_are_independent():
    first = prepare_gate()
    second = BookingConfirmationGate()

    first.observe_customer("Yes", "turn-2")

    assert first.consume("turn-2") is not None
    assert second.consume("turn-2") is None


def test_session_cleanup_discards_request():
    gate = prepare_gate()
    gate.clear()

    assert gate.pending is None
    assert gate.consume("turn-2") is None


def test_confirmation_question_mark_is_not_an_approval():
    gate = prepare_gate()
    assert gate.observe_customer("Is it confirmed?", "turn-2") is False
    assert gate.pending is None


@pytest.mark.parametrize(
    "proposal_reply",
    [
        "Southpoint Court on December 8. Shall I confirm your appointment?",
        "Southpoint Court at 5 PM. Shall I confirm your appointment?",
        "Another property on 2026-12-08 at 5 PM. Shall I confirm your appointment?",
    ],
)
def test_confirmation_is_not_armed_until_property_date_and_time_are_read_back(proposal_reply):
    gate = BookingConfirmationGate()
    gate.prepare(booking_args(), "turn-1")
    gate.observe_assistant(proposal_reply, "turn-1")

    assert gate.confirmation_asked is False
    assert gate.observe_customer("Confirm", "turn-2") is False
    assert gate.consume("turn-2") is None
