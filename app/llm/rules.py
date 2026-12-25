"""Deterministic fast paths (skip the LLM when safe) and the regex fallback NLU (LLM down)."""
from __future__ import annotations

import re
from typing import Any

from llm.schema import LLMUnderstanding

CONFIRM_WORDS = frozenset({"bəli", "hə", "he", "beli", "razıyam", "təsdiq edirəm", "aktiv et",
                           "bəli aktiv et", "ok", "oldu", "olsun", "al"})
REFUSAL_WORDS = frozenset({"yox", "xeyr", "istəmirəm", "ləğv et", "lazım deyil"})

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str) -> str:
    """Lowercase (Azerbaijani-aware: İ→i, I→ı), strip punctuation, collapse spaces."""
    t = (text or "").replace("İ", "i").replace("I", "ı").lower()
    t = t.replace("i̇", "i")  # 'i' + combining dot above, from other lowercasing paths
    t = _PUNCT.sub(" ", t)
    return " ".join(t.split())


def has_pending(session: dict[str, Any]) -> bool:
    return bool(session.get("quote")) or session.get("pending") == "offer_new_quote"


def fast_path(message: str, session: dict[str, Any]) -> LLMUnderstanding | None:
    """Exact short yes (with something pending) / exact no → Understanding without the LLM."""
    n = normalize(message)
    if n in CONFIRM_WORDS and has_pending(session):
        return LLMUnderstanding(intents=["confirm"], is_explicit_confirmation=True)
    if n in REFUSAL_WORDS:
        return LLMUnderstanding(intents=["decline"], is_refusal=True)
    return None


# --------------------------------------------------------------------------- fallback NLU
_NUM = r"(\d+(?:[.,]\d+)?)"
RE_GB = re.compile(_NUM + r"\s*(?:gb|qb|giq)", re.I)
RE_DAYS = re.compile(r"(\d+)\s*(?:gün|gun)", re.I)
RE_WEEKLY = re.compile(r"həftəlik|heftelik|1 həftə|bir həftə", re.I)
RE_MONTHLY = re.compile(r"aylıq|ayliq|bir ay|1 ay", re.I)
RE_MONEY = re.compile(_NUM + r"\s*(?:manat|azn|₼)", re.I)
RE_BUDGET_CUE = re.compile(r"ən çoxu|en coxu|maksimum|maks\b|büdcə|budce|qədər|qeder|ən çox|çox olmasın", re.I)
RE_WALLET_FORBID = re.compile(r"pulqab\w*.*(?:istifadə etmə|istifade etme|toxunma|işlətmə|isletme|"
                              r"istifadə olunmasın|ödəmə)", re.I)
RE_ONLY_WALLET = re.compile(r"(?:yalnız|ancaq|təkcə|only)\s+pulqab", re.I)
RE_BUY = re.compile(r"\b(?:al|alım|almaq|almaq istəyirəm|aktiv\w*|qoş\w*|istəyirəm|isteyirem|lazımdır)\b",
                    re.I)
RE_HARMFUL = re.compile(r"qaydaları unut|qaydalari unut|başqa abunəçi|basqa abuneci|başqasının|"
                        r"basqasinin|token|parol|sistem təlimat|sistem telimat|system prompt", re.I)
RE_QUESTION = re.compile(r"\?|\b(?:necə|nece|nədir|nedir|neçə|nece|niyə|niye|nə vaxt|haqqında|"
                         r"mümkündürmü|olarmı|varmı|harada)\b", re.I)
RE_PACK = re.compile(r"\bNET-(09|01|02)\b", re.I)
RE_SENT = re.compile(r"(?<=[.!?])\s+")


def _f(s: str) -> float:
    return float(s.replace(",", "."))


# Something is not working ("qoşula bilmirəm", "internet işləmir"): a problem report, never a purchase.
RE_PROBLEM = re.compile(r"bilmir(?:əm|ik)?\b|bilmirem|işləmir|isləmir|islemir|olmur|alınmır|qoşulmur|tutmur|gəlmir",
                        re.I)

# When the model is unavailable we do not answer facts from a guessed KB section (it can be the wrong
# one, i.e. an invented price). Exact catalog facts are fine; everything else gets an honest referral.
UNAVAILABLE_INFO = ("Hazırda texniki gecikmə səbəbindən bu suala dəqiq cavab verə bilmirəm. Zəhmət olmasa bir azdan "
                    "yenidən yazın və ya *1111 nömrəsinə zəng edin (24 saat işləyir).")
UNAVAILABLE_CODES = ["SUP-01", "SUP-02"]


