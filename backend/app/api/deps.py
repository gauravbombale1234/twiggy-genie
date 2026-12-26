"""Shared FastAPI dependencies."""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import User
from app.services import auth as auth_svc


def bearer_token(authorization: str | None = Header(default=None)) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def current_user(token: str | None = Depends(bearer_token), db: Session = Depends(get_db)) -> User:
    user = auth_svc.user_for_token(db, token)
    if user is None:
        raise HTTPException(status_code=401, detail={"code": "UNAUTHORIZED", "message": "Missing or invalid bearer token."},
                            headers={"WWW-Authenticate": "Bearer"})
    return user
