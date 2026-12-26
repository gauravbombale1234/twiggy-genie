"""Commerce REST API: catalogue, cart, orders, and the live-events stream."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.db import get_db
from app.models import User
from app.schemas.api import AddItemIn, CancelIn, PlaceOrderIn, UpdateItemIn
from app.schemas.commerce import CartOut, MenuResult, OrderList, OrderOut, PreviewOut, SearchResult
from app.services import cart as cart_svc
from app.services import catalog
from app.services import orders as order_svc
from app.services.events import bus

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants", response_model=SearchResult)
def search(
    q: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = Query(None, ge=0),
    min_rating: float | None = Query(None, ge=0, le=5),
    max_eta_minutes: int | None = Query(None, ge=1),
    min_spice: int | None = Query(None, ge=0, le=5),
    max_spice: int | None = Query(None, ge=0, le=5),
    open_only: bool = True,
    sort_by: str = "relevance",
    limit: int = Query(12, ge=1, le=20),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return catalog.search_restaurants(
        db, user, query=q, city=city, cuisine=cuisine, veg_only=veg_only, max_price=max_price, min_rating=min_rating,
        max_eta_minutes=max_eta_minutes, min_spice=min_spice, max_spice=max_spice, open_only=open_only,
        sort_by=sort_by, limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResult)
def menu(restaurant_id: str, include_unsafe: bool = True, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return catalog.get_menu(db, user, restaurant_id, include_unsafe=include_unsafe)


@router.get("/cart", response_model=CartOut)
def view_cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = cart_svc.view_cart(db, user)
    db.commit()
    return out


@router.post("/cart/items", response_model=CartOut)
def add_item(body: AddItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = cart_svc.add_to_cart(db, user, body.dish_id, body.quantity, replace_cart=body.replace_cart)
    db.commit()
    return out


@router.patch("/cart/items/{dish_id}", response_model=CartOut)
def update_item(dish_id: str, body: UpdateItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = cart_svc.update_cart_item(db, user, dish_id, body.quantity)
    db.commit()
    return out


@router.delete("/cart", response_model=CartOut)
def clear(user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = cart_svc.clear_cart(db, user)
    db.commit()
    return out


@router.post("/orders/preview", response_model=PreviewOut)
def preview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = order_svc.preview_order(db, user)
    db.commit()
    return out


@router.post("/orders", response_model=OrderOut, status_code=201)
def place(body: PlaceOrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = order_svc.place_order(db, user, body.confirmation_id, body.acknowledge_high_value)
    db.commit()
    return out


@router.get("/orders", response_model=OrderList)
def list_orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return order_svc.list_orders(db, user)


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return order_svc.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: str, body: CancelIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = order_svc.cancel_order(db, user, order_id, body.reason if body else None)
    db.commit()
    return out


@router.get("/events")
async def events(request: Request, user: User = Depends(current_user)):
    """Server-sent events: live cart and order-status updates for the signed-in user."""
    q = bus.subscribe(user.id)

    async def stream():
        try:
            yield "event: ready\ndata: {}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'])}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            bus.unsubscribe(user.id, q)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
