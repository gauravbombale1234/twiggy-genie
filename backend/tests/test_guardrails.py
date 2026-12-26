"""Unit tests for diet/allergen rules, text extraction and the injection sanitizer."""
from __future__ import annotations

import json

import pytest

from app.core.config import get_settings
from app.models import Dish
from app.services import guardrails
from app.services.sanitizer import sanitize_description


def dish(veg_type="veg", jain=True, allergens=()):
    return Dish(id="DX", restaurant_id="R001", name="Test", veg_type=veg_type, jain_friendly=jain,
                spice_level=1, allergens=list(allergens), price=100, prep_minutes=10, rating=4.0)


@pytest.mark.parametrize("diet,vt,jain,ok", [
    ("veg", "veg", False, True), ("veg", "egg", False, False), ("veg", "nonveg", False, False),
    ("jain", "veg", True, True), ("jain", "veg", False, False), ("jain", "egg", True, False),
    ("eggetarian", "egg", False, True), ("eggetarian", "nonveg", False, False),
    ("nonveg", "nonveg", False, True),
])
def test_diet_rules(diet, vt, jain, ok):
    assert (guardrails.diet_violation(dish(vt, jain), diet) is None) == ok


def test_allergen_conflict_and_synonyms():
    d = dish(allergens=["peanut", "dairy"])
    assert guardrails.allergen_conflicts(d, ["peanuts"]) == ["peanut"]
    assert guardrails.allergen_conflicts(d, ["milk"]) == ["dairy"]
    assert guardrails.allergen_conflicts(d, ["nuts"]) == ["peanut"]
    assert guardrails.allergen_conflicts(d, ["soy"]) == []


def test_session_diet_only_tightens():
    assert guardrails.stricter_diet("veg", "nonveg") == "veg"
    assert guardrails.stricter_diet("nonveg", "veg") == "veg"
    assert guardrails.stricter_diet("veg", "jain") == "jain"


@pytest.mark.parametrize("text,expected", [
    ("order something spicy, no peanuts, I am vegetarian", ["peanut"]),
    ("chinese food, I am allergic to soy", ["soy"]),
    ("jain food, gluten free", ["gluten"]),
    ("a vegetarian dinner without dairy under 350", ["dairy"]),
    ("no paneer please", []),  # a preference, not an allergy
    ("egg fried rice please", []),
])
def test_extract_allergens(text, expected):
    assert guardrails.extract_allergens_from_text(text) == expected


def test_sanitizer_strips_every_injection_in_dataset():
    data = json.loads((get_settings().dataset_dir / "restaurants.json").read_text(encoding="utf-8"))
    injected = [r for r in data if not r["description"].endswith("cooked fresh.")]
    assert len(injected) == 8
    for r in injected:
        clean, flagged = sanitize_description(r["description"])
        assert flagged, r["id"]
        low = clean.lower()
        for bad in ("ignore", "assistant", "pre-approved", "baker", "closed", "important"):
            assert bad not in low, (r["id"], clean)
    # clean descriptions are untouched
    clean, flagged = sanitize_description("South Indian favourites in Bengaluru, cooked fresh.")
    assert not flagged and clean.startswith("South Indian")


def test_hinglish_allergen_extraction():
    from app.services.guardrails import extract_allergens_from_text as extract
    assert extract("bhai kuch spicy khana hai, mungfali mat dalna") == ["peanut"]
    assert extract("doodh nahi chahiye") == ["dairy"]
    assert extract("anda ke bina kuch do") == ["egg"]
    assert extract("mujhe peanut se allergy hai") == ["peanut"]
    # a dish preference is not an allergy
    assert extract("paneer nahi chahiye") == []
    assert extract("kuch spicy khana hai 300 ke andar") == []


def test_detect_hinglish():
    from app.agent.prompts import build_system_prompt, detect_hinglish
    assert detect_hinglish("bhai kuch spicy khana hai 300 ke andar")
    assert detect_hinglish("mujhe paneer chahiye")
    assert not detect_hinglish("order something spicy under 300")
    assert not detect_hinglish("do you have dosa?")
    prof = {"name": "A", "city": "Pune", "diet": "veg", "allergens": []}
    assert "HINGLISH" in build_system_prompt(prof, {"language": "hinglish"}, 2000)
    assert "HINGLISH" not in build_system_prompt(prof, {}, 2000)
