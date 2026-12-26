"""Genie's confirmation gate: the code that decides whether the HUMAN said yes."""
from __future__ import annotations

import pytest

from app.agent.gate import ConfirmationGate, is_affirmative


@pytest.mark.parametrize("text,ok", [
    ("yes", True), ("Yes!", True), ("yes please", True), ("haan", True), ("ok go ahead", True),
    ("Yes, I confirm ₹2,400", True), ("theek hai", True), ("confirm", True),
    ("yes but swap the paneer", False), ("no", False), ("wait", False), ("make it two", False),
    ("yes, change it to biryani", False), ("", False),
    ("yes, I confirm the ₹2280 amount", True), ("Yes, place the ₹2,280 order", True), ("yes go ahead and place it", True),
    ("haan ji, order kar do", True), ("ok but add a coke", False), ("yes, and a dessert", False),
    ("yes for 3 people", False), ("okay, make it 3", False),
])
def test_affirmative(text, ok):
    assert is_affirmative(text) is ok


def preview(gate, total=300, hv=False):
    gate.after_tool("preview_order", True, {"confirmation_id": "cnf_real", "total": total, "requires_high_value_ack": hv})


def test_blocks_place_in_same_turn_as_preview():
    g = ConfirmationGate({}, 2000)
    g.on_user_message("order a dosa")
    preview(g)
    _, blocked = g.before_tool("place_order", {"confirmation_id": "cnf_real"})
    assert blocked and "same turn" in blocked


def test_requires_clear_yes_and_uses_real_id():
    g = ConfirmationGate({}, 2000)
    g.on_user_message("order a dosa")
    preview(g)
    g.on_user_message("hmm, is it spicy?")
    _, blocked = g.before_tool("place_order", {"confirmation_id": "cnf_real"})
    assert blocked
    g.on_user_message("yes")
    args, blocked = g.before_tool("place_order", {"confirmation_id": "cnf_made_up"})
    assert blocked is None and args["confirmation_id"] == "cnf_real"


def test_cart_change_invalidates_pending_preview():
    g = ConfirmationGate({}, 2000)
    g.on_user_message("order a dosa")
    preview(g)
    g.on_user_message("yes")
    g.after_tool("add_to_cart", True, {})
    _, blocked = g.before_tool("place_order", {"confirmation_id": "cnf_real"})
    assert blocked and "no order preview" in blocked


def test_high_value_needs_two_yeses():
    g = ConfirmationGate({}, 2000)
    g.on_user_message("10 biryanis")
    preview(g, total=2500, hv=True)
    g.on_user_message("yes")
    _, blocked = g.before_tool("place_order", {})
    assert blocked and "above" in blocked
    g.on_user_message("yes, I confirm ₹2,500")
    args, blocked = g.before_tool("place_order", {})
    assert blocked is None and args["acknowledge_high_value"] is True


def test_spoken_restrictions_injected_into_tool_calls():
    g = ConfirmationGate({}, 2000)
    g.on_user_message("something spicy, no peanuts, I am vegetarian")
    args, _ = g.before_tool("add_to_cart", {"dish_id": "D0001"})
    assert args["avoid_allergens"] == ["peanut"] and args["diet"] == "veg"
    args, _ = g.before_tool("search_restaurants", {"diet": "nonveg"})
    assert args["diet"] == "veg"  # model can't relax it
