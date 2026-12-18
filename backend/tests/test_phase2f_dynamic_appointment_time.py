import pytest

from app.services.real_estate.appointment_booking_service import (
    normalize_visit_time_slot,
)


@pytest.mark.parametrize(
    "requested, expected",
    [
        ("10 AM", "10:00 AM - 11:00 AM"),
        ("11 AM", "11:00 AM - 12:00 PM"),
        ("2 PM", "02:00 PM - 03:00 PM"),
        ("3 PM", "03:00 PM - 04:00 PM"),
        ("three PM", "03:00 PM - 04:00 PM"),
        ("three p m", "03:00 PM - 04:00 PM"),
        ("3:30 PM", "03:30 PM - 04:30 PM"),
        ("three thirty PM", "03:30 PM - 04:30 PM"),
        ("3:15 PM", "03:15 PM - 04:15 PM"),
        ("4 PM", "04:00 PM - 05:00 PM"),
        ("5 PM", "05:00 PM - 06:00 PM"),
        ("15:00", "03:00 PM - 04:00 PM"),
        ("05:00 PM - 06:00 PM", "05:00 PM - 06:00 PM"),
    ]
)
def test_requested_time_is_preserved(requested, expected):
    assert normalize_visit_time_slot(requested) == expected


@pytest.mark.parametrize(
    "requested",
    [
        "",
        "unknown",
        "25:00",
        "3:99 PM",
        "7 AM",
        "6 PM",
        "5:30 PM",
        "13 PM",
    ]
)
def test_invalid_or_closed_hours_rejected(requested):
    with pytest.raises(ValueError):
        normalize_visit_time_slot(requested)
