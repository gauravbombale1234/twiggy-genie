"""Background order-status simulator: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""
from __future__ import annotations

import asyncio
import logging

from app.core.db import session_scope
from app.services.orders import advance_due_orders

log = logging.getLogger("twiggy.simulator")


def _tick() -> int:
    with session_scope() as db:
        return advance_due_orders(db)


async def run_simulator(poll_seconds: float = 2.0) -> None:
    log.info("Order simulator started")
    while True:
        try:
            moved = await asyncio.to_thread(_tick)
            if moved:
                log.info("Simulator advanced %d order(s)", moved)
        except Exception:  # keep the loop alive
            log.exception("Simulator tick failed")
        await asyncio.sleep(poll_seconds)
