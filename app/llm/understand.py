"""understand(message, session, account) -> Understanding: fast path, else one LLM call, else
regex fallback. Never raises; never sends the account_token or HP_URL to the model."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from account_client import Account
from config import settings
from llm import prompts, rules
from llm.schema import LLMUnderstanding

log = logging.getLogger("hackprop.llm")


@dataclass
class UnderstandMeta:
    source: str = "llm"              # fast_path | llm | fallback
    model: str | None = None
    latency_ms: float = 0.0
    usage: dict[str, Any] = field(default_factory=dict)
    kb_mode: str | None = None
    kb_codes: tuple[str, ...] = ()
    error: str | None = None


# The last understand() call's meta in this task (admin panel diagnostics). A ContextVar so
# callers keep using understand() (tests monkeypatch it) without changing its return value.
LAST_META: ContextVar["UnderstandMeta | None"] = ContextVar("LAST_META", default=None)


def _history_hint(session: dict[str, Any], n: int = 2) -> str:
    items = [h for h in (session.get("history") or []) if isinstance(h, dict)][-n:]
    return " ".join(str(h.get("user", "")) for h in items).strip()


_CLAUSE_SPLIT = re.compile(r"[?!.;]+|,\s*(?:bir də|həm də|və|amma|ancaq)\b|\s(?:bir də|həm də)\s", re.I)
CLAUSE_K = 3


def split_clauses(message: str) -> list[str]:
    """Parts of a mixed message ("3 GB istəyirəm, bir də rominqi necə aktivləşdirim?")."""
    parts = [" ".join(p.split()) for p in _CLAUSE_SPLIT.split(message or "")]
    return [p for p in parts if len(p.split()) >= 2]


def _kb_for_turn(message: str, session: dict[str, Any], account: Account | None):
    """kb_context for the whole message; for a mixed message, each clause's top sections are added
    too, so the second question is not crowded out by the first (retrieval ranks the whole text)."""
    from dataclasses import replace

    from kb.index import retrieve
    from kb.render import kb_context, render_sections

    ctx = kb_context(message, history_hint=_history_hint(session),
                     tariff_code=account.tariff if account and account.tariff else None)
    clauses = split_clauses(message)
    if len(clauses) < 2:
        return ctx
    have = set(ctx.codes)
    extra = []
    for clause in clauses:
        for d in retrieve(clause, k=CLAUSE_K, pinned=False):
            code = d.metadata["source_id"]
            if code not in have:
                have.add(code)
                extra.append(d)
    if not extra:
        return ctx
    text = ctx.text + "\n" + render_sections(extra)
    codes = ctx.codes + tuple(d.metadata["source_id"] for d in extra)
    return replace(ctx, text=text, codes=codes)


TRANSACTIONAL = frozenset({"buy", "confirm", "decline", "modify"})
_CODE = r"\b[A-Z]{2,5}-\d{2}\b"
_PAREN = re.compile(r"\s*\(([^()]*)\)")
_ONLY_CODES = re.compile(r"^[\s,;/və]*(?:" + _CODE + r"[\s,;/və]*)+$")


def clean_answer(text: str | None) -> str | None:
    """Drop KB codes the model wrote into the user-facing text (they belong in source_ids):
    "(DM-04)" -> "", "(Operator, SUP-01)" -> "(Operator)". Bare codes in a sentence are left
    alone (removing them could break the grammar); the prompt forbids them."""
    if not text:
        return text

    def fix(m: re.Match) -> str:
        inner = m.group(1)
        if _ONLY_CODES.match(inner):
            return ""
        if re.search(_CODE, inner):
            kept = [p.strip() for p in re.split(r"[,;]", inner) if p.strip() and not re.fullmatch(_CODE, p.strip())]
            return f" ({', '.join(kept)})" if kept else ""
        return m.group(0)

    out = _PAREN.sub(fix, text)
    out = re.sub(r"\s+([.,;!?])", r"\1", out)
    return " ".join(out.split()) or None


def _usage(raw: Any) -> dict[str, Any]:
    um = getattr(raw, "usage_metadata", None) or {}
    out: dict[str, Any] = {k: um.get(k) for k in ("input_tokens", "output_tokens") if k in um}
    details = um.get("input_token_details") or {}
    for k in ("cache_read", "cache_creation"):
        if details.get(k):
            out[k] = details[k]
    model = (getattr(raw, "response_metadata", None) or {}).get("model_name") or \
        (getattr(raw, "response_metadata", None) or {}).get("model")
    if model:
        out["model"] = model
    return out


def _secrets(redact: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(s for s in (*redact, settings.HP_URL, settings.ANTHROPIC_API_KEY,
                             settings.OPENAI_API_KEY) if s)


def _fallback(message: str, session: dict[str, Any], ctx: Any) -> LLMUnderstanding:
    top = None
    try:
        if ctx is not None and ctx.retrieved:
            from kb.loader import docs_by_code
            d = docs_by_code().get(ctx.retrieved[0])
            if d is not None:
                top = (ctx.retrieved[0], d.metadata["text"])
    except Exception:
        top = None
    return rules.fallback_understanding(message, session, top_section=top)


async def understand_with_meta(message: str, session: dict[str, Any], account: Account | None,
                               *, redact: tuple[str, ...] = (), profile: str | None = None,
                               chain: Any = None) -> tuple[LLMUnderstanding, UnderstandMeta]:
    """profile: run a named profile instead of the live one (scripts/llm_check.py --profile).
    chain: inject a runnable (tests)."""
    started = time.monotonic()
    fp = rules.fast_path(message, session)
    if fp is not None:
        return fp, UnderstandMeta(source="fast_path")

    meta = UnderstandMeta()
    ctx = None
    try:
        ctx = await asyncio.to_thread(_kb_for_turn, message, session, account)
        meta.kb_mode, meta.kb_codes = ctx.mode, ctx.codes
        if ctx.mode == "full":
            from kb.render import render_full_kb
            full = render_full_kb()
            extra = ctx.text[len(full):].strip() if ctx.text.startswith(full) else ""
            msgs = prompts.build_messages(message, session, account, "full", extra, full_kb_text=full,
                                          history_turns=settings.LLM_HISTORY_TURNS,
                                          secrets=_secrets(redact))
        else:
            msgs = prompts.build_messages(message, session, account, "hybrid", ctx.text,
                                          history_turns=settings.LLM_HISTORY_TURNS,
                                          secrets=_secrets(redact))
        if chain is None:
            from llm.model import get_chain
            chain = get_chain(profile)
        res = await asyncio.wait_for(chain.ainvoke(msgs), settings.LLM_TIMEOUT_S)
        raw = res.get("raw") if isinstance(res, dict) else None
        parsed = res.get("parsed") if isinstance(res, dict) else res
        meta.usage = _usage(raw)
        meta.model = meta.usage.pop("model", None)
        if not isinstance(parsed, LLMUnderstanding):
            err = res.get("parsing_error") if isinstance(res, dict) else None
            raise ValueError(f"unparsable model output: {type(err).__name__ if err else 'empty'}")
        from kb.validate import validate_codes
        parsed.info_source_ids = validate_codes(parsed.info_source_ids, allowed=ctx.codes)
        if set(parsed.intents) <= TRANSACTIONAL:  # nothing informational to answer
            parsed.info_answer, parsed.info_source_ids = None, []
        parsed.info_answer = clean_answer(parsed.info_answer)
        if parsed.info_answer is not None and not parsed.info_answer.strip():
            parsed.info_answer = None
        u = parsed
    except Exception as e:  # timeout, API error, bad JSON, KB failure → regex fallback
        meta.source = "fallback"
        meta.error = f"{type(e).__name__}: {str(e)[:160]}"
        for s in _secrets(redact):  # error text must not carry secrets into logs either
            meta.error = meta.error.replace(s, prompts.REDACTED)
        log.warning("LLM understand failed (%s); using regex fallback", meta.error)
        u = _fallback(message, session, ctx)
    meta.latency_ms = (time.monotonic() - started) * 1000
    if meta.source == "llm":
        log.info("llm understand %.0f ms model=%s usage=%s intents=%s codes=%s", meta.latency_ms,
                 meta.model, meta.usage, u.intents, u.info_source_ids)
    return u, meta


async def understand(message: str, session: dict[str, Any], account: Account | None,
                     *, redact: tuple[str, ...] = ()) -> LLMUnderstanding:
    """Entry point used by engine.handle_turn. Pass the turn's account_token in `redact` (it is never rendered, but a
    user could paste it into the message)."""
    u, meta = await understand_with_meta(message, session, account, redact=redact)
    LAST_META.set(meta)
    return u
