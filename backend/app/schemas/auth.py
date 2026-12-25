import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class Credentials(BaseModel):
    email: EmailStr
    # 8+ characters (NIST guidance); 128 max stops attackers sending huge strings to hash.
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, value: str) -> str:
        return value.strip().lower()


class RegisterRequest(Credentials):
    pass


class LoginRequest(Credentials):
    # Login accepts any length >= 1 so we never reveal the password policy to attackers,
    # but keeps the 128 max to prevent hashing abuse.
    password: str = Field(min_length=1, max_length=128)


class UserPublic(BaseModel):
    """The ONLY user fields ever returned by the API. No password_hash, no session_version."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    created_at: datetime


class GuestPublic(BaseModel):
    expires_in_seconds: int
    allowed: str = "Predefined demo scenarios only"


class MeResponse(BaseModel):
    kind: Literal["user", "guest"]
    user: UserPublic | None = None
    guest: GuestPublic | None = None


class CsrfResponse(BaseModel):
    csrf_token: str
