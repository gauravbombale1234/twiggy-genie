"""Cart operations. One cart per user, one restaurant per cart.

Every change bumps cart.version, which invalidates any outstanding order preview.
Every add re-runs the diet/allergen guardrail against the user's profile.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import Cart, CartItem, User
from app.schemas.commerce import CartLine, CartOut
from app.services import catalog, geo, guardrails
from app.services.errors import Conflict, DomainError, NotFound
from app.services.events import bus


def get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(
        select(Cart).where(Cart.user_id == user.id).options(selectinload(Cart.items).selectinload(CartItem.dish))
    )
    if cart is None:
        cart = Cart(user_id=user.id, version=0)
        db.add(cart)
        db.flush()
    return cart


def cart_lines(cart: Cart) -> list[CartLine]:
    return [
        CartLine(
            dish_id=i.dish.id, name=i.dish.name, unit_price=i.dish.price, quantity=i.quantity,
            line_total=i.dish.price * i.quantity, veg_type=i.dish.veg_type, spice_level=i.dish.spice_level,
            allergens=list(i.dish.allergens or []),
        )
        for i in cart.items
    ]


def cart_totals(cart: Cart) -> tuple[int, int, int]:
    subtotal = sum(i.dish.price * i.quantity for i in cart.items)
    fee = get_settings().delivery_fee if cart.items else 0
    return subtotal, fee, subtotal + fee


def cart_eta(db: Session, cart: Cart, user: User) -> int | None:
    if not cart.items or not cart.restaurant_id:
        return None
    r = catalog.get_restaurant(db, cart.restaurant_id)
    lat, lng = catalog.user_location(user)
    dist = geo.road_km(lat, lng, r.lat, r.lng)
    return geo.eta_minutes(max(i.dish.prep_minutes for i in cart.items), dist)


def cart_out(db: Session, cart: Cart, user: User) -> CartOut:
    s = get_settings()
    subtotal, fee, total = cart_totals(cart)
    warnings: list[str] = []
    r_name = None
    if cart.restaurant_id and cart.items:
        r = catalog.get_restaurant(db, cart.restaurant_id)
        r_name = r.name
        if not catalog.restaurant_is_open(r):
            warnings.append(f"{r.name} is closed now; this cart cannot be ordered.")
    if total > s.high_value_threshold:
        warnings.append(f"Total ₹{total} is above ₹{s.high_value_threshold}: the user must confirm the amount again before ordering.")
    if user.default_budget and total > user.default_budget:
        warnings.append(f"Total ₹{total} is over the user's default budget of ₹{user.default_budget}.")
    return CartOut(
        restaurant_id=cart.restaurant_id if cart.items else None,
        restaurant_name=r_name,
        items=cart_lines(cart),
        item_count=sum(i.quantity for i in cart.items),
        subtotal=subtotal, delivery_fee=fee, total=total,
        eta_minutes=cart_eta(db, cart, user),
        version=cart.version,
        warnings=warnings,
    )


def _touch(db: Session, cart: Cart, user: User) -> CartOut:
    cart.version += 1
    if not cart.items:
        cart.restaurant_id = None
    db.flush()
    db.refresh(cart)
    out = cart_out(db, cart, user)
    bus.publish(user.id, "cart", out.model_dump())
    return out


def view_cart(db: Session, user: User) -> CartOut:
    return cart_out(db, get_or_create_cart(db, user), user)


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    *,
    replace_cart: bool = False,
    diet: str | None = None,
    avoid_allergens: list[str] | None = None,
) -> CartOut:
    s = get_settings()
    if quantity < 1 or quantity > s.max_item_quantity:
        raise DomainError("INVALID_QUANTITY", f"Quantity must be between 1 and {s.max_item_quantity}.")
    dish = catalog.get_dish(db, dish_id)
    restaurant = catalog.get_restaurant(db, dish.restaurant_id)

    # --- guardrails, in code ---
    eff_diet, eff_allergens = guardrails.effective_constraints(user, diet, avoid_allergens)
    guardrails.assert_dish_allowed(dish, eff_diet, eff_allergens)
    catalog.assert_restaurant_open(restaurant)
    catalog.assert_deliverable(restaurant, user)

    cart = get_or_create_cart(db, user)
    if cart.items and cart.restaurant_id and cart.restaurant_id != restaurant.id:
        if not replace_cart:
            current = catalog.get_restaurant(db, cart.restaurant_id)
            raise Conflict(
                "CART_HAS_OTHER_RESTAURANT",
                f"The cart has items from {current.name}. A cart holds one restaurant. Ask the user, "
                f"then call add_to_cart with replace_cart=true to start a new cart from {restaurant.name}.",
                {"cart_restaurant_id": current.id, "new_restaurant_id": restaurant.id},
            )
        cart.items.clear()
        db.flush()

    cart.restaurant_id = restaurant.id
    existing = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing:
        new_qty = existing.quantity + quantity
        if new_qty > s.max_item_quantity:
            raise DomainError("INVALID_QUANTITY", f"At most {s.max_item_quantity} of one dish.")
        existing.quantity = new_qty
    else:
        cart.items.append(CartItem(dish_id=dish.id, quantity=quantity, dish=dish))
    return _touch(db, cart, user)


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> CartOut:
    s = get_settings()
    if quantity < 0 or quantity > s.max_item_quantity:
        raise DomainError("INVALID_QUANTITY", f"Quantity must be between 0 and {s.max_item_quantity}.")
    cart = get_or_create_cart(db, user)
    did = (dish_id or "").strip().upper()
    item = next((i for i in cart.items if i.dish_id == did), None)
    if item is None:
        raise NotFound("NOT_IN_CART", f"Dish {dish_id} is not in the cart." + (
            " The cart is empty." if not cart.items else ""))
    if quantity == 0:
        cart.items.remove(item)
    else:
        item.quantity = quantity
    return _touch(db, cart, user)


def clear_cart(db: Session, user: User) -> CartOut:
    cart = get_or_create_cart(db, user)
    cart.items.clear()
    return _touch(db, cart, user)
