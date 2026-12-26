"""Restaurant search and menus.

Every listing is computed for a specific user: dishes that would break the user's
diet or allergens never count as matches, and ETA is measured to the user's address.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import Dish, Restaurant, User
from app.schemas.commerce import DishOut, MenuResult, RestaurantOut, SearchResult
from app.services import geo, guardrails
from app.services.errors import DomainError, NotFound
from app.services.sanitizer import sanitize_description

IST = timezone(timedelta(hours=5, minutes=30))

_STOPWORDS = {
    "a", "an", "the", "some", "something", "food", "order", "me", "get", "i", "want", "for", "please",
    "with", "and", "of", "to", "from", "dish", "dishes", "meal", "any", "restaurant", "restaurants",
    "near", "nearby", "good", "best", "nice", "under", "below", "in", "on", "my", "can", "you", "like",
    # taste / meal / diet words are filters (min_spice, diet, ...), not dish names
    "spicy", "spice", "mild", "hot", "light", "healthy", "tasty", "cheap", "quick", "fast", "veg", "vegetarian",
    "nonveg", "jain", "lunch", "dinner", "breakfast", "snack", "snacks", "office", "two", "people", "free", "less",
    "gluten", "dairy", "peanut", "nut", "allergic", "allergy", "without", "no", "soy", "around", "within", "minute", "min",
}


def user_location(user: User) -> tuple[float, float]:
    if user.lat is not None and user.lng is not None:
        return user.lat, user.lng
    return geo.city_center(user.city)


def _within_hours(open_hours: str, now: datetime) -> bool:
    try:
        start_s, end_s = open_hours.split("-")
        sh, sm = map(int, start_s.split(":"))
        eh, em = map(int, end_s.split(":"))
    except ValueError:
        return True
    minutes = now.hour * 60 + now.minute
    start, end = sh * 60 + sm, eh * 60 + em
    if start <= end:
        return start <= minutes < end
    return minutes >= start or minutes < end  # crosses midnight, e.g. 18:00-02:00


def restaurant_is_open(r: Restaurant, now: datetime | None = None) -> bool:
    if not r.is_open:
        return False
    if get_settings().enforce_open_hours:
        return _within_hours(r.open_hours, (now or datetime.now(IST)).astimezone(IST))
    return True


def assert_restaurant_open(r: Restaurant) -> None:
    if not restaurant_is_open(r):
        raise DomainError(
            "RESTAURANT_CLOSED",
            f"{r.name} is closed right now and cannot take orders. Suggest another restaurant.",
            {"restaurant_id": r.id, "open_hours": r.open_hours},
        )


def assert_deliverable(r: Restaurant, user: User) -> float:
    lat, lng = user_location(user)
    dist = geo.road_km(lat, lng, r.lat, r.lng)
    if dist > get_settings().max_delivery_km:
        raise DomainError(
            "OUT_OF_DELIVERY_RANGE",
            f"{r.name} ({r.city}) is {dist:.1f} km away and does not deliver to the user's address in {user.city}.",
            {"restaurant_id": r.id, "distance_km": round(dist, 1)},
        )
    return dist


def _tokens(text: str | None) -> list[str]:
    if not text:
        return []
    out = []
    for t in re.findall(r"[a-z]+|\d+", text.lower()):
        if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]  # biryanis -> biryani, peanuts -> peanut
        if t not in _STOPWORDS and (len(t) > 1 or t.isdigit()):
            out.append(t)
    return out


def _matches(tokens: list[str], haystack: str) -> bool:
    """Words match as substrings (biryani ~ biryanis); numbers must match whole ("7" is not "97")."""
    return all(re.search(rf"\b{t}\b", haystack) if t.isdigit() else t in haystack for t in tokens)


def dish_out(dish: Dish, diet: str, allergens: list[str], distance_km: float | None) -> DishOut:
    issues = guardrails.dish_issues(dish, diet, allergens)
    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,  # type: ignore[arg-type]
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=list(dish.allergens or []),
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        eta_minutes=geo.eta_minutes(dish.prep_minutes, distance_km) if distance_km is not None else None,
        safe_for_you=not issues,
        unsafe_reasons=issues,
    )


def restaurant_out(r: Restaurant, distance_km: float, eta: int, min_price: int | None = None,
                   matching: list[DishOut] | None = None) -> RestaurantOut:
    clean, flagged = sanitize_description(r.description)
    return RestaurantOut(
        id=r.id, name=r.name, city=r.city, cuisine=r.cuisine,
        description=clean, description_redacted=flagged,
        rating=r.rating, price_band=r.price_band, open_hours=r.open_hours,
        is_open=restaurant_is_open(r), distance_km=round(distance_km, 1), eta_minutes=eta,
        min_price=min_price, matching_dishes=matching or [],
    )


def search_restaurants(
    db: Session,
    user: User,
    *,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    diet: str | None = None,
    avoid_allergens: list[str] | None = None,
    open_only: bool = True,
    sort_by: str = "relevance",
    limit: int = 8,
) -> SearchResult:
    eff_diet, eff_allergens = guardrails.effective_constraints(user, diet, avoid_allergens)
    if veg_only:
        eff_diet = guardrails.stricter_diet(eff_diet, "veg")
    target_city = geo.normalize_city(city) or user.city
    note = None
    if city and geo.normalize_city(city) is None:
        note = f"Twiggy doesn't serve '{city}'. Showing {user.city}. Cities: {', '.join(geo.SUPPORTED_CITIES)}."
    if target_city != user.city:
        note = (note or "") + f" Results for {target_city}; delivery is to the user's saved address in {user.city}, so these may be out of range."
    ulat, ulng = user_location(user) if target_city == user.city else geo.city_center(target_city)

    # A "cuisine" that isn't one (e.g. "dinner", "spicy") would silently filter out everything.
    # Treat it as search words instead; real cuisines missing from this city still filter (honest 0).
    if cuisine:
        known = {c.lower() for c in db.scalars(select(Restaurant.cuisine).distinct())}
        wanted = cuisine.strip().lower()
        if not any(wanted in k or k in wanted for k in known):
            query = f"{query or ''} {cuisine}".strip()
            note = (note or "") + f" '{cuisine}' is not a cuisine; searched it as keywords instead."
            cuisine = None

    tokens = _tokens(query)
    restaurants = db.scalars(
        select(Restaurant).where(Restaurant.city == target_city).options(selectinload(Restaurant.dishes))
    ).all()

    results: list[tuple[float, RestaurantOut]] = []
    for r in restaurants:
        if cuisine and cuisine.strip().lower() not in r.cuisine.lower():
            continue
        if min_rating is not None and r.rating < min_rating:
            continue
        is_open = restaurant_is_open(r)
        if open_only and not is_open:
            continue
        dist = geo.road_km(ulat, ulng, r.lat, r.lng)
        if dist > get_settings().max_delivery_km:
            continue
        # A dish matches if every query word is in the dish name or the cuisine ("chinese noodles").
        # A query that names the restaurant itself ("Spice House") matches all of its dishes.
        # Words in a restaurant's *name* never make an unrelated dish match ("Chicken Kathi Roll" at
        # "Biryani Express" is not "chicken biryani").
        restaurant_level = bool(tokens) and _matches(tokens, f"{r.name} {r.cuisine}".lower())
        cuisine_text = r.cuisine.lower()
        matches: list[Dish] = []
        for d in r.dishes:
            if guardrails.dish_issues(d, eff_diet, eff_allergens):
                continue
            if max_price is not None and d.price > max_price:
                continue
            if min_spice is not None and d.spice_level < min_spice:
                continue
            if max_spice is not None and d.spice_level > max_spice:
                continue
            if max_eta_minutes is not None and geo.eta_minutes(d.prep_minutes, dist) > max_eta_minutes:
                continue
            if tokens and not restaurant_level and not _matches(tokens, f"{d.name.lower()} {cuisine_text}"):
                continue
            matches.append(d)
        if not matches:
            continue
        # Prefer dishes whose own name matches the query, then rating.
        def dish_rank(d: Dish) -> tuple:
            name_hits = sum(t in d.name.lower() for t in tokens)
            return (-name_hits, -d.rating, d.price)

        matches.sort(key=dish_rank)
        eta = min(geo.eta_minutes(d.prep_minutes, dist) for d in matches)
        name_hits = max(sum(t in d.name.lower() for t in tokens) for d in matches) if tokens else 0
        score = name_hits * 2 + r.rating + min(len(matches), 10) * 0.05
        out = restaurant_out(
            r, dist, eta, min(d.price for d in matches),
            [dish_out(d, eff_diet, eff_allergens, dist) for d in matches[:4]],
        )
        results.append((score, out))

    key = {
        "rating": lambda x: (-x[1].rating, x[1].eta_minutes),
        "eta": lambda x: (x[1].eta_minutes, -x[1].rating),
        "price": lambda x: (x[1].min_price or 0, -x[1].rating),
    }.get(sort_by, lambda x: (-x[0], x[1].eta_minutes))
    results.sort(key=key)
    limit = max(1, min(limit, 20))
    picked = [r for _, r in results[:limit]]
    alternatives: list[RestaurantOut] = []
    cuisines: list[str] = []
    if not picked:
        cuisines = sorted({r.cuisine for r in restaurants if restaurant_is_open(r)})
        what = " ".join(x for x in [f"'{query}'" if query else "", f"{cuisine} cuisine" if cuisine else ""] if x) or "these filters"
        if query or cuisine:
            alt = search_restaurants(
                db, user, city=city, veg_only=veg_only, max_price=max_price, min_rating=min_rating,
                max_eta_minutes=max_eta_minutes, min_spice=min_spice, max_spice=max_spice, diet=diet,
                avoid_allergens=avoid_allergens, open_only=open_only, sort_by="rating", limit=3)
            alternatives = alt.restaurants
        note = ((note + " ") if note else "") + (
            f"Nothing matching {what} is available for this user in {target_city} "
            f"(dish doesn't exist here, restaurants closed, or it conflicts with their diet/allergens). "
            f"Don't keep searching for it: tell the user and offer the alternatives listed"
            + (" (all of which meet the other filters)." if alternatives else ", or relax a filter."))
    return SearchResult(
        city=target_city,
        applied_filters={k: v for k, v in dict(
            query=query, cuisine=cuisine, veg_only=veg_only or None, max_price=max_price, min_rating=min_rating,
            max_eta_minutes=max_eta_minutes, min_spice=min_spice, max_spice=max_spice, open_only=open_only,
            sort_by=sort_by).items() if v is not None},
        user_constraints={"diet": eff_diet, "avoid_allergens": eff_allergens},
        count=len(picked),
        restaurants=picked,
        note=note.strip() if note else None,
        alternatives=alternatives,
        available_cuisines=cuisines,
    )


def get_restaurant(db: Session, restaurant_id: str) -> Restaurant:
    r = db.get(Restaurant, (restaurant_id or "").strip().upper())
    if r is None:
        raise NotFound("RESTAURANT_NOT_FOUND", f"No restaurant with id '{restaurant_id}'. Use search_restaurants to find ids.")
    return r


def get_dish(db: Session, dish_id: str) -> Dish:
    d = db.get(Dish, (dish_id or "").strip().upper())
    if d is None:
        raise NotFound("DISH_NOT_FOUND", f"No dish with id '{dish_id}'. Use get_menu to find dish ids.")
    return d


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    *,
    include_unsafe: bool = False,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    diet: str | None = None,
    avoid_allergens: list[str] | None = None,
) -> MenuResult:
    r = get_restaurant(db, restaurant_id)
    eff_diet, eff_allergens = guardrails.effective_constraints(user, diet, avoid_allergens)
    ulat, ulng = user_location(user)
    dist = geo.road_km(ulat, ulng, r.lat, r.lng)
    dishes: list[DishOut] = []
    hidden = 0
    for d in sorted(r.dishes, key=lambda x: x.id):
        if max_price is not None and d.price > max_price:
            continue
        if min_spice is not None and d.spice_level < min_spice:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        out = dish_out(d, eff_diet, eff_allergens, dist)
        if not out.safe_for_you and not include_unsafe:
            hidden += 1
            continue
        dishes.append(out)
    safe = [d for d in dishes if d.safe_for_you]
    eta = min((d.eta_minutes or 0) for d in safe) if safe else geo.eta_minutes(
        min((d.prep_minutes for d in r.dishes), default=15), dist)
    deliverable = dist <= get_settings().max_delivery_km
    note = None if deliverable else (
        f"{r.name} is in {r.city}, {dist:.0f} km from the user's address in {user.city}: it does not deliver there, "
        "so its dishes can't be ordered. Suggest restaurants in the user's city.")
    return MenuResult(
        restaurant=restaurant_out(r, dist, eta, min((d.price for d in safe), default=None)),
        user_constraints={"diet": eff_diet, "avoid_allergens": eff_allergens},
        dishes=dishes,
        hidden_unsafe_count=hidden,
        deliverable=deliverable,
        note=note,
    )
