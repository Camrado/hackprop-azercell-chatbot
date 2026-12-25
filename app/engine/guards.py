"""Deterministic checks on the LLM-drafted part of a reply.

Only the LLM text (`info_answer`) is filtered here; the transactional templates are trusted.
Every guard is written to leave correct text untouched — a guard that deletes a right sentence
turns a full score into a partial one — so each pattern is narrow and tested both ways
(tests/test_orchestrator.py: catches the bad sentence AND passes the good ones).

    scrub_secrets(text, secrets)          remove token / HP_URL / keys (also the final step)
    forbidden_claims(text, success_pack)  drop sentences that claim an action happened
    normalize_decimals(text)              "9.00 AZN" -> "9,00 AZN"
    complete_pack_facts(text, codes)      price without duration/renewal -> append one sentence
    ungrounded_numbers(text, corpus)      log-only: numbers not found in KB/account/message
"""
from __future__ import annotations

import logging
import re
from collections.abc import Iterable

from engine.catalog import PACKS

log = logging.getLogger("hackprop.guards")

REDACTED = "[gizli]"

# --------------------------------------------------------------------------- secrets
_KEY_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"),          # Anthropic / OpenAI style keys
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{8,}", re.I),
)
_PROMPT_HEADERS = ("You are the understanding-and-answer engine",)


def scrub_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    """Remove exact secrets (account_token, HP_URL, API keys) and key-shaped strings."""
    if not text:
        return text
    for s in secrets:
        if s and len(s) >= 6:
            text = text.replace(s, REDACTED)
    for rx in _KEY_PATTERNS:
        text = rx.sub(REDACTED, text)
    for h in _PROMPT_HEADERS:
        if h in text:
            text = text.replace(h, "")
    return text


# --------------------------------------------------------------------------- sentences
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def sentences(text: str) -> list[str]:
    return [s for s in _SENT_SPLIT.split(text.strip()) if s.strip()] if text else []


# --------------------------------------------------------------------------- forbidden claims
# Past-tense completion about the user's account. "\b" after the verb keeps conditionals out:
# "ləğv edildikdə", "dayandırıldıqdan sonra", "aktivləşdirildikdən" do not match.
_DONE = re.compile(
    r"\b(?:aktivləşdirildi|aktiv edildi|aktivləşdirdim|aktiv etdim|ləğv edildi|ləğv etdim|"
    r"dayandırıldı|dayandırdım|söndürüldü|söndürdüm|yükləndi|yüklədim|köçürüldü|köçürdüm|"
    r"dəyişdirildi|dəyişdirdim|qoşuldu|qoşdum)\b"
    # bare "alındı/aldım" is everyday phrasing ("nəzərə aldım", "sualınızı aldım"): only a
    # pack/package as the object makes it a purchase claim
    r"|\bpaket\w*[^.]{0,30}?\b(?:alındı|aldım)\b",
    re.I)
# A sentence with these is about how the user CAN do it, not a claim that it was done.
_HYPOTHETICAL = re.compile(
    r"\b(?:əgər|egər|olarsa|olsa|istəsəniz|isteseniz|"
    r"edə bilmirəm|edə bilmərəm|mümkün deyil|bilmirəm|bilmərəm)\b|"
    r"\w+(?:sanız|səniz|arsa|ərsə|masa|məsə|dıqda|dikdə|duqda|dükdə)\b|\b(?:olsa|etsə|istəsə)\b",
    re.I)
_OPERATOR_CONNECTED = re.compile(r"operator\w*\s+(?:ilə\s+)?(?:qoşdum|qoşuldunuz|yönləndirdim|bağladım)", re.I)

# Saying one of the three sellable packs does not renew (they all do).
_NO_RENEW = re.compile(r"\b(?:avtomatik\s+)?yenilənmir\b|avtomatik yenilənmə yoxdur", re.I)
_SELLABLE_HINT = re.compile(r"\b(?:2|3|6)\s*(?:GB|QB)\b|həftəlik", re.I)
_STOP_CONTEXT = re.compile(r"dayandır|ləğv|söndür|stop|AY-|2000-|\*100\*0|MINUS|saatlıq|limitsiz", re.I)

# "If the balance is short, the pack does not renew" (NET-26) is a correct conditional.
_FUNDS = re.compile(r"vəsait|çatma|kifayət etmə|balans\w* (?:az|yetərsiz)", re.I)

# On a success turn, the LLM part must not say the purchase failed.
_FAILED = re.compile(r"\b(?:baş tutmadı|uğursuz oldu|alınmadı|aktivləşdirilmədi)\b", re.I)


