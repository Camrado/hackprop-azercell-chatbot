"""POST /chat: validation, idempotency, per-session lock, deadline, sanitization."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

import engine
from config import settings
from kb_codes import valid_codes

log = logging.getLogger("hackprop.chat")
router = APIRouter()

MAX_BODY = 64 * 1024
MAX_REPLY = 1200
MAX_SOURCES = 6
FIELDS = ("session_id", "request_id", "message", "account_token")

INVALID_REPLY = "Sorğunu emal edə bilmədim. Zəhmət olmasa mesajınızı yenidən yazın."
HEADERS = {"Cache-Control": "no-store"}


def json_response(body: dict[str, Any]) -> Response:
    return Response(
        content=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers=HEADERS,
    )


class SessionLocks:
    """asyncio.Lock per session_id, LRU-bounded. Locks that are held or awaited are never evicted."""

    def __init__(self, max_size: int = 4096):
        self.max_size = max_size
        self._locks: OrderedDict[str, asyncio.Lock] = OrderedDict()

    def get(self, sid: str) -> asyncio.Lock:
        lock = self._locks.get(sid)
        if lock is None:
            lock = self._locks[sid] = asyncio.Lock()
        self._locks.move_to_end(sid)
        if len(self._locks) > self.max_size:
            for key in list(self._locks):
                if len(self._locks) <= self.max_size:
                    break
                if key != sid and not self._locks[key].locked():
                    del self._locks[key]
        return lock


def parse_turn(raw: bytes) -> dict[str, str] | None:
    if len(raw) > MAX_BODY:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    turn: dict[str, str] = {}
    for f in FIELDS:
        v = data.get(f)
        if not isinstance(v, str) or not v.strip():
            return None
        turn[f] = v if f == "message" else v.strip()
    return turn


def sanitize(result: Any, turn: dict[str, str], session: dict[str, Any]) -> dict[str, Any]:
    """Always returns exactly {"reply": str, "source_ids": [valid codes]} with no token inside."""
    if not isinstance(result, dict):
        result = {}
    reply = result.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        reply = engine.safe_fallback(turn, session)["reply"]
    reply = reply.strip()
    if len(reply) > MAX_REPLY:
        cut = reply[:MAX_REPLY]
        reply = cut[: cut.rfind(" ")] if " " in cut else cut
        reply = reply.rstrip() + "…"
    codes = valid_codes()
    source_ids: list[str] = []
    raw_ids = result.get("source_ids")
    for code in raw_ids if isinstance(raw_ids, list) else []:
        if isinstance(code, str):
            code = code.strip()
            if code in codes and code not in source_ids:
                source_ids.append(code)
    source_ids = source_ids[:MAX_SOURCES]
    body = {"reply": reply, "source_ids": source_ids}
    token = turn.get("account_token", "")
    if token and (token in reply or token in json.dumps(body, ensure_ascii=False)):
        log.warning("account token found in response; replaced with fallback (sid=%s rid=%s)",
                    turn.get("session_id"), turn.get("request_id"))
        fb = engine.safe_fallback(turn, session)
        reply = fb.get("reply") if isinstance(fb, dict) else None
        if not isinstance(reply, str) or not reply.strip() or token in reply:
            reply = engine.FALLBACK_REPLY
        body = {"reply": reply, "source_ids": []}
    return body


async def run_turn(turn: dict[str, str], session: dict[str, Any]) -> dict[str, Any]:
    try:
        return await asyncio.wait_for(engine.handle_turn(turn, session), settings.TURN_DEADLINE_S)
    except asyncio.TimeoutError:
        log.error("turn deadline exceeded (sid=%s rid=%s)", turn["session_id"], turn["request_id"])
        session["_turn_info"] = {"decision": "timeout", "understand_source": "unknown",
                                 "error": "TimeoutError: turn deadline exceeded"}
    except Exception as e:  # never 500 to the organizers
        log.exception("engine error (sid=%s rid=%s)", turn["session_id"], turn["request_id"])
        session["_turn_info"] = {"decision": "error", "understand_source": "unknown",
                                 "error": type(e).__name__}
    try:
        return engine.safe_fallback(turn, session)
    except Exception:
        log.exception("safe_fallback failed")
        return {"reply": engine.FALLBACK_REPLY, "source_ids": []}


def log_turn(store, turn: dict[str, str], body: dict[str, Any], info: dict[str, Any] | None,
             origin: str, latency_ms: int) -> None:
    """Admin panel turn_log row. Called after the reply is final; never raises."""
    try:
        from admin_log import turn_row
        store.log_turn(turn_row(turn, body, info or {}, origin, latency_ms))
    except Exception:
        log.exception("turn_log write failed (sid=%s rid=%s); reply unaffected",
                      turn.get("session_id"), turn.get("request_id"))


async def process(turn: dict[str, str], store, locks: SessionLocks,
                  origin: str = "chat") -> dict[str, Any]:
    sid, rid = turn["session_id"], turn["request_id"]
    stored = store.get_response(sid, rid)
    if stored is not None:
        return stored
    async with locks.get(sid):
        stored = store.get_response(sid, rid)  # concurrent duplicate finished while we waited
        if stored is not None:
            return stored
        session = store.load_session(sid)
        started = time.monotonic()
        result = await run_turn(turn, session)
        body = sanitize(result, turn, session)
        turn_info = session.pop("_turn_info", None)  # admin diagnostics: never persisted
        session.pop("_turn_summary", None)
        session["turn_count"] = int(session.get("turn_count") or 0) + 1
        token = turn.get("account_token") or ""
        user_text = turn["message"].replace(token, "[gizli]") if len(token) >= 6 else turn["message"]
        session.setdefault("history", []).append({
            "rid": rid, "user": user_text, "assistant": body["reply"],
            "source_ids": body["source_ids"], "ts": time.time(),
        })
        store.save_session(sid, session)
        store.put_response(sid, rid, body)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        log.info("turn sid=%s rid=%s %d ms sources=%s", sid, rid, elapsed_ms, body["source_ids"])
        log_turn(store, turn, body, turn_info, origin, elapsed_ms)
        return body


@router.post("/chat")
async def chat(request: Request) -> Response:
    try:
        raw = await request.body()
    except Exception:
        raw = b""
    turn = parse_turn(raw)
    if turn is None:
        log.warning("invalid /chat body (%d bytes)", len(raw))
        return json_response({"reply": INVALID_REPLY, "source_ids": []})
    try:
        body = await process(turn, request.app.state.store, request.app.state.locks)
    except Exception:
        log.exception("unexpected /chat failure (sid=%s rid=%s)",
                      turn["session_id"], turn["request_id"])
        body = sanitize(None, turn, {})
    return json_response(body)
