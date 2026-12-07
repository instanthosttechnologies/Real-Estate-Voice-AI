
from datetime import date, datetime, timedelta, timezone


INDIA_TIMEZONE = timezone(
    timedelta(hours=5, minutes=30)
)


def resolve_booking_date(value, *, today=None):
    """Resolve explicit dates without silently guessing invalid dates."""

    base_date = today or datetime.now(
        INDIA_TIMEZONE
    ).date()

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    raw = " ".join(
        str(value or "").strip().lower().split()
    )

    relative_dates = {
        "today": 0,
        "tomorrow": 1,
        "day after tomorrow": 2,
        "the day after tomorrow": 2,
    }

    if raw in relative_dates:
        return base_date + timedelta(
            days=relative_dates[raw]
        )

    for fmt in (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
        "%d %B %Y",
        "%d %b %Y",
        "%B %d %Y",
        "%B %d, %Y",
    ):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass

    raise ValueError(
        "A valid and unambiguous appointment date is required."
    )