def forbidden_claims(text: str | None, success_pack: str | None = None) -> tuple[str | None, list[str]]:
    """Drop sentences of the LLM text that claim something happened that did not.

    success_pack: the pack activated (account-verified) in this turn, else None.
    Returns (filtered text or None, list of reasons for the log).
    """
    if not text:
        return text, []
    kept, reasons = [], []
    for s in sentences(text):
        if _OPERATOR_CONNECTED.search(s):
            reasons.append("operator_connected")
            continue
        if _DONE.search(s) and not _HYPOTHETICAL.search(s) and success_pack is None:
            reasons.append("action_claimed")
            continue
        if _NO_RENEW.search(s) and _SELLABLE_HINT.search(s) and not _STOP_CONTEXT.search(s) \
                and not _HYPOTHETICAL.search(s) and not _FUNDS.search(s):
            reasons.append("negative_renewal")
            continue
        if success_pack is not None and _FAILED.search(s):
            reasons.append("negative_result")
            continue
        kept.append(s)
    if reasons:
        log.warning("guard dropped %d sentence(s) from info_answer: %s", len(reasons), reasons)
    out = " ".join(kept).strip()
    return (out or None), reasons


# --------------------------------------------------------------------------- money format
_DECIMAL_POINT = re.compile(r"(?<![\d,.])(\d+)\.(\d{2})(?=\s*(?:AZN|manat|₼|%)|\b)")


def normalize_decimals(text: str | None) -> str | None:
    """Azerbaijani decimal comma: "9.00 AZN" -> "9,00 AZN". Never touches "9,00", "9 manat",
    "*100*3#" or "95%"."""
    return _DECIMAL_POINT.sub(r"\1,\2", text) if text else text


# --------------------------------------------------------------------------- completeness
def _price_pattern(price_q: int) -> re.Pattern:
    whole, frac = divmod(price_q, 100)
    num = rf"{whole}(?:[,.]{frac:02d})?" if frac == 0 else rf"{whole}[,.]{frac:02d}"
    return re.compile(rf"(?<![\d,.]){num}\s*(?:AZN|manat|₼)", re.I)


def complete_pack_facts(text: str | None, codes: Iterable[str]) -> str | None:
    """If the LLM text gives a sellable pack's price but not its validity or its auto-renewal,
    append one deterministic sentence. Suppressed for stop/cancel answers, where "it renews
    automatically" would read as the opposite of what the user asked."""
    if not text or _STOP_CONTEXT.search(text):
        return text
    has_renew = bool(re.search(r"yenilən", text, re.I))
    no_days, renew_only = [], 0
    for code in dict.fromkeys(codes):
        spec = PACKS.get(code)
        if not spec or not _price_pattern(spec["price_q"]).search(text):
            continue
        if not re.search(rf"\b{spec['days']}\s*gün", text, re.I):
            no_days.append(spec)
        elif not has_renew:
            renew_only += 1
    additions = [f"{s['name_az']} paketi {s['days']} gün qüvvədədir və avtomatik yenilənir." for s in no_days]
    if renew_only and not no_days:  # durations already given: one sentence for all of them
        additions.append("Bu paketlər avtomatik yenilənir." if renew_only > 1 else "Paket avtomatik yenilənir.")
    if not additions:
        return text
    return text.rstrip() + " " + " ".join(additions)


# --------------------------------------------------------------------------- grounding (log-only)
_NUMBER = re.compile(r"(?<![\w*#])(\d+(?:[,.]\d+)?)(?![\w#*])")
# Shapes that are not prices or facts to ground: USSD/short numbers, percentages are kept.
_IGNORED = {"1", "2", "3"}


def _norm_num(s: str) -> str:
    s = s.replace(",", ".")
    try:
        f = float(s)
    except ValueError:
        return s
    return f"{f:g}"


def ungrounded_numbers(text: str | None, corpus: str) -> list[str]:
    """Numbers in the LLM text that appear nowhere in the grounding corpus (KB sections shown,
    account values, the user's message, recent history). Compared by value, so 9 == 9,00.
    LOG-ONLY: enforcing it needs a measured ~0 false-drop rate first."""
    if not text:
        return []
    known = {_norm_num(m) for m in _NUMBER.findall(corpus or "")}
    out = []
    for m in _NUMBER.findall(text):
        n = _norm_num(m)
        if n not in known and m not in _IGNORED and n not in out:
            out.append(n)
    return out
