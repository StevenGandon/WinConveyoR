import datetime as _dt

from pydantic import BaseModel, EmailStr, Field, field_validator

from api.core.security import BCRYPT_MAX_BYTES


class UserBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, examples=["john"])
    full_name: str | None = Field(None, max_length=100, examples=["John Doe"])

class UserIn(UserBase):
    email: EmailStr = Field(..., max_length=255, examples=["john@example.com"])

class UserPublic(BaseModel):
    """what anyone can see of an account"""
    id: int
    username: str
    created_at: _dt.datetime

    model_config = {"from_attributes": True}

class UserOut(BaseModel):
    id: int
    username: str
    full_name: str | None
    email: EmailStr
    created_at: _dt.datetime

    model_config = {"from_attributes": True}

class UserRegister(UserIn):
    password: str = Field(..., min_length=8, examples=["securepass"])

    @field_validator("password")
    @classmethod
    def _fits_bcrypt(cls, value: str) -> str:
        if len(value.encode()) > BCRYPT_MAX_BYTES:
            raise ValueError(f"must be at most {BCRYPT_MAX_BYTES} bytes")
        return value

class UserLogin(BaseModel):
    email: EmailStr = Field(..., examples=["john@example.com"])
    password: str = Field(..., examples=["securepass"])

class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
