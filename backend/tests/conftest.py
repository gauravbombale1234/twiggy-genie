"""Test setup: an isolated SQLite DB seeded from the real dataset; simulator off; no LLM calls."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="twiggy-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["SIMULATOR_ENABLED"] = "false"
os.environ["GEMINI_API_KEY"] = "test-key-not-used"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import session_scope  # noqa: E402
from app.services import auth as auth_svc  # noqa: E402
from app.services.seed import init_db  # noqa: E402

init_db()


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    with session_scope() as s:
        yield s


def make_user(db, **profile):
    user = auth_svc.create_eval_user(db, **profile)
    db.flush()
    return user


@pytest.fixture
def token_for(client):
    def _make(**profile) -> str:
        body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", **profile}
        r = client.post("/api/eval/token", json=body)
        assert r.status_code == 200, r.text
        return r.json()["token"]

    return _make


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
