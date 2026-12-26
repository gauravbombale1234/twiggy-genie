"""Password hashing and opaque bearer tokens.

Tokens are random 256-bit strings. Only their SHA-256 hash is stored, so a DB leak
does not leak usable tokens, and any token can be revoked by deleting its row.
The same token works for the REST API and as the MCP bearer token.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

import bcrypt


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], hashed.encode())
    except ValueError:
        return False


def new_token() -> str:
    return "tg_" + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_confirmation_id() -> str:
    return "cnf_" + secrets.token_urlsafe(16)


def constant_time_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
