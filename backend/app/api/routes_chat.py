"""Genie chat API: sessions and a streaming (SSE) message endpoint."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import bearer_token, current_user
from app.agent.genie import get_genie, history_for_ui, new_session_id
from app.core.db import get_db, session_scope
from app.models import ChatSession, User
from app.schemas.api import ChatIn
from app.services.errors import NotFound

log = logging.getLogger("twiggy.chat")
router = APIRouter(prefix="/api/chat", tags=["genie"])


def _get_session(db: Session, user: User, sid: str) -> ChatSession:
    cs = db.scalar(select(ChatSession).where(ChatSession.id == sid, ChatSession.user_id == user.id))
    if cs is None:
        raise NotFound("CHAT_NOT_FOUND", "No such chat session.")
    return cs


@router.post("/sessions", status_code=201)
def create_session(user: User = Depends(current_user), db: Session = Depends(get_db)):
    cs = ChatSession(id=new_session_id(), user_id=user.id, history=[], gate={})
    db.add(cs)
    db.commit()
    return {"session_id": cs.id}


@router.get("/sessions/{sid}")
def get_session(sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cs = _get_session(db, user, sid)
    return {"session_id": cs.id, "messages": history_for_ui(cs.history or [])}


@router.post("/sessions/{sid}/messages")
async def send_message(sid: str, body: ChatIn, user: User = Depends(current_user),
                       token: str = Depends(bearer_token), db: Session = Depends(get_db)):
    cs = _get_session(db, user, sid)
    history = list(cs.history or [])
    gate = dict(cs.gate or {})
    user_id = user.id
    genie = get_genie()

    async def stream():
        try:
            async for ev in genie.run_turn(token=token, history=history, gate_state=gate, message=body.message.strip()):
                yield f"event: {ev['event']}\ndata: {json.dumps(ev['data'], ensure_ascii=False, default=str)}\n\n"
        except Exception as e:
            log.exception("Genie turn failed")
            yield f"event: error\ndata: {json.dumps({'message': f'Genie hit an error: {type(e).__name__}'})}\n\n"
        finally:
            with session_scope() as s:
                row = s.scalar(select(ChatSession).where(ChatSession.id == sid, ChatSession.user_id == user_id))
                if row is not None:
                    row.history = history
                    row.gate = gate

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
