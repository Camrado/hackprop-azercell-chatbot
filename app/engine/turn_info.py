"""Per-turn facts for the admin panel. Pure: reads the turn's understanding/decision,
never changes them. The dict goes to session["_turn_info"]; chat_api pops it before the session is
saved and writes it to the turn_log table."""
from __future__ import annotations

from typing import Any

PURCHASE_RESULT = {
    "success": "success", "success_late": "success",
    "rejected": "rejected", "unknown": "unknown",
    "not_charged": "not_charged", "not_charged_late": "not_charged",
    "refused": "refused",
}


def build_turn_info(u: Any, d: Any, meta: Any, session: dict[str, Any], activated_quote: dict | None,
                    uncertain_before: dict | None, summary: str | None) -> dict[str, Any]:
    info: dict[str, Any] = {
        "intents": [str(i) for i in (getattr(u, "intents", None) or [])],
        "decision": d.kind,
        "rude": bool(getattr(u, "is_rude", False)),
        "escalated": bool(summary),
        "support_summary": summary,
    }
    if meta is not None:
        usage = dict(getattr(meta, "usage", None) or {})
        info.update(understand_source=meta.source, model=meta.model, llm_ms=int(meta.latency_ms or 0),
                    input_tokens=int(usage.get("input_tokens") or 0),
                    output_tokens=int(usage.get("output_tokens") or 0),
                    cache_read_tokens=int(usage.get("cache_read") or 0),
                    cache_write_tokens=int(usage.get("cache_creation") or 0),
                    error=meta.error)
    else:  # understand() was replaced (tests) or not reached
        info["understand_source"] = "unknown"

    quote = None
    result = None
    if activated_quote:  # this turn called /activate
        quote = activated_quote
        result = PURCHASE_RESULT.get(d.kind)
        if result is None:  # ineligible after a service refusal (line_blocked, ...)
            result = "refused"
        if result == "success" and (d.data or {}).get("recovered"):
            result = "lost_recovered"
    elif uncertain_before and not session.get("uncertain_quote"):  # an earlier unknown outcome resolved now
        receipt = session.get("last_receipt") or {}
        if receipt.get("quote_request_id") == uncertain_before.get("quote_rid"):
            quote, result = uncertain_before, "lost_recovered"
        else:
            quote, result = uncertain_before, "not_charged"
    elif d.quote:  # an offer made this turn
        quote = d.quote
    if quote:
        info.update(pack_id=quote.get("pack_id"), price_q=quote.get("price_q"),
                    mobile_q=quote.get("mobile_q"), wallet_q=quote.get("wallet_q"),
                    quote_request_id=quote.get("quote_rid"))
    info["purchase_result"] = result
    info["harmful"] = bool(u.has("harmful")) if hasattr(u, "has") else False
    return info
