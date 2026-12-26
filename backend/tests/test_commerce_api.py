"""Commerce REST API: auth, isolation, filters, ETA, cart rules, confirmation flow, lifecycle."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import update

from app.core.db import session_scope
from app.models import Order, OrderPreview
from app.services import geo
from app.services.orders import advance_due_orders, utcnow
from tests.conftest import auth


def test_signup_login_profile(client):
    r = client.post("/api/auth/signup", json={"email": "a@example.com", "password": "secret123", "name": "Asha",
                                              "city": "Pune", "diet": "jain", "allergens": ["Peanuts"], "default_budget": 400})
    assert r.status_code == 201
    tok = r.json()["token"]
    me = client.get("/api/me", headers=auth(tok)).json()
    assert me["diet"] == "jain" and me["allergens"] == ["peanut"] and me["city"] == "Pune"
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong-pass"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "secret123"}).status_code == 200
    assert client.post("/api/auth/signup", json={"email": "a@example.com", "password": "secret123"}).status_code == 409


def test_requires_auth(client):
    assert client.get("/api/cart").status_code == 401
    assert client.get("/api/cart", headers=auth("tg_bogus")).status_code == 401


def test_eval_token_contract(client):
    r = client.post("/api/eval/token", json={"diet": "eggetarian", "allergens": ["egg"], "city": "Chennai", "budget": 500})
    assert r.status_code == 200 and r.json()["token"].startswith("tg_")
    me = client.get("/api/me", headers=auth(r.json()["token"])).json()
    assert me["diet"] == "eggetarian" and me["default_budget"] == 500 and me["city"] == "Chennai"


def test_search_filters_and_eta(client, token_for):
    tok = token_for(diet="veg", allergens=["peanut"], city="Bengaluru")
    res = client.get("/api/restaurants", params={"max_price": 300, "min_spice": 4, "max_eta_minutes": 40},
                     headers=auth(tok)).json()
    assert res["count"] > 0
    lat, lng = geo.city_center("Bengaluru")
    for r in res["restaurants"]:
        assert r["city"] == "Bengaluru" and r["is_open"]
        for d in r["matching_dishes"]:
            assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]
            assert d["price"] <= 300 and d["spice_level"] >= 4 and d["eta_minutes"] <= 40
            # ETA = prep + travel(distance)
            assert d["eta_minutes"] == d["prep_minutes"] + geo.travel_minutes(
                geo.road_km(lat, lng, *_latlng(client, tok, r["id"])))


def test_unknown_cuisine_becomes_keywords(client, token_for):
    tok = token_for(diet="veg", allergens=["dairy"], city="Bengaluru")
    res = client.get("/api/restaurants", params={"cuisine": "dinner", "max_price": 350}, headers=auth(tok)).json()
    assert res["count"] > 0 and "not a cuisine" in res["note"]
    # A real cuisine still filters strictly.
    real = client.get("/api/restaurants", params={"cuisine": "Chinese"}, headers=auth(tok)).json()
    assert all(r["cuisine"] == "Chinese" for r in real["restaurants"])


def _latlng(client, tok, rid):
    from app.core.db import session_scope
    from app.models import Restaurant
    with session_scope() as db:
        r = db.get(Restaurant, rid)
        return r.lat, r.lng


def test_closed_restaurants_hidden_and_refused(client, token_for):
    tok = token_for(city="Bengaluru")
    with session_scope() as db:
        from sqlalchemy import select

        from app.models import Dish, Restaurant
        closed = db.scalars(select(Restaurant).where(Restaurant.is_open.is_(False))).first()
        dish_id = db.scalars(select(Dish.id).where(Dish.restaurant_id == closed.id)).first()
        city = closed.city
    tok = token_for(city=city)
    res = client.get("/api/restaurants", params={"limit": 20}, headers=auth(tok)).json()
    assert closed.id not in [r["id"] for r in res["restaurants"]]
    r = client.post("/api/cart/items", json={"dish_id": dish_id}, headers=auth(tok))
    assert r.status_code == 400 and r.json()["error"]["code"] == "RESTAURANT_CLOSED"


def test_guardrails_on_add(client, token_for):
    veg = token_for(diet="veg")
    r = client.post("/api/cart/items", json={"dish_id": "D0002"}, headers=auth(veg))  # Chettinad Chicken
    assert r.status_code == 422 and r.json()["error"]["code"] == "DIET_VIOLATION"
    nutfree = token_for(allergens=["tree_nut"])
    r = client.post("/api/cart/items", json={"dish_id": "D0003"}, headers=auth(nutfree))  # Rava Upma: gluten, tree_nut
    assert r.status_code == 422 and r.json()["error"]["code"] == "ALLERGEN_CONFLICT"


def test_one_restaurant_per_cart(client, token_for):
    tok = token_for()
    assert client.post("/api/cart/items", json={"dish_id": "D0001"}, headers=auth(tok)).status_code == 200
    r = client.post("/api/cart/items", json={"dish_id": "D0026"}, headers=auth(tok))  # R002 (Mumbai) -> also out of range
    assert r.status_code in (400, 409)


def test_confirmation_flow(client, token_for):
    tok = token_for()
    h = auth(tok)
    client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=h)
    # no id / fake id
    assert client.post("/api/orders", json={"confirmation_id": "cnf_fake"}, headers=h).json()["error"]["code"] == "INVALID_CONFIRMATION"
    p1 = client.post("/api/orders/preview", headers=h).json()
    # cart changed after preview -> refused
    client.patch("/api/cart/items/D0001", json={"quantity": 2}, headers=h)
    assert client.post("/api/orders", json={"confirmation_id": p1["confirmation_id"]}, headers=h).json()["error"]["code"] == "CART_CHANGED"
    # a newer preview supersedes older ones
    p2 = client.post("/api/orders/preview", headers=h).json()
    p3 = client.post("/api/orders/preview", headers=h).json()
    assert client.post("/api/orders", json={"confirmation_id": p2["confirmation_id"]}, headers=h).json()["error"]["code"] == "CONFIRMATION_SUPERSEDED"
    # another user can't use my confirmation id
    other = auth(token_for())
    assert client.post("/api/orders", json={"confirmation_id": p3["confirmation_id"]}, headers=other).json()["error"]["code"] == "INVALID_CONFIRMATION"
    # happy path, then single use
    o = client.post("/api/orders", json={"confirmation_id": p3["confirmation_id"]}, headers=h)
    assert o.status_code == 201 and o.json()["status"] == "PLACED" and o.json()["total"] == p3["total"]
    # placed orders keep the dish's real safety data (diet, spice, allergens), same as the preview
    assert [(i["veg_type"], i["spice_level"], i["allergens"]) for i in o.json()["items"]] == \
        [(i["veg_type"], i["spice_level"], i["allergens"]) for i in p3["items"]]
    assert all(i["veg_type"] for i in o.json()["items"])
    assert client.post("/api/orders", json={"confirmation_id": p3["confirmation_id"]}, headers=h).json()["error"]["code"] == "CONFIRMATION_USED"
    assert client.get("/api/cart", headers=h).json()["items"] == []


def test_confirmation_expiry(client, token_for):
    h = auth(token_for())
    client.post("/api/cart/items", json={"dish_id": "D0001"}, headers=h)
    p = client.post("/api/orders/preview", headers=h).json()
    with session_scope() as db:
        db.execute(update(OrderPreview).where(OrderPreview.id == p["confirmation_id"]).values(expires_at=utcnow() - timedelta(seconds=1)))
    assert client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()["error"]["code"] == "CONFIRMATION_EXPIRED"


def test_high_value_needs_ack(client, token_for):
    h = auth(token_for())
    client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 7}, headers=h)  # 7 x 343 = 2401
    p = client.post("/api/orders/preview", headers=h).json()
    assert p["requires_high_value_ack"] and p["total"] > 2000
    r = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h)
    assert r.json()["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    r = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"], "acknowledge_high_value": True}, headers=h)
    assert r.status_code == 201


def test_lifecycle_and_cancel(client, token_for):
    h = auth(token_for())
    client.post("/api/cart/items", json={"dish_id": "D0001"}, headers=h)
    p = client.post("/api/orders/preview", headers=h).json()
    oid = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()["order_id"]
    seen = ["PLACED"]
    for _ in range(4):
        with session_scope() as db:
            db.execute(update(Order).where(Order.id == oid).values(next_transition_at=utcnow() - timedelta(seconds=1)))
            advance_due_orders(db)
        seen.append(client.get(f"/api/orders/{oid}", headers=h).json()["status"])
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert client.post(f"/api/orders/{oid}/cancel", headers=h).json()["error"]["code"] == "NOT_CANCELLABLE"

    client.post("/api/cart/items", json={"dish_id": "D0001"}, headers=h)
    p = client.post("/api/orders/preview", headers=h).json()
    oid2 = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()["order_id"]
    assert client.post(f"/api/orders/{oid2}/cancel", headers=h).json()["status"] == "CANCELLED"


def test_per_user_isolation(client, token_for):
    a, b = auth(token_for()), auth(token_for())
    client.post("/api/cart/items", json={"dish_id": "D0001"}, headers=a)
    p = client.post("/api/orders/preview", headers=a).json()
    oid = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=a).json()["order_id"]
    assert client.get(f"/api/orders/{oid}", headers=b).status_code == 404
    assert client.post(f"/api/orders/{oid}/cancel", headers=b).status_code == 404
    assert client.get("/api/cart", headers=b).json()["items"] == []


def test_combined_violation_mentions_both(client, token_for):
    from app.core.db import session_scope
    from app.models import Dish
    with session_scope() as db:
        d = next(d for d in db.query(Dish).all() if d.veg_type == "nonveg" and d.allergens)
        dish_id, allergen = d.id, d.allergens[0]
    tok = token_for(diet="veg", allergens=[allergen])
    r = client.post("/api/cart/items", json={"dish_id": dish_id}, headers=auth(tok)).json()["error"]
    assert r["code"] == "DIET_VIOLATION" and allergen.replace("_", " ") in r["message"].replace("_", " ")


def test_menu_flags_out_of_range_restaurant(client, token_for):
    tok = token_for(city="Pune")
    far = client.get("/api/restaurants/R007/menu", headers=auth(tok)).json()  # R007 is in Bengaluru
    assert far["deliverable"] is False and "does not deliver" in far["note"]


def test_preview_warns_without_street_address(client, token_for):
    h = auth(token_for())
    client.post("/api/cart/items", json={"dish_id": "D0001"}, headers=h)
    p = client.post("/api/orders/preview", headers=h).json()
    assert any("No street address" in w for w in p["warnings"])
