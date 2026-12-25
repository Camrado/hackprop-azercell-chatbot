"""Assistant engine: the per-turn pipeline.

    account -> understand (LLM / fast path / regex fallback) -> flow.decide -> flow.execute
    -> compose (guards, citations, personalization) -> {"reply", "source_ids"}

Contract used by chat_api (keep it):
    async handle_turn(turn, session) -> {"reply": str, "source_ids": list[str]}
    safe_fallback(turn, session)     -> same shape; used on timeout/exception.

`turn` = {"session_id","request_id","message","account_token"}.
`session` = mutable state dict from store (history, prefs, quote, last_receipt, ...);
the engine may change it in place and chat_api persists it after the turn.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, TypedDict

from config import settings

log = logging.getLogger("hackprop.engine")

# Total time for reading the account (incl. retries): leaves room for the LLM call in the deadline.
ACCOUNT_BUDGET_S = min(settings.ACCOUNT_TIMEOUT_S + 1.0, 6.0)


class ChatResult(TypedDict):
    reply: str
    source_ids: list[str]


FALLBACK_REPLY = ("Texniki problem yarandı. Heç bir yeni ödəniş edilmədi. "
                  "Zəhmət olmasa bir azdan yenidən yazın.")


async def read_account(token: str):
    """GET /account; one more try on a failure (read-only, safe). None → no-account mode:
    information is still answered, but nothing is offered or bought (flow handles it)."""
    import account_client as ac

    async def _read():
        res = await ac.get_account(token)  # retries a transport error (status 0) itself
        if res.status not in (0, 200):     # e.g. 401/5xx: one more read, nothing stacked on 0
            res = await ac.get_account(token)
        return res

    try:  # bounded, so a hanging service leaves time for the info answer (TURN_DEADLINE_S)
        res = await asyncio.wait_for(_read(), ACCOUNT_BUDGET_S)
    except asyncio.TimeoutError:
        log.warning("account read exceeded %.1f s; continuing without account", ACCOUNT_BUDGET_S)
        return None
    if res.status != 200:
        log.warning("account unavailable (status=%s); continuing without account", res.status)
        return None
    try:
        return ac.parse_account(res.data)
    except Exception:
        log.exception("account response not parsable")
        return None


async def handle_turn(turn: dict[str, str], session: dict[str, Any]) -> ChatResult:
    """One /chat turn. History, turn_count and idempotency are handled by chat_api."""
    from engine import compose, consent, flow, products
    from llm import understand as llm_understand

    token = turn["account_token"]
    account = await read_account(token)
    llm_understand.LAST_META.set(None)
    uncertain_before = session.get("uncertain_quote")
    u = await llm_understand.understand(turn["message"], session, account, redact=(token,))
    meta = llm_understand.LAST_META.get()
    activated_quote = None
    u = products.check(u, turn["message"], session)  # a made-up pack name never becomes a real pack
    u = consent.check(u, turn["message"])            # "bəli?" or "bəli, 3 dəfə al" is not consent
    # the "doesn't exist" list is for purchase requests; a question about it is answered by the model
    if getattr(u, "unknown_product", None) and not u.has("harmful") and (u.has("buy") or not u.info_answer):
        text, codes = products.unknown_product_reply(u.unknown_product, account)
        d = flow.Decision("unknown_product", text, codes, data={"product": u.unknown_product})
        session["last_kind"] = "unknown_product"
    else:
        d = flow.decide(u, session, account, turn)
        activated_quote = d.quote if d.will_activate else None
        d = await flow.execute(d, session, account, turn)
    reply, source_ids = compose.compose(u, d, account, turn, session)
    try:  # admin panel diagnostics: facts only, never changes the reply
        from engine.turn_info import build_turn_info
        session["_turn_info"] = build_turn_info(
            u, d, meta, session, activated_quote, uncertain_before,
            session.pop("_turn_summary", None))
    except Exception:
        log.exception("turn info failed (admin log only)")
    session.pop("_turn_summary", None)
    log.info("turn sid=%s rid=%s intents=%s decision=%s sources=%s", turn["session_id"],
             turn["request_id"], list(u.intents), d.kind, source_ids)
    return {"reply": reply, "source_ids": source_ids}


UNKNOWN_FALLBACK = ("Əməliyyatın nəticəsini hazırda təsdiqləyə bilmədim. Yeni ödəniş etmirəm. "
                    "Zəhmət olmasa bir az sonra yenidən yazın, balansınızı yoxlayacağam; problem qalarsa, "
                    "*1111 nömrəsinə zəng edin və ya onlayn dəstəyə müraciət edin.")


def safe_fallback(turn: dict[str, str], session: dict[str, Any]) -> ChatResult:
    """Reply used when handle_turn fails or times out.

    If an activation was in flight (engine.flow.execute sets session["uncertain_quote"] before
    calling /activate), we must not say "no payment was made": the outcome is unknown and the
    next turn reads last_receipt first (engine.flow.reconcile_uncertain).
    """
    if isinstance(session, dict) and session.get("uncertain_quote"):
        return {"reply": UNKNOWN_FALLBACK, "source_ids": ["HP-07", "SUP-01"]}
    return {"reply": FALLBACK_REPLY, "source_ids": []}
