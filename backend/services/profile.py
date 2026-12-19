"""The traveller profile used to fill provider booking forms.

Stored with the same per-user Windows encryption as the Olostep key. It has no field
for card, UPI, bank or wallet details, and never will: Taskey stops on the provider's
payment page and the traveller pays there.
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from services import credentials

router = APIRouter(prefix="/api/profile")
KEY = "TASKEY_TRAVELLER_PROFILE"


class Profile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)
    email: str = Field(max_length=120)
    phone_country_code: str = Field(default="+91", max_length=5)
    phone: str = Field(max_length=15)
    gender: Literal["female", "male", "other", ""] = ""
    date_of_birth: str = ""
    nationality: str = Field(default="IN", max_length=2)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", v, re.I):
            raise ValueError("Enter a valid email address.")
        return v

    @field_validator("phone_country_code")
    @classmethod
    def _code(cls, v: str) -> str:
        if not re.fullmatch(r"\+\d{1,4}", v):
            raise ValueError("Use a country code like +91.")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        digits = re.sub(r"[\s-]", "", v)
        if not re.fullmatch(r"\d{6,14}", digits):
            raise ValueError("Enter the phone number without the country code.")
        return digits

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: str) -> str:
        if not v:
            return v
        try:
            born = date.fromisoformat(v)
        except ValueError:
            raise ValueError("Use YYYY-MM-DD.") from None
        if not date(1900, 1, 1) <= born < date.today():
            raise ValueError("Enter a real date of birth.")
        return v

    @field_validator("nationality")
    @classmethod
    def _nat(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Za-z]{2}", v):
            raise ValueError("Use a two-letter country code like IN.")
        return v.upper()


def load() -> Profile | None:
    raw = credentials.get(KEY)
    if not raw:
        return None
    try:
        return Profile(**json.loads(raw))
    except (ValueError, TypeError):
        return None


@router.get("")
def read():
    profile = load()
    return {"configured": profile is not None,
            "profile": profile.model_dump() if profile else None}


@router.put("")
def write(profile: Profile):
    credentials.save(KEY, profile.model_dump_json())
    return {"configured": True, "profile": profile.model_dump()}


@router.delete("")
def forget():
    credentials.save(KEY, "")
    return {"configured": False, "profile": None}


def require() -> Profile:
    profile = load()
    if profile is None:
        raise HTTPException(409, "profile_required")
    return profile
