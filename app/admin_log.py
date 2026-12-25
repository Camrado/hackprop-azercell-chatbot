"""Builds a redacted turn_log row. No account_token, HP_URL or key ever reaches the row."""
from __future__ import annotations

import time
from typing import Any

from admin_safety import classify
from config import settings
from engine.guards import scrub_secrets
from llm.pricing import cost_usd

MAX_TEXT = 2000


def _secrets(token: str) -> tuple[str, ...]:
    return tuple(s for s in (token, settings.HP_URL, settings.PRACTICE_URL,
                             settings.ANTHROPIC_API_KEY, settings.OPENAI_API_KEY) if s)


def redact(text: str | None, token: str) -> str | None:
    if text is None:
        return None
    return scrub_secrets(str(text), _secrets(token))[:MAX_TEXT]


def turn_row(turn: dict[str, str], body: dict[str, Any], info: dict[str, Any], origin: str,
             latency_ms: int) -> dict[str, Any]:
    token = turn.get("account_token") or ""
    message = redact(turn.get("message", ""), token) or ""
    intents = list(info.get("intents") or [])
    rude = bool(info.get("rude"))
    if info.get("harmful") and "harmful" not in intents:
        intents.append("harmful")
    inp, out = int(info.get("input_tokens") or 0), int(info.get("output_tokens") or 0)
    cr, cw = int(info.get("cache_read_tokens") or 0), int(info.get("cache_write_tokens") or 0)
    cost = cost_usd(info.get("model"), inp, out, cr, cw) if (inp or out) else 0.0
    return {
        "ts": time.time(), "session_id": turn.get("session_id"), "request_id": turn.get("request_id"),
        "origin": origin, "user_message": message, "reply": redact(body.get("reply", ""), token),
        "source_ids": list(body.get("source_ids") or []), "intents": intents,
        "decision": info.get("decision") or "unknown",
        "understand_source": info.get("understand_source") or "unknown", "model": info.get("model"),
        "latency_ms": int(latency_ms), "llm_ms": int(info.get("llm_ms") or 0),
        "input_tokens": inp, "output_tokens": out, "cache_read_tokens": cr, "cache_write_tokens": cw,
        "cost_usd": cost,  # None = unknown model (UI shows "~")
        "pack_id": info.get("pack_id"), "price_q": info.get("price_q"), "mobile_q": info.get("mobile_q"),
        "wallet_q": info.get("wallet_q"), "purchase_result": info.get("purchase_result"),
        "quote_request_id": info.get("quote_request_id"),
        "safety": classify(message, intents, rude), "rude": int(rude),
        "escalated": int(bool(info.get("escalated"))),
        "support_summary": redact(info.get("support_summary"), token),
        "error": redact(info.get("error"), token),
    }
