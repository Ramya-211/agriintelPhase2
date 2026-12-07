import re
from pydantic import BaseModel, EmailStr, Field, field_validator


def _strong(p: str) -> str:
    if len(p) < 10:
        raise ValueError("Use at least 10 characters.")
    if not re.search(r"[A-Za-z]", p) or not re.search(r"\d", p):
        raise ValueError("Include at least one letter and one number.")
    return p


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(max_length=128)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Enter your name.")
        return v

    @field_validator("password")
    @classmethod
    def _pw(cls, v):
        return _strong(v)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(max_length=128)

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v):
        return _strong(v)


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    is_demo: bool
    has_farm_profile: bool