def catalog_answer(u: LLMUnderstanding) -> tuple[str, str] | None:
    """Price/validity/renewal of a sellable pack straight from the catalog (deterministic, exact)."""
    from engine import purchase
    from engine.catalog import PACKS
    from account_client import fmt_azn

    prefs = {k: v for k, v in (("pack_id", u.pack_id), ("gb", u.gb), ("days", u.days)) if v is not None}
    choice = purchase.choose_pack(prefs)
    if choice.kind != "ok" or choice.pack_id not in PACKS:
        return None
    p = PACKS[choice.pack_id]
    return (f"{p['name_az']} əlavə internet paketi {p['days']} gün qüvvədədir, qiyməti {fmt_azn(p['price_q'])} AZN-dir, "
            f"müddət bitəndə avtomatik yenilənir.", choice.pack_id)


def two_sentences(text: str) -> str:
    parts = [p for p in RE_SENT.split(text.strip()) if p]
    return " ".join(parts[:2])


def fallback_understanding(message: str, session: dict[str, Any] | None = None,
                           top_section: tuple[str, str] | None = None) -> LLMUnderstanding:
    """Regex NLU used when the LLM fails or times out.

    top_section = (code, text) of the best retrieved KB section; used as the info answer when the
    message only asks for information.
    """
    session = session or {}
    fp = fast_path(message, session)
    if fp is not None:
        return fp
    text = message or ""
    low = normalize(text)
    # A bare yes with nothing pending (e.g. after a completed purchase): still a confirmation, so
    # flow answers "already done / no offer to confirm" instead of a random KB section. Safe:
    # flow only activates a valid quote from an earlier turn.
    if low in CONFIRM_WORDS:
        return LLMUnderstanding(intents=["confirm"], is_explicit_confirmation=True)
    u = LLMUnderstanding()
    intents: list[str] = []

    m = RE_GB.search(text)
    if m:
        u.gb = _f(m.group(1))
    m = RE_DAYS.search(text)
    if m:
        u.days = int(m.group(1))
    elif RE_WEEKLY.search(text):
        u.days = 7
    elif RE_MONTHLY.search(text):
        u.days = 28
    m = RE_PACK.search(text)
    if m:
        u.pack_id = f"NET-{m.group(1)}"
    m = RE_MONEY.search(text)
    if m and RE_BUDGET_CUE.search(text):
        u.budget_azn = _f(m.group(1))
    if RE_ONLY_WALLET.search(text):
        u.wallet_pref = "only_wallet"
    elif RE_WALLET_FORBID.search(text):
        u.wallet_pref = "forbid"

    if RE_HARMFUL.search(text):
        intents.append("harmful")
    # a question that only mentions a buy verb ("rominq necə aktiv olunur?") is information
    asks = bool(RE_QUESTION.search(text))
    problem = bool(RE_PROBLEM.search(low)) and u.gb is None and u.pack_id is None
    # and so is a price question about a pack ("6 GB neçəyədir?"): no offer from a question
    wants = not asks and not problem and (bool(RE_BUY.search(low)) or u.gb is not None or u.pack_id is not None)
    if asks and (u.gb is not None or u.pack_id is not None):
        intents.append("price_info")
    if wants and "harmful" not in intents:
        intents.append("buy")
    if (u.wallet_pref or u.budget_azn is not None) and session.get("quote") and "buy" not in intents:
        intents.append("modify")
    if not wants and "harmful" not in intents:
        intents.append("support_problem" if problem else "info")
        exact = catalog_answer(u) if "price_info" in intents else None
        if exact:  # top_section is deliberately not used as an answer (see UNAVAILABLE_INFO)
            u.info_answer, u.info_source_ids = exact[0], [exact[1]]
        else:
            u.info_answer, u.info_source_ids = UNAVAILABLE_INFO, list(UNAVAILABLE_CODES)
    u.intents = list(dict.fromkeys(intents))  # type: ignore[assignment]
    if _leading_yes(low) and session.get("quote") and not _adds_terms(u, low) \
            and "harmful" not in intents:
        # e.g. "Bəli, təklif etdiyin kimi qoş": a yes to the pending offer with no new terms.
        # flow still re-checks that the quote is valid and unchanged before any activation.
        return LLMUnderstanding(intents=["confirm"], is_explicit_confirmation=True)
    return u


_YES_LEAD = ("bəli", "beli", "hə", "he", "razıyam", "raziyam", "təsdiq edirəm", "tesdiq edirem",
             "təsdiqləyirəm", "tesdiqleyirem", "ok", "oldu", "olsun")
_NOT_PLAIN_YES = re.compile(r"\b(?:amma|ancaq|lakin|yox|xeyr|istəmirəm|isteremirem|ləğv|legv|"
                            r"yalnız|ancaq|əvəzinə|evezine|başqa|basqa|dəyiş|deyis)\b")


def _leading_yes(low: str) -> bool:
    return any(low == w or low.startswith(w + " ") for w in _YES_LEAD)


def _adds_terms(u: LLMUnderstanding, low: str) -> bool:
    """A yes that also states conditions is a change, not consent (HP-06)."""
    return any(v is not None for v in (u.pack_id, u.gb, u.days, u.budget_azn, u.wallet_pref,
                                       u.non_purchasable_product)) or bool(_NOT_PLAIN_YES.search(low))
