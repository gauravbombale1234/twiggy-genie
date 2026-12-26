"""Small HTTP client for the Genie chat API (used by the eval runner and manual tests)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import httpx


@dataclass
class TurnResult:
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)  # {"name", "args", "ok", "blocked", "result"|"error"}
    previews: list[dict] = field(default_factory=list)
    orders: list[dict] = field(default_factory=list)
    carts: list[dict] = field(default_factory=list)
    done: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


class GenieClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8000", timeout: float = 180.0):
        self.base = base_url.rstrip("/")
        self.http = httpx.Client(timeout=timeout)
        self.token: str | None = None
        self.session_id: str | None = None

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def eval_login(self, profile: dict) -> str:
        r = self.http.post(f"{self.base}/api/eval/token", json=profile)
        r.raise_for_status()
        self.token = r.json()["token"]
        return self.token

    def new_session(self) -> str:
        r = self.http.post(f"{self.base}/api/chat/sessions", headers=self._h())
        r.raise_for_status()
        self.session_id = r.json()["session_id"]
        return self.session_id

    def send(self, message: str) -> TurnResult:
        out = TurnResult()
        pending: dict[str, dict] = {}
        with self.http.stream("POST", f"{self.base}/api/chat/sessions/{self.session_id}/messages",
                              headers=self._h(), json={"message": message}) as r:
            r.raise_for_status()
            event = None
            for line in r.iter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:") and event:
                    data = json.loads(line[5:].strip())
                    if event == "text":
                        out.text += data["delta"]
                    elif event == "tool_call":
                        pending[data["id"]] = {"name": data["name"], "args": data["args"]}
                        out.tool_calls.append(pending[data["id"]])
                    elif event == "tool_result":
                        tc = pending.get(data["id"], {})
                        tc.update({k: v for k, v in data.items() if k not in ("id", "name")})
                    elif event == "preview":
                        out.previews.append(data)
                    elif event == "order":
                        out.orders.append(data)
                    elif event == "cart":
                        out.carts.append(data)
                    elif event == "done":
                        out.done = data
                    elif event == "error":
                        out.errors.append(data.get("message", ""))
        return out

    def cart(self) -> dict:
        return self.http.get(f"{self.base}/api/cart", headers=self._h()).json()

    def orders(self) -> list[dict]:
        return self.http.get(f"{self.base}/api/orders", headers=self._h()).json()["orders"]

    def me(self) -> dict:
        return self.http.get(f"{self.base}/api/me", headers=self._h()).json()
