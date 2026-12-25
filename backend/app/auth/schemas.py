"""Pydantic request and response schemas for authentication endpoints."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def normalize_email(raw: str) -> str:
    """Trim, validate syntax, and lowercase an email address consistently."""
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Email address is required")
    try:
        # Disable DNS deliverability lookup so signup/login stay fast and deterministic offline.
        result = validate_email(cleaned, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ValueError("Please provide a valid email address") from exc
    return result.normalized.lower()


def validate_display_name(raw: str) -> str:
    """Trim display name and reject empty values or ASCII control characters."""
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Display name must not be empty")
    if len(cleaned) > 100:
        raise ValueError("Display name must be at most 100 characters")
    if _CONTROL_CHARS_RE.search(cleaned):
        raise ValueError("Display name contains invalid control characters")
    return cleaned


class SignupRequest(BaseModel):
    """Public registration payload matching the official API contract.

    Extra fields (such as a client-supplied `role`) are ignored so public
    registration can never escalate privileges.
    """

    model_config = ConfigDict(extra="ignore")

    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    name: str = Field(..., min_length=1, max_length=100)

    @field_validator("email", mode="before")
    @classmethod
    def check_email(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Email address must be a string")
        return normalize_email(value)

    @field_validator("name", mode="before")
    @classmethod
    def check_name(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Display name must be a string")
        return validate_display_name(value)

    @field_validator("password")
    @classmethod
    def check_password_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password must not be blank or whitespace only")
        return value

    @model_validator(mode="after")
    def check_password_not_email(self) -> SignupRequest:
        # Follows NIST SP 800-63B guidance: favor length & non-triviality over symbol rules.
        if self.password.strip().lower() == self.email:
            raise ValueError("Password must not match your email address")
        return self


class LoginRequest(BaseModel):
    """Credentials payload matching the official API contract."""

    model_config = ConfigDict(extra="ignore")

    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def check_email(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Email address must be a string")
        return normalize_email(value)


class UserPublic(BaseModel):
    """Serialized public user representation — intentionally excludes `password_hash`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    role: Literal["fan", "admin"]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AuthResponse(BaseModel):
    """Official `{ token, user }` response returned by signup and login."""

    token: str
    user: UserPublic
