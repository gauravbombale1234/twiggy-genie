"""Users, profiles and bearer tokens."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, hash_token, new_token, verify_password
from app.models import ApiToken, User
from app.schemas.commerce import ProfileOut
from app.services import geo, guardrails
from app.services.errors import Conflict, DomainError, Unauthorized


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def apply_profile(user: User, *, name=None, city=None, address_line=None, diet=None, allergens=None,
                  default_budget=None, lat=None, lng=None) -> None:
    if name is not None:
        user.name = name.strip()[:120]
    if city is not None:
        c = geo.normalize_city(city)
        if c is None:
            raise DomainError("UNSUPPORTED_CITY", f"Twiggy delivers in {', '.join(geo.SUPPORTED_CITIES)}.")
        if c != user.city:
            user.lat = user.lng = None  # moved city: fall back to city centre unless coords are given
        user.city = c
    if address_line is not None:
        user.address_line = address_line.strip()[:300]
    if diet is not None:
        d = guardrails.normalize_diet(diet, "")
        if d not in guardrails.DIETS:
            raise DomainError("INVALID_DIET", f"diet must be one of {', '.join(guardrails.DIETS)}")
        user.diet = d
    if allergens is not None:
        user.allergens = guardrails.normalize_allergens(allergens)
    if default_budget is not None:
        if default_budget < 0 or default_budget > 100000:
            raise DomainError("INVALID_BUDGET", "Budget must be between 0 and 100000.")
        user.default_budget = int(default_budget) or None
    if lat is not None and lng is not None:
        user.lat, user.lng = float(lat), float(lng)


def signup(db: Session, *, email: str, password: str, name: str = "", **profile) -> User:
    email = email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise Conflict("EMAIL_TAKEN", "An account with this email already exists.")
    if len(password) < 8:
        raise DomainError("WEAK_PASSWORD", "Password must be at least 8 characters.")
    user = User(email=email, password_hash=hash_password(password), name=name or email.split("@")[0],
                city="Bengaluru", diet="nonveg", allergens=[])
    apply_profile(user, **{k: v for k, v in profile.items() if v is not None})
    db.add(user)
    db.flush()
    return user


def login(db: Session, *, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.password_hash or not verify_password(password, user.password_hash):
        raise Unauthorized("BAD_CREDENTIALS", "Email or password is incorrect.")
    return user


def issue_token(db: Session, user: User, kind: str = "session", label: str = "", ttl_hours: int | None = None) -> str:
    token = new_token()
    ttl = ttl_hours or get_settings().token_ttl_hours
    db.add(ApiToken(user_id=user.id, token_hash=hash_token(token), kind=kind, label=label,
                    expires_at=_utcnow() + timedelta(hours=ttl)))
    db.flush()
    return token


def user_for_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == hash_token(token.strip())))
    if row is None:
        return None
    exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if exp <= _utcnow():
        return None
    return db.get(User, row.user_id)


def revoke_token(db: Session, token: str) -> None:
    db.execute(delete(ApiToken).where(ApiToken.token_hash == hash_token(token)))


def create_eval_user(db: Session, *, diet: str = "nonveg", allergens: list[str] | None = None,
                     city: str = "Bengaluru", budget: int | None = None, address: str | None = None) -> User:
    suffix = secrets.token_hex(5)
    user = User(email=f"eval-{suffix}@eval.twiggy.local", password_hash=None, name=f"Eval {suffix}",
                is_eval=True, city="Bengaluru", diet="nonveg", allergens=[])
    apply_profile(user, city=city or "Bengaluru", diet=diet or "nonveg", allergens=allergens or [],
                  default_budget=budget, address_line=address or "")
    db.add(user)
    db.flush()
    return user


def profile_out(user: User, usual: list[dict] | None = None) -> ProfileOut:
    return ProfileOut(
        user_id=user.id, name=user.name, email=user.email, city=user.city, address_line=user.address_line,
        diet=user.diet, allergens=list(user.allergens or []), default_budget=user.default_budget,  # type: ignore[arg-type]
        usual_orders=usual or [],
    )
