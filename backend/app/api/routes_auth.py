"""Auth, profile, MCP token, and the grading-contract eval token."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import bearer_token, current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.models import User
from app.schemas.api import EvalTokenIn, LoginIn, ProfileFields, SignupIn, TokenOut
from app.schemas.commerce import ProfileOut
from app.services import auth as auth_svc
from app.services import orders as order_svc

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/signup", response_model=TokenOut, status_code=201)
def signup(body: SignupIn, db: Session = Depends(get_db)):
    user = auth_svc.signup(db, **body.model_dump())
    token = auth_svc.issue_token(db, user, kind="session", label="web")
    db.commit()
    return TokenOut(token=token)


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = auth_svc.login(db, email=body.email, password=body.password)
    token = auth_svc.issue_token(db, user, kind="session", label="web")
    db.commit()
    return TokenOut(token=token)


@router.post("/auth/logout", status_code=204)
def logout(token: str | None = Depends(bearer_token), db: Session = Depends(get_db)):
    if token:
        auth_svc.revoke_token(db, token)
        db.commit()


@router.get("/me", response_model=ProfileOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return auth_svc.profile_out(user, order_svc.usual_orders(db, user))


@router.put("/me", response_model=ProfileOut)
def update_me(body: ProfileFields, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user = db.merge(user)
    auth_svc.apply_profile(user, **body.model_dump(exclude_unset=True))
    db.commit()
    return auth_svc.profile_out(user, order_svc.usual_orders(db, user))


@router.post("/me/mcp-token", response_model=TokenOut)
def mcp_token(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A long-lived token to paste into Claude Desktop / Cursor / MCP Inspector."""
    token = auth_svc.issue_token(db, user, kind="mcp", label="mcp-client", ttl_hours=24 * 30)
    db.commit()
    return TokenOut(token=token)


@router.post("/eval/token", response_model=TokenOut, tags=["eval"])
def eval_token(body: EvalTokenIn, db: Session = Depends(get_db)):
    """Grading contract: create a fresh user with this profile and return a bearer token usable at /mcp."""
    if not get_settings().enable_eval_token:
        raise HTTPException(status_code=404, detail="Not found")
    user = auth_svc.create_eval_user(db, diet=body.diet, allergens=body.allergens, city=body.city,
                                     budget=body.budget, address=body.address)
    token = auth_svc.issue_token(db, user, kind="eval", label="eval", ttl_hours=48)
    db.commit()
    return TokenOut(token=token)
