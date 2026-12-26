"""The confirmation gate: Genie's code-level control over ordering.

The MCP server already refuses place_order without a valid confirmation id. Genie adds the
other half, which only Genie can know: whether the HUMAN said yes. place_order is let
through only if:
  1. a preview was shown in an EARLIER turn (never preview + place in one turn),
  2. the user's latest message is a clear affirmative (not "yes but swap the paneer"),
  3. the confirmation id is the one from that preview (the model can't make one up),
  4. above the high-value threshold, the user confirmed twice (Genie asks again after the first yes).
It also adds the user's spoken restrictions ("no peanuts", "I'm vegetarian") to every
search/menu/cart call, so the model can't forget them.
"""
from __future__ import annotations

import re
from typing import Any

from app.services import guardrails

_AFFIRM_START = re.compile(
    r"^\s*(yes+|yeah|yep|yup|ya|yas|sure|ok(ay)?|k|confirm(ed)?|i confirm|go ahead|go for it|place (it|the order|order)|"
    r"order it|do it|done|proceed|absolutely|definitely|correct|haan?|haanji|ha|han|ji|theek hai|thik hai|thik h|"
    r"chalega|bilkul|kar do|order kar do|confirm karo)\b",
    re.I,
)
# Everything after the opening "yes" must be filler, an amount, or part of a confirmation phrase.
_FILLER = set("""
please pls plz ji bro thanks thank you go ahead place it the order confirm confirmed i amount that thats fine its is and
ok okay yes yeah sure for of rs inr rupees total haan han karo kar do de dijiye this my a an absolutely proceed with
correct sounds good great perfect looks lgtm right yep yup sir maam ma'am now final finalize go-ahead i'm im happy
""".split())
_NEGATE = re.compile(r"\b(no|nope|nah|not|don'?t|do not|cancel|wait|stop|change|swap|instead|but|remove|add|without|"
                     r"less|more|make|replace|nahi|mat|ruko|hold)\b", re.I)


def is_affirmative(text: str) -> bool:
    t = text.strip()
    if not t or len(t) > 100:
        return False
    if _NEGATE.search(t):
        return False
    m = _AFFIRM_START.match(t)
    if not m:
        return False
    rest = t[m.end():].lower()
    for tok in re.findall(r"[a-z'\-]+|\d[\d,]*(?:\.\d+)?", rest):
        if tok[0].isdigit() or tok in _FILLER:
            continue
        return False
    return True


CART_MUTATING = {"add_to_cart", "update_cart_item", "clear_cart"}
CONSTRAINED = {"search_restaurants", "get_menu", "add_to_cart"}


def is_negative(text: str) -> bool:
    return bool(re.match(r"^\s*(no|nope|nah|cancel|don'?t|do not|stop|nahi|mat)\b", text, re.I))


class ConfirmationGate:
    def __init__(self, state: dict | None, high_value_threshold: int):
        self.s: dict[str, Any] = dict(state or {})
        self.s.setdefault("turn", 0)
        self.s.setdefault("session_allergens", [])
        self.s.setdefault("session_diet", None)
        self.s.setdefault("pending", None)
        self.threshold = high_value_threshold

    @property
    def state(self) -> dict:
        return self.s

    # ---- per user message ----
    def on_user_message(self, text: str) -> None:
        self.s["turn"] += 1
        new_allergens = guardrails.extract_allergens_from_text(text)
        if new_allergens:
            self.s["session_allergens"] = sorted(set(self.s["session_allergens"]) | set(new_allergens))
        diet = guardrails.extract_diet_from_text(text)
        if diet:
            current = self.s["session_diet"] or "nonveg"
            self.s["session_diet"] = guardrails.stricter_diet(current, diet)
        p = self.s["pending"]
        if p:
            if is_affirmative(text) and p["preview_turn"] < self.s["turn"]:
                p["yes_turns"] = sorted(set(p.get("yes_turns", [])) | {self.s["turn"]})
            elif is_negative(text):
                self.s["pending"] = None

    # ---- before a tool call: may rewrite args or block ----
    def before_tool(self, name: str, args: dict) -> tuple[dict, str | None]:
        args = dict(args)
        if name in CONSTRAINED:
            if self.s["session_allergens"]:
                args["avoid_allergens"] = sorted(set(args.get("avoid_allergens") or []) | set(self.s["session_allergens"]))
            if self.s["session_diet"]:
                args["diet"] = guardrails.stricter_diet(
                    guardrails.normalize_diet(args.get("diet") or "nonveg"), self.s["session_diet"])
        if name != "place_order":
            return args, None

        p = self.s["pending"]
        turn = self.s["turn"]
        if not p:
            return args, ("BLOCKED_BY_GENIE: no order preview is pending. Call preview_order, show the preview, "
                          "and wait for the user's explicit yes in their next message.")
        if p["preview_turn"] >= turn:
            return args, ("BLOCKED_BY_GENIE: the preview was created in this same turn. Show it to the user and "
                          "wait for their explicit yes before calling place_order.")
        if turn not in p.get("yes_turns", []):
            return args, ("BLOCKED_BY_GENIE: the user's latest message is not a clear yes. Ask them to confirm "
                          "the previewed order (reply 'yes') or tell you what to change.")
        if p["high_value"] and len(p.get("yes_turns", [])) < 2:
            return args, (f"BLOCKED_BY_GENIE: the total ₹{p['total']} is above ₹{self.threshold}. Ask the user once "
                          f"more, as a question, to confirm this amount explicitly (e.g. 'The total is ₹{p['total']}, "
                          f"above ₹{self.threshold}. Shall I go ahead and place it?').")
        args["confirmation_id"] = p["confirmation_id"]  # never trust a model-typed id
        args["acknowledge_high_value"] = bool(p["high_value"])
        return args, None

    # ---- after a tool result ----
    def after_tool(self, name: str, ok: bool, result: dict) -> None:
        if name in CART_MUTATING and ok:
            self.s["pending"] = None  # any cart change invalidates the preview
        elif name == "preview_order" and ok:
            self.s["pending"] = {
                "confirmation_id": result.get("confirmation_id"),
                "total": result.get("total"),
                "high_value": bool(result.get("requires_high_value_ack")),
                "preview_turn": self.s["turn"],
                "yes_turns": [],
            }
        elif name == "place_order" and ok:
            self.s["pending"] = None
