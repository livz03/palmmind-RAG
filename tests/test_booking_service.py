from datetime import date, timedelta

from app.core.config import Settings
from app.services.booking_service import merge_and_validate_booking


def test_booking_fields_are_merged_and_validated() -> None:
    settings = Settings(_env_file=None, timezone="Asia/Kathmandu")
    tomorrow = (date.today() + timedelta(days=3)).isoformat()
    existing = {"name": "Asha Rai", "email": None, "interview_date": None, "interview_time": None}
    extracted = {
        "name": None,
        "email": "asha@example.com",
        "interview_date": tomorrow,
        "interview_time": "14:30",
    }

    merged, missing, invalid = merge_and_validate_booking(existing, extracted, settings)

    assert merged["name"] == "Asha Rai"
    assert merged["email"] == "asha@example.com"
    assert merged["interview_time"] == "14:30"
    assert missing == []
    assert invalid == []


def test_invalid_email_is_requested_again() -> None:
    settings = Settings(_env_file=None)
    fields = {
        "name": "Asha Rai",
        "email": "not-an-email",
        "interview_date": (date.today() + timedelta(days=3)).isoformat(),
        "interview_time": "14:30",
    }

    merged, missing, invalid = merge_and_validate_booking({}, fields, settings)

    assert merged["email"] is None
    assert "email" in missing
    assert "email" in invalid


def test_booking_intent_detection_is_not_triggered_by_general_interview_questions() -> None:
    from app.services.booking_service import is_booking_request

    assert is_booking_request("Can you schedule an interview for me?")
    assert is_booking_request("I want to book an interview next week")
    assert not is_booking_request("What should I prepare for the interview?")


def test_booking_cancellation_detection() -> None:
    from app.services.booking_service import is_booking_cancellation

    assert is_booking_cancellation("Please cancel it")
    assert not is_booking_cancellation("What are the interview timings?")


def test_short_name_and_unparseable_time_are_rejected() -> None:
    settings = Settings(_env_file=None)
    fields = {
        "name": "A",
        "email": "asha@example.com",
        "interview_date": (date.today() + timedelta(days=3)).isoformat(),
        "interview_time": "tomorrow afternoon",
    }

    merged, missing, invalid = merge_and_validate_booking({}, fields, settings)

    assert merged["name"] is None
    assert merged["interview_time"] is None
    assert "name" in missing
    assert "interview_time" in missing
    assert "name" in invalid
    assert "interview_time" in invalid


def test_twelve_hour_time_is_normalized() -> None:
    settings = Settings(_env_file=None)
    fields = {
        "name": "Asha Rai",
        "email": "asha@example.com",
        "interview_date": (date.today() + timedelta(days=3)).isoformat(),
        "interview_time": "2:30 PM",
    }

    merged, missing, invalid = merge_and_validate_booking({}, fields, settings)

    assert merged["interview_time"] == "14:30"
    assert missing == []
    assert invalid == []
