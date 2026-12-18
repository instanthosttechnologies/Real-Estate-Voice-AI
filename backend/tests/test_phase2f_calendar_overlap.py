import pytest

from app.services.real_estate.appointment_booking_service import (
    appointment_times_overlap,
    appointment_time_bounds,
)


@pytest.mark.parametrize(
    "first, second, expected",
    [
        ("3 PM", "3 PM", True),
        ("3 PM", "3:30 PM", True),
        ("3 PM", "2:30 PM", True),
        ("3 PM", "4 PM", False),
        ("3 PM", "2 PM", False),
        ("10 AM", "11 AM", False),
        ("10 AM", "10:15 AM", True),
        ("11:30 AM", "12 PM", True),
        ("5 PM", "4 PM", False),
        ("4:30 PM", "5 PM", True),
    ],
)
def test_appointment_overlap(first, second, expected):
    assert appointment_times_overlap(first, second) == expected


def test_canonical_interval():
    assert appointment_time_bounds(
        "03:00 PM - 04:00 PM"
    ) == (900, 960)


def test_existing_interval():
    assert appointment_time_bounds(
        "05:00 PM - 06:00 PM"
    ) == (1020, 1080)
