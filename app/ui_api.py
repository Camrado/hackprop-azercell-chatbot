"""Demo-UI routes, enabled only with PRACTICE_MODE=true.

    POST /ui/message  {session_id?, fixture?, message} -> UiMessageResponse
    POST /ui/report   {session_id}                     -> practice report (debug drawer)
    GET  /ui/fixtures                                  -> fixtures with Azerbaijani labels
    POST /ui/lang     {session_id, lang}               -> remembers the chosen language

The browser never sees an account token: the server asks the practice service for the turn
(which carries the token), passes it to the SAME pipeline as /chat (chat_api.process —
idempotency, per-session lock, sanitizer, history), then reads the account with that token for the
side panel. The pydantic models below are the source of truth for frontend/src/types.ts.
"""
from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import account_client as ac
import chat_api
from config import APP_DIR, settings
from engine.catalog import PACKS

log = logging.getLogger("hackprop.ui")
router = APIRouter(prefix="/ui")

Lang = Literal["az", "en", "ru", "tr"]
MAX_MESSAGE = 2000
NO_STORE = {"Cache-Control": "no-store"}


# --------------------------------------------------------------------------- response models
class Source(BaseModel):
    code: str
    title: str
    text: str
    page: int | None = None


class Pack(BaseModel):
    pack_id: str
    used_pct: int
    auto_renew: bool


class Account(BaseModel):
    tariff: str
    tariff_name: str
    line_status: str
    roaming_active: bool
    mobile_q: int
    wallet_q: int
    packs: list[Pack]
    last_receipt: dict[str, Any] | None = None


class Quote(BaseModel):
    pack_id: str
    gb: float
    days: int
    price_q: int
    mobile_q: int
    wallet_q: int


class UiMessageResponse(BaseModel):
    session_id: str
    reply: str
    sources: list[Source]
    account: Account | None
    quote: Quote | None
    lang: Lang = "az"
    latency_ms: int


class Fixture(BaseModel):
    name: str
    label: str
    description: str


class UiError(BaseModel):
    error: Literal["practice_unavailable", "invalid_request", "session_not_found"]
    message: str


class UiMessageRequest(BaseModel):
    session_id: str | None = None
    fixture: str | None = None
    message: str = Field(min_length=1, max_length=MAX_MESSAGE)


class UiReportRequest(BaseModel):
    session_id: str


class UiLangRequest(BaseModel):
    session_id: str
    lang: Lang


PRACTICE_UNAVAILABLE = ("Demo üçün məşq rejimi lazımdır: hesab xidmətində /practice marşrutları yoxdur "
                        "(yarış rejimi). /chat bundan asılı deyil.")


# --------------------------------------------------------------------------- helpers
@lru_cache(maxsize=1)
def fixtures() -> list[dict[str, Any]]:
    return json.loads((APP_DIR / "data" / "fixtures.json").read_text(encoding="utf-8"))


def _error(status: int, kind: str, message: str) -> JSONResponse:
    return JSONResponse(UiError(error=kind, message=message).model_dump(), status_code=status, headers=NO_STORE)


def _tariff_name(code: str) -> str:
    try:
        from llm.prompts import _tariff_name as name
        return name(code) or ""
    except Exception:
        return ""


def to_account(acct: ac.Account | None) -> Account | None:
    if acct is None:
        return None
    return Account(tariff=acct.tariff, tariff_name=_tariff_name(acct.tariff), line_status=acct.line_status,
                   roaming_active=acct.roaming_active, mobile_q=acct.mobile_q, wallet_q=acct.wallet_q,
                   packs=[Pack(**p) for p in acct.packs], last_receipt=acct.last_receipt)


def to_quote(q: dict | None) -> Quote | None:
    if not q or q.get("pack_id") not in PACKS:
        return None
    spec = PACKS[q["pack_id"]]
    return Quote(pack_id=q["pack_id"], gb=spec["gb"], days=spec["days"], price_q=int(q["price_q"]),
                 mobile_q=int(q["mobile_q"]), wallet_q=int(q["wallet_q"]))


def to_sources(codes: list[str]) -> list[Source]:
    from kb.render import section_payload
    out = []
    for c in codes:
        p = section_payload(c)
        if p:
            out.append(Source(**p))
    return out


# --------------------------------------------------------------------------- routes
@router.get("/fixtures", response_model=list[Fixture])
async def get_fixtures():
    return JSONResponse([Fixture(**f).model_dump() for f in fixtures()], headers=NO_STORE)


@router.post("/message", response_model=UiMessageResponse,
             responses={400: {"model": UiError}, 404: {"model": UiError}, 503: {"model": UiError}})
async def ui_message(req: UiMessageRequest, request: Request):
    # demo UI talks to the practice service (PRACTICE_URL) even when HP_URL is the organizers' URL
    with ac.base_url_override(settings.PRACTICE_URL):
        return await _ui_message(req, request)


async def _ui_message(req: UiMessageRequest, request: Request):
    names = {f["name"] for f in fixtures()}
    if req.session_id is None and (req.fixture or "standard") not in names:
        return _error(400, "invalid_request", "Naməlum test hesabı.")
    body = {"message": req.message}
    if req.session_id:
        body["session_id"] = req.session_id
    else:
        body["fixture"] = req.fixture or "standard"
    pr = await ac.practice_post("/practice/turn", body)
    if pr.status == 404 and req.session_id:
        return _error(404, "session_not_found", "Söhbət tapılmadı, yeni söhbət başladın.")
    if pr.status != 200 or not all(isinstance(pr.data.get(k), str) for k in chat_api.FIELDS):
        log.warning("practice turn failed (status=%s)", pr.status)
        return _error(503, "practice_unavailable", PRACTICE_UNAVAILABLE)
    turn = {k: pr.data[k] for k in chat_api.FIELDS}

    started = time.monotonic()
    result = await chat_api.process(turn, request.app.state.store, request.app.state.locks, origin="ui")
    latency_ms = int((time.monotonic() - started) * 1000)

    # the side panel reads the account with this turn's token (valid until the next turn)
    res = await ac.get_account(turn["account_token"])
    acct = ac.parse_account(res.data) if res.status == 200 else None
    session = request.app.state.store.load_session(turn["session_id"])
    lang = session.get("lang") if session.get("lang") in ("az", "en", "ru", "tr") else "az"
    resp = UiMessageResponse(session_id=turn["session_id"], reply=result["reply"],
                             sources=to_sources(result["source_ids"]), account=to_account(acct),
                             quote=to_quote(session.get("quote")), lang=lang, latency_ms=latency_ms)
    return JSONResponse(resp.model_dump(), headers=NO_STORE)


@router.post("/report")
async def ui_report(req: UiReportRequest):
    with ac.base_url_override(settings.PRACTICE_URL):
        pr = await ac.practice_post("/practice/report", {"session_id": req.session_id})
    if pr.status == 404:
        return _error(404, "session_not_found", "Söhbət tapılmadı.")
    if pr.status != 200:
        return _error(503, "practice_unavailable", PRACTICE_UNAVAILABLE)
    return JSONResponse(pr.data, headers=NO_STORE)


@router.post("/lang")
async def ui_lang(req: UiLangRequest, request: Request):
    """Stores an explicit language choice (the engine answers in Azerbaijani until then)."""
    store = request.app.state.store
    async with request.app.state.locks.get(req.session_id):  # same lock as /chat: no lost update
        session = store.load_session(req.session_id)
        session["lang"] = req.lang
        store.save_session(req.session_id, session)
    return JSONResponse({"session_id": req.session_id, "lang": req.lang}, headers=NO_STORE)
