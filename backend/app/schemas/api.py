"""Request bodies for the REST API."""
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field

from app.schemas.commerce import Diet


class ProfileFields(BaseModel):
    name: str | None = None
    city: str | None = None
    address_line: str | None = Field(None, max_length=300)
    diet: Diet | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(None, ge=0, le=100000)
    lat: float | None = None
    lng: float | None = None


class SignupIn(ProfileFields):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    token: str
    token_type: str = "bearer"


class EvalTokenIn(BaseModel):
    diet: Diet = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int | None = Field(None, ge=0, le=100000)
    address: str | None = None


class AddItemIn(BaseModel):
    dish_id: str
    quantity: int = Field(1, ge=1, le=20)
    replace_cart: bool = False


class UpdateItemIn(BaseModel):
    quantity: int = Field(ge=0, le=20)


class PlaceOrderIn(BaseModel):
    confirmation_id: str
    acknowledge_high_value: bool = False


class CancelIn(BaseModel):
    reason: str | None = None


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
