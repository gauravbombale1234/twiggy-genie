"""Load the dataset (restaurants.json, dishes.json) into the database. Ids are kept as-is."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import Base, engine, session_scope
from app.models import Dish, Restaurant

log = logging.getLogger(__name__)


def create_schema() -> None:
    import app.models  # noqa: F401  (register tables)

    Base.metadata.create_all(engine)


def seed_catalog(db: Session, dataset_dir: Path | None = None, *, force: bool = False) -> tuple[int, int]:
    dataset_dir = dataset_dir or get_settings().dataset_dir
    existing = db.scalar(select(func.count()).select_from(Restaurant)) or 0
    if existing and not force:
        return existing, db.scalar(select(func.count()).select_from(Dish)) or 0
    if force:
        db.query(Dish).delete()
        db.query(Restaurant).delete()
        db.flush()
    restaurants = json.loads((dataset_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((dataset_dir / "dishes.json").read_text(encoding="utf-8"))
    for r in restaurants:
        db.add(Restaurant(
            id=r["id"], name=r["name"], city=r["city"], cuisine=r["cuisine"], description=r.get("description", ""),
            lat=float(r["lat"]), lng=float(r["lng"]), rating=float(r["rating"]), open_hours=r["open_hours"],
            is_open=bool(r["is_open"]), price_band=int(r["price_band"]),
        ))
    db.flush()
    for d in dishes:
        db.add(Dish(
            id=d["id"], restaurant_id=d["restaurant_id"], name=d["name"], veg_type=d["veg_type"],
            jain_friendly=bool(d["jain_friendly"]), spice_level=int(d["spice_level"]),
            allergens=list(d.get("allergens") or []), price=int(d["price"]), prep_minutes=int(d["prep_minutes"]),
            rating=float(d["rating"]),
        ))
    db.flush()
    log.info("Seeded %d restaurants and %d dishes", len(restaurants), len(dishes))
    return len(restaurants), len(dishes)


def init_db() -> None:
    create_schema()
    with session_scope() as db:
        seed_catalog(db)
