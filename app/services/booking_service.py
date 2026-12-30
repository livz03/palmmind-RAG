import re
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import InterviewBooking
from app.schemas.booking import BookingFields

BOOKING_FIELD_LABELS = {
    "name": "your full name",
    "email": "your email address",
    "interview_date": "your preferred interview date (YYYY-MM-DD)",
    "interview_time": "your preferred interview time (Nepal Time, HH:MM)",
}


def is_booking_request(message: str) -> bool:
    patterns = (
        r"\b(?:book|schedule|arrange|set up|reschedule|request)\b.{0,60}"
        r"\b(?:interview|appointment|meeting)\b",
        r"\b(?:interview|appointment|meeting)\b.{0,60}"
        r"\b(?:booking|book|schedule|slot|date|time|availability)\b",
        r"\b(?:i want|i need|i would like|i'd like)\b.{0,40}\binterview\b",
    )
    return any(re.search(pattern, message, flags=re.IGNORECASE) for pattern in patterns)


def is_booking_cancellation(message: str) -> bool:
    return bool(
        re.search(
            r"\b(cancel|stop booking|never mind|nevermind|don't book|do not book)\b",
            message,
            flags=re.IGNORECASE,
        )
    )


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _parse_time(value: Any) -> time | None:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip()
    try:
        return time.fromisoformat(normalized)
    except ValueError:
        for time_format in ("%I:%M %p", "%I %p"):
            try:
                return datetime.strptime(normalized, time_format).time()
            except ValueError:
                continue
    return None


def merge_and_validate_booking(
    existing: dict[str, str | None], extracted: dict[str, Any], settings: Settings
) -> tuple[dict[str, str | None], list[str], list[str]]:
    merged: dict[str, str | None] = dict(existing)
    for key in ("name", "email", "interview_date", "interview_time"):
        candidate = extracted.get(key)
        if candidate is not None and str(candidate).strip():
            merged[key] = str(candidate).strip()

    raw_date = merged.get("interview_date")
    raw_time = merged.get("interview_time")
    parsed_date = _parse_date(raw_date)
    parsed_time = _parse_time(raw_time)
    merged["interview_date"] = parsed_date.isoformat() if parsed_date else None
    merged["interview_time"] = parsed_time.strftime("%H:%M") if parsed_time else None

    invalid_fields: list[str] = []
    if raw_date and not parsed_date:
        invalid_fields.append("interview_date")
    if raw_time and not parsed_time:
        invalid_fields.append("interview_time")
    name = merged.get("name")
    if name is not None and not 2 <= len(name.strip()) <= 200:
        merged["name"] = None
        invalid_fields.append("name")

    email = merged.get("email")
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        merged["email"] = None
        invalid_fields.append("email")

    local_now = datetime.now(ZoneInfo(settings.timezone))
    local_today = local_now.date()
    if parsed_date and parsed_date < local_today:
        merged["interview_date"] = None
        if "interview_date" not in invalid_fields:
            invalid_fields.append("interview_date")
    elif parsed_date == local_today and parsed_time and parsed_time <= local_now.time():
        merged["interview_time"] = None
        if "interview_time" not in invalid_fields:
            invalid_fields.append("interview_time")

    try:
        BookingFields.model_validate(
            {
                "name": merged.get("name"),
                "email": merged.get("email"),
                "interview_date": merged.get("interview_date"),
                "interview_time": merged.get("interview_time"),
            }
        )
    except ValidationError as exc:
        for issue in exc.errors():
            field_name = str(issue["loc"][0])
            if field_name in BOOKING_FIELD_LABELS:
                merged[field_name] = None
                if field_name not in invalid_fields:
                    invalid_fields.append(field_name)

    missing = [key for key in BOOKING_FIELD_LABELS if not merged.get(key)]
    return merged, missing, invalid_fields


def create_booking(
    db: Session, session_id: str, fields: dict[str, str | None], settings: Settings
) -> InterviewBooking:
    booking = InterviewBooking(
        session_id=session_id,
        name=fields["name"] or "",
        email=fields["email"] or "",
        interview_date=date.fromisoformat(fields["interview_date"] or ""),
        interview_time=time.fromisoformat(fields["interview_time"] or ""),
        timezone_name=settings.timezone,
        status="requested",
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking


def build_missing_fields_prompt(missing: list[str], invalid: list[str]) -> str:
    if invalid:
        labels = ", ".join(BOOKING_FIELD_LABELS[field] for field in invalid)
        return f"I couldn't validate {labels}. Please send the corrected detail(s)."
    labels = [BOOKING_FIELD_LABELS[field] for field in missing]
    if len(labels) == 1:
        required = labels[0]
    elif len(labels) == 2:
        required = f"{labels[0]} and {labels[1]}"
    else:
        required = ", ".join(labels[:-1]) + f", and {labels[-1]}"
    return f"I can save your interview request. Please provide {required}."
