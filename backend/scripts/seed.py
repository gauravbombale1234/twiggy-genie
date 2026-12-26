"""Create tables and load the dataset.

    python -m scripts.seed           # seed if empty
    python -m scripts.seed --reset   # drop everything and reseed
"""
from __future__ import annotations

import argparse
import logging

from app.core.db import Base, engine, session_scope
from app.services.seed import create_schema, seed_catalog


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--reset", action="store_true", help="drop all tables (users, carts, orders too) and reseed")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.reset:
        Base.metadata.drop_all(engine)
    create_schema()
    with session_scope() as db:
        r, d = seed_catalog(db)
    print(f"Catalog ready: {r} restaurants, {d} dishes")


if __name__ == "__main__":
    main()
