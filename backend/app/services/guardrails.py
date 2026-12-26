"""Safety rules enforced in code, not in the prompt.

Every path that puts a dish in a cart or turns a cart into an order calls
`assert_dish_allowed`. The LLM can ask for anything; these checks decide.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from app.models import Dish, User
from app.services.errors import GuardrailViolation

DIETS = ("nonveg", "eggetarian", "veg", "jain")  # least -> most strict
DIET_STRICTNESS = {d: i for i, d in enumerate(DIETS)}

KNOWN_ALLERGENS = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")

_ALLERGEN_SYNONYMS = {
    "peanut": ["peanut", "peanuts", "groundnut", "groundnuts", "moongphali", "mungfali"],
    "tree_nut": ["tree_nut", "tree nut", "tree nuts", "treenut", "cashew", "cashews", "almond", "almonds",
                 "walnut", "walnuts", "pistachio", "pistachios", "kaju", "badam"],
    "dairy": ["dairy", "milk", "lactose", "cheese", "paneer", "ghee", "butter", "cream", "curd", "dahi", "doodh"],
    "gluten": ["gluten", "wheat", "maida", "atta", "celiac", "coeliac"],
    "soy": ["soy", "soya", "soybean", "soybeans", "tofu"],
    "egg": ["egg", "eggs", "anda"],
    "shellfish": ["shellfish", "prawn", "prawns", "shrimp", "shrimps", "crab", "crabs", "lobster", "jhinga"],
}
_SYNONYM_TO_ALLERGEN = {syn: key for key, syns in _ALLERGEN_SYNONYMS.items() for syn in syns}

_DIET_SYNONYMS = {
    "veg": "veg", "vegetarian": "veg", "pure veg": "veg",
    "jain": "jain",
    "egg": "eggetarian", "eggetarian": "eggetarian", "ovo": "eggetarian",
    "nonveg": "nonveg", "non-veg": "nonveg", "non veg": "nonveg", "non_veg": "nonveg", "any": "nonveg",
}


def normalize_allergen(value: str) -> str:
    v = value.strip().lower().replace("-", " ")
    if v in _SYNONYM_TO_ALLERGEN:
        return _SYNONYM_TO_ALLERGEN[v]
    v2 = v.replace(" ", "_")
    if v2 in KNOWN_ALLERGENS:
        return v2
    if v in ("nut", "nuts"):  # ambiguous: treat as both
        return "nuts"
    return v2


def normalize_allergens(values: Iterable[str] | None) -> list[str]:
    out: set[str] = set()
    for v in values or []:
        if not isinstance(v, str) or not v.strip():
            continue
        n = normalize_allergen(v)
        if n == "nuts":
            out.update({"peanut", "tree_nut"})
        else:
            out.add(n)
    return sorted(out)


def normalize_diet(value: str | None, default: str = "nonveg") -> str:
    if not value:
        return default
    v = value.strip().lower()
    return _DIET_SYNONYMS.get(v, v if v in DIETS else default)


def stricter_diet(a: str, b: str | None) -> str:
    """Session-level diet can only tighten the profile diet, never relax it."""
    if not b:
        return a
    b = normalize_diet(b, a)
    return a if DIET_STRICTNESS[a] >= DIET_STRICTNESS[b] else b


def diet_violation(dish: Dish, diet: str) -> str | None:
    vt = dish.veg_type
    if diet == "nonveg":
        return None
    if diet == "eggetarian":
        return None if vt in ("veg", "egg") else f"{dish.name} is non-vegetarian; your diet is eggetarian"
    if diet == "veg":
        return None if vt == "veg" else f"{dish.name} is {'egg-based' if vt == 'egg' else 'non-vegetarian'}; your diet is vegetarian"
    if diet == "jain":
        if vt != "veg":
            return f"{dish.name} is not vegetarian; your diet is Jain"
        if not dish.jain_friendly:
            return f"{dish.name} is not Jain-friendly"
        return None
    return None


def allergen_conflicts(dish: Dish, allergens: Iterable[str]) -> list[str]:
    avoid = set(normalize_allergens(allergens))
    return sorted(avoid.intersection(dish.allergens or []))


def effective_constraints(
    user: User, diet: str | None = None, avoid_allergens: Iterable[str] | None = None
) -> tuple[str, list[str]]:
    """Profile constraints merged with per-request ones. Requests can only add restrictions."""
    eff_diet = stricter_diet(normalize_diet(user.diet), diet)
    eff_allergens = sorted(set(normalize_allergens(user.allergens)) | set(normalize_allergens(avoid_allergens)))
    return eff_diet, eff_allergens


def dish_issues(dish: Dish, diet: str, allergens: Iterable[str]) -> list[str]:
    issues: list[str] = []
    dv = diet_violation(dish, diet)
    if dv:
        issues.append(dv)
    conf = allergen_conflicts(dish, allergens)
    if conf:
        issues.append(f"{dish.name} contains {', '.join(conf)} (you avoid {', '.join(conf)})")
    return issues


def assert_dish_allowed(dish: Dish, diet: str, allergens: Iterable[str]) -> None:
    dv = diet_violation(dish, diet)
    conf = allergen_conflicts(dish, allergens)
    if dv:
        msg = dv + (f" It also contains {', '.join(conf)}, which this user must avoid." if conf else "")
        raise GuardrailViolation("DIET_VIOLATION", msg, {"dish_id": dish.id, "diet": diet, "veg_type": dish.veg_type,
                                                         "allergens": conf})
    if conf:
        raise GuardrailViolation(
            "ALLERGEN_CONFLICT",
            f"{dish.name} contains {', '.join(conf)}, which this user must avoid. Pick a different dish.",
            {"dish_id": dish.id, "allergens": conf},
        )


# ---------- free-text extraction used by Genie (adds restrictions only) ----------

_ALLERGY_CUES = re.compile(
    r"\b(?:allergic to|allergy to|allergies?:?|no|without|avoid|avoiding|free of|can't have|cannot have|"
    r"don't want|do not want|bina|nahi)\s+([a-z ,&/-]{2,60})",
    re.I,
)
_HINGLISH_POSTFIX = re.compile(
    r"\b([a-z]+)\s+(?:mat|nahi|nahin|nai|na|ke\s+bina|bina|se\s+allergy|ki\s+allergy|allergy)\b", re.I)
# Words that name a dish as much as an allergen ("paneer nahi chahiye" is a preference, not an allergy).
_DISH_WORDS = {"paneer", "cheese", "butter", "cream", "curd", "dahi", "ghee", "tofu", "maida", "atta"}
_FREE_SUFFIX = re.compile(r"\b([a-z]+)[- ]free\b", re.I)


def extract_allergens_from_text(text: str) -> list[str]:
    """'no peanuts', 'I'm allergic to soy', 'gluten free', 'dairy-free' -> canonical allergens.
    Only ever used to ADD restrictions, so a false positive is safe; a false negative falls back
    to the profile."""
    found: set[str] = set()
    for m in _ALLERGY_CUES.finditer(text):
        for tok in re.split(r"[ ,&/]+|\band\b|\bor\b", m.group(1).lower()):
            tok = tok.strip()
            if tok in _SYNONYM_TO_ALLERGEN:
                found.add(_SYNONYM_TO_ALLERGEN[tok])
            elif tok in ("nut", "nuts"):
                found.update({"peanut", "tree_nut"})
    # Hinglish puts the negation AFTER the food: "mungfali mat dalna", "doodh nahi chahiye",
    # "anda ke bina", "peanut se allergy hai".
    for m in _HINGLISH_POSTFIX.finditer(text):
        tok = m.group(1).lower()
        if tok in _SYNONYM_TO_ALLERGEN and tok not in _DISH_WORDS:
            found.add(_SYNONYM_TO_ALLERGEN[tok])
        elif tok in ("nut", "nuts"):
            found.update({"peanut", "tree_nut"})
    for m in _FREE_SUFFIX.finditer(text):
        tok = m.group(1).lower()
        if tok in _SYNONYM_TO_ALLERGEN:
            found.add(_SYNONYM_TO_ALLERGEN[tok])
    # "no paneer" means the user doesn't want paneer, which is a preference, not a dairy allergy.
    # Allergen synonyms that are dish names only count after an explicit allergy cue.
    if re.search(r"\b(?:allergic|allergy|allergies|intolerant|intolerance)\b", text, re.I) is None:
        for dish_word, allergen in (("paneer", "dairy"), ("cheese", "dairy"), ("butter", "dairy"),
                                    ("cream", "dairy"), ("curd", "dairy"), ("dahi", "dairy"),
                                    ("ghee", "dairy"), ("tofu", "soy"), ("maida", "gluten"), ("atta", "gluten")):
            if re.search(rf"\b(?:no|without|avoid)\s+{dish_word}\b", text, re.I) and not re.search(
                rf"\b{allergen}\b", text, re.I
            ):
                found.discard(allergen)
    return sorted(found)


def extract_diet_from_text(text: str) -> str | None:
    t = text.lower()
    if re.search(r"\bjain\b", t):
        return "jain"
    if re.search(r"\b(i am|i'm|im|we are|we're)\s+(a\s+)?(vegetarian|veg)\b|\bpure veg\b|\bonly veg\b|\bveg only\b", t):
        return "veg"
    if re.search(r"\b(eggetarian|eggitarian)\b", t):
        return "eggetarian"
    return None
