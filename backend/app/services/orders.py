"""Order preview -> confirmation -> placement, tracking, cancellation, and the lifecycle simulator.

Why the confirmation id lives in code: an LLM can be talked into anything (including by text
inside restaurant data), so "ask the user before ordering" cannot only be a prompt instruction.
preview_order freezes the exact cart and issues a short-lived, single-use id bound to the user and
the cart fingerprint. place_order refuses without it, after it expires, after it was used, or if
the cart changed since the preview. Totals above the high-value threshold need an extra explicit
acknowledgement.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.security import new_confirmation_id
from app.models import Cart, Dish, Order, OrderItem, OrderPreview, User
from app.schemas.commerce import CartLine, OrderList, OrderOut, PreviewOut
from app.services import cart as cart_svc
from app.services import catalog, guardrails
from app.services.errors import Conflict, DomainError, GuardrailViolation, NotFound
from app.services.events import bus

LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE = {"PLACED", "ACCEPTED"}
TERMINAL = {"DELIVERED", "CANCELLED"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def delivery_address(user: User) -> str:
    return user.address_line.strip() or f"{user.city} (city centre)"


def _fingerprint(cart: Cart, address: str) -> str:
    payload = {
        "r": cart.restaurant_id,
        "items": sorted((i.dish_id, i.quantity, i.dish.price) for i in cart.items),
        "addr": address,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _revalidate_cart(db: Session, user: User, cart: Cart) -> None:
    """Re-check every line at preview and at placement time, since the profile may have changed."""
    if not cart.items or not cart.restaurant_id:
        raise DomainError("CART_EMPTY", "The cart is empty. Add dishes with add_to_cart first.")
    r = catalog.get_restaurant(db, cart.restaurant_id)
    catalog.assert_restaurant_open(r)
    catalog.assert_deliverable(r, user)
    diet, allergens = guardrails.effective_constraints(user)
    for item in cart.items:
        guardrails.assert_dish_allowed(item.dish, diet, allergens)


def preview_order(db: Session, user: User) -> PreviewOut:
    s = get_settings()
    cart = cart_svc.get_or_create_cart(db, user)
    _revalidate_cart(db, user, cart)
    r = catalog.get_restaurant(db, cart.restaurant_id)  # type: ignore[arg-type]
    subtotal, fee, total = cart_svc.cart_totals(cart)
    addr = delivery_address(user)
    eta = cart_svc.cart_eta(db, cart, user) or 0
    high_value = total > s.high_value_threshold
    over_budget = bool(user.default_budget and total > user.default_budget)
    lines = cart_svc.cart_lines(cart)
    expires = utcnow() + timedelta(seconds=s.confirmation_ttl_seconds)

    # Only the newest preview per user stays valid.
    db.execute(
        update(OrderPreview)
        .where(OrderPreview.user_id == user.id, OrderPreview.used_at.is_(None))
        .values(expires_at=utcnow())
    )
    preview = OrderPreview(
        id=new_confirmation_id(), user_id=user.id, restaurant_id=r.id, cart_version=cart.version,
        cart_fingerprint=_fingerprint(cart, addr),
        snapshot={"items": [line.model_dump() for line in lines], "subtotal": subtotal, "fee": fee,
                  "total": total, "eta": eta, "address": addr},
        total=total, requires_high_value_ack=high_value, expires_at=expires,
    )
    db.add(preview)
    db.flush()

    warnings = []
    if high_value:
        warnings.append(f"HIGH VALUE: total ₹{total} is above ₹{s.high_value_threshold}. Ask the user to confirm this amount again.")
    if not (user.address_line or "").strip():
        warnings.append(f"No street address on the user's profile: delivering to the {user.city} city centre. "
                        "Tell the user and suggest adding their address in their Twiggy profile.")
    if over_budget:
        warnings.append(f"Total ₹{total} is over the user's default budget of ₹{user.default_budget}.")
    instr = ("Show this preview (items, quantities, total, ETA, address) to the user and ask them to reply 'yes'. "
             "Call place_order with this confirmation_id only after the user explicitly says yes in a new message.")
    if high_value:
        instr += " Because the total is above the high-value threshold, the user must explicitly confirm the amount, and place_order needs acknowledge_high_value=true."
    return PreviewOut(
        confirmation_id=preview.id, expires_at=expires.isoformat(), expires_in_seconds=s.confirmation_ttl_seconds,
        restaurant_id=r.id, restaurant_name=r.name, items=lines, subtotal=subtotal, delivery_fee=fee,
        total=total, eta_minutes=eta, delivery_address=addr, requires_high_value_ack=high_value,
        over_default_budget=over_budget, warnings=warnings, instructions_for_agent=instr,
    )


def place_order(db: Session, user: User, confirmation_id: str, acknowledge_high_value: bool = False) -> OrderOut:
    if not confirmation_id or not isinstance(confirmation_id, str):
        raise DomainError("CONFIRMATION_REQUIRED", "place_order needs the confirmation_id returned by preview_order.")
    preview = db.scalar(
        select(OrderPreview).where(OrderPreview.id == confirmation_id.strip(), OrderPreview.user_id == user.id)
    )
    if preview is None:
        raise DomainError("INVALID_CONFIRMATION", "Unknown confirmation id. Call preview_order and get the user's yes first.")
    if preview.used_at is not None:
        raise Conflict("CONFIRMATION_USED", "This confirmation id was already used. Each preview can place one order.")
    newer = db.scalar(select(OrderPreview.id).where(OrderPreview.user_id == user.id,
                                                    OrderPreview.created_at > preview.created_at).limit(1))
    if newer is not None:
        raise Conflict("CONFIRMATION_SUPERSEDED", "A newer preview replaced this one (the cart or order changed). "
                       "Use the confirmation_id from the latest preview_order, after the user confirms it.")
    if as_utc(preview.expires_at) <= utcnow():
        raise DomainError("CONFIRMATION_EXPIRED", "The confirmation id expired. Call preview_order again and re-confirm with the user.")
    if preview.requires_high_value_ack and not acknowledge_high_value:
        raise GuardrailViolation(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Order total ₹{preview.total} is above ₹{get_settings().high_value_threshold}. Ask the user to confirm "
            "this amount explicitly, then call place_order again with acknowledge_high_value=true.",
            {"total": preview.total},
        )

    cart = cart_svc.get_or_create_cart(db, user)
    _revalidate_cart(db, user, cart)
    addr = delivery_address(user)
    if cart.version != preview.cart_version or _fingerprint(cart, addr) != preview.cart_fingerprint:
        raise Conflict("CART_CHANGED", "The cart changed after the preview. Call preview_order again and show the user the new total.")

    # Atomically claim the preview (single use, even under concurrent calls).
    claimed = db.execute(
        update(OrderPreview)
        .where(OrderPreview.id == preview.id, OrderPreview.used_at.is_(None))
        .values(used_at=utcnow())
    ).rowcount
    if claimed != 1:
        raise Conflict("CONFIRMATION_USED", "This confirmation id was already used.")

    s = get_settings()
    subtotal, fee, total = cart_svc.cart_totals(cart)
    now = utcnow()
    order = Order(
        id="ORD-" + secrets.token_hex(4).upper(), user_id=user.id, restaurant_id=cart.restaurant_id,
        confirmation_id=preview.id, status="PLACED", subtotal=subtotal, delivery_fee=fee, total=total,
        eta_minutes=cart_svc.cart_eta(db, cart, user) or 0, delivery_address=addr,
        status_history=[{"status": "PLACED", "at": now.isoformat()}],
        next_transition_at=now + timedelta(seconds=s.simulator_step_seconds),
    )
    for item in cart.items:
        order.items.append(OrderItem(dish_id=item.dish_id, name=item.dish.name, unit_price=item.dish.price,
                                     quantity=item.quantity))
    db.add(order)
    cart.items.clear()
    cart.restaurant_id = None
    cart.version += 1
    db.flush()
    out = order_out(db, order)
    bus.publish(user.id, "order", out.model_dump())
    bus.publish(user.id, "cart", cart_svc.cart_out(db, cart, user).model_dump())
    return out


def _get_order(db: Session, user: User, order_id: str) -> Order:
    order = db.scalar(
        select(Order).where(Order.id == (order_id or "").strip().upper(), Order.user_id == user.id)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
    )
    if order is None:
        raise NotFound("ORDER_NOT_FOUND", f"No order '{order_id}' for this user.")
    return order


def order_out(db: Session, order: Order) -> OrderOut:
    r = order.restaurant or catalog.get_restaurant(db, order.restaurant_id)
    created = as_utc(order.created_at) or utcnow()
    remaining = None
    if order.status not in TERMINAL:
        elapsed = (utcnow() - created).total_seconds() / 60
        remaining = max(0, round(order.eta_minutes - elapsed))
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_([i.dish_id for i in order.items])))}

    def line(i) -> CartLine:
        d = dishes.get(i.dish_id)
        return CartLine(dish_id=i.dish_id, name=i.name, unit_price=i.unit_price, quantity=i.quantity,
                        line_total=i.unit_price * i.quantity, veg_type=d.veg_type if d else "unknown",
                        spice_level=d.spice_level if d else 0, allergens=list(d.allergens or []) if d else [])

    return OrderOut(
        order_id=order.id, status=order.status, restaurant_id=r.id, restaurant_name=r.name,  # type: ignore[arg-type]
        items=[line(i) for i in order.items],
        subtotal=order.subtotal, delivery_fee=order.delivery_fee, total=order.total, eta_minutes=order.eta_minutes,
        minutes_remaining=remaining, delivery_address=order.delivery_address, placed_at=created.isoformat(),
        status_history=list(order.status_history or []), cancellable=order.status in CANCELLABLE,
        cancel_reason=order.cancel_reason,
    )


def track_order(db: Session, user: User, order_id: str | None = None) -> OrderOut:
    if not order_id:
        order = db.scalar(
            select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(1)
        )
        if order is None:
            raise NotFound("NO_ORDERS", "This user has no orders yet.")
        return order_out(db, order)
    return order_out(db, _get_order(db, user, order_id))


def cancel_order(db: Session, user: User, order_id: str, reason: str | None = None) -> OrderOut:
    order = _get_order(db, user, order_id)
    if order.status not in CANCELLABLE:
        raise DomainError(
            "NOT_CANCELLABLE",
            f"Order {order.id} is {order.status} and can no longer be cancelled (only PLACED or ACCEPTED orders can).",
            {"status": order.status},
        )
    order.status = "CANCELLED"
    order.cancel_reason = (reason or "Cancelled by user")[:200]
    order.next_transition_at = None
    order.status_history = [*order.status_history, {"status": "CANCELLED", "at": utcnow().isoformat()}]
    db.flush()
    out = order_out(db, order)
    bus.publish(user.id, "order", out.model_dump())
    return out


def list_orders(db: Session, user: User, limit: int = 20) -> OrderList:
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(limit)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
    ).all()
    return OrderList(orders=[order_out(db, o) for o in orders])


def usual_orders(db: Session, user: User, top: int = 3) -> list[dict]:
    """Preference memory: the user's most-ordered dishes, from delivered or active orders."""
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id, Order.status != "CANCELLED")
        .options(selectinload(Order.items), selectinload(Order.restaurant))
    ).all()
    counts: Counter = Counter()
    meta: dict = {}
    for o in orders:
        for i in o.items:
            key = (o.restaurant_id, i.dish_id)
            counts[key] += i.quantity
            meta[key] = {"restaurant_id": o.restaurant_id, "restaurant_name": o.restaurant.name,
                         "dish_id": i.dish_id, "dish_name": i.name, "unit_price": i.unit_price}
    return [{**meta[k], "times_ordered": n} for k, n in counts.most_common(top)]


# ---------------- simulator ----------------

def advance_due_orders(db: Session) -> int:
    """Move every due order one lifecycle step forward. Called by the background simulator."""
    now = utcnow()
    step = timedelta(seconds=get_settings().simulator_step_seconds)
    due = db.scalars(
        select(Order).where(Order.status.in_(LIFECYCLE[:-1]), Order.next_transition_at.is_not(None))
        .options(selectinload(Order.items), selectinload(Order.restaurant))
    ).all()
    moved = 0
    for order in due:
        if as_utc(order.next_transition_at) > now:  # type: ignore[operator]
            continue
        nxt = LIFECYCLE[LIFECYCLE.index(order.status) + 1]
        order.status = nxt
        order.status_history = [*order.status_history, {"status": nxt, "at": now.isoformat()}]
        order.next_transition_at = None if nxt == "DELIVERED" else now + step
        moved += 1
        db.flush()
        bus.publish(order.user_id, "order", order_out(db, order).model_dump())
    return moved
