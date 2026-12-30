from datetime import date, time

from pydantic import BaseModel, EmailStr, Field


class BookingFields(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    interview_date: date | None = None
    interview_time: time | None = None
