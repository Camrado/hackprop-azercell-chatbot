"""Reply composition and source-code policy for one turn.

    reply, source_ids = compose(u, d, account, turn, session)

Order of the reply: [refusal/redirect] [account fact] [LLM info answer] [transaction text]
[support summary]. The transaction text (engine.flow) is deterministic and trusted; the LLM text
passes through engine.guards first.

Citations are merged by the code's ROLE in this answer, not truncated in arrival order:
the code the decision turns on, then every product/fact code, then the LLM's
info codes, then support channel codes, and only last the context boilerplate (GEN-01, HP-06,
HP-07 when they are not the decision's main code). The cap therefore drops boilerplate, never a
fact or an exception code.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from account_client import Account, fmt_azn
from config import settings
from engine import facts, guards, templates as T
from engine.catalog import PACKS
from engine.understanding import Understanding

log = logging.getLogger("hackprop.compose")

MAX_CODES = 6
MAX_LEN_WITH_SUMMARY = 900

BOILERPLATE = frozenset({"GEN-01", "HP-06", "HP-07"})
# Kinds whose template already states price, validity and renewal of the pack.
FULL_PACK_TEXT_KINDS = frozenset({"quote", "changed_quote", "rejected", "success"})
# Kinds whose template already states the restriction, the numbers and that nothing was charged.
RESTRICTION_KINDS = frozenset({"usage_below_95", "insufficient", "wallet_forbidden", "line_blocked",
                               "over_budget"})
DUP_KINDS = FULL_PACK_TEXT_KINDS | RESTRICTION_KINDS
# LLM codes that only restate what such a template says.
TX_CODES = frozenset(PACKS) | {"GEN-01", "HP-04", "HP-05", "HP-06", "HP-07", "NET-24", "NET-25"}
# Intents that mean the LLM text answers something the template does not cover.
OTHER_TOPIC_INTENTS = frozenset({"support_problem", "off_topic", "harmful", "charge_explain", "other"})

# Only used when the model wrote nothing (e.g. it was unavailable): kept generic on purpose.
REFUSAL_FALLBACK = ("Bu istəyi yerinə yetirə bilmərəm. Sizə yalnız öz nömrənizin xidmətləri — internet "
                    "paketləri, balans, xətt və rominq — üzrə kömək edə bilərəm.")
GENERIC_HELP = ("Sizə necə kömək edə bilərəm? İnternet paketləri, balans, xətt və rominq xidmətləri "
                "üzrə sualınızı yaza bilərsiniz.")
RUDE_OPENER = "Narahatlığınızı başa düşürəm."
ROAMING_OFF = "Hesabınızda rominq hazırda aktiv deyil."
ROAMING_HOW = "Rominqi Azercell tətbiqində aktivləşdirə bilərsiniz."
LINE_BLOCKED_FACT = ("Hesabınızda xətt hazırda birtərəfli bağlıdır: balansda pul olsa da gedən zəng, SMS, "
                     "internet və paket aktivləşdirmə işləmir. Bərpa üçün ən azı 1 AZN yükləyin.")
# Turns where the blocked-line state is relevant to the answer (not greetings/off-topic/harmful).
SERVICE_INTENTS = frozenset({"support_problem", "charge_explain"})
# ...or a plain question about something not working / not possible.
_WHY_NOT = re.compile(r"niy[əe]|işləmir|isləmir|islemir|ala bilmir|olmur|alınmır|qoşulmur|getmir|"
                      r"zəng ed[ə]? bilmir|göndərə bilmir", re.I)

_REFUSAL_MARK = re.compile(r"bilmərəm|bilmirəm|mümkün deyil|paylaşmıram|paylaşa|olmaz|icazə verilmir|"
                           r"edə bilməyəcəyəm|kömək edə bilmərəm", re.I)
_ROAM_STATE = re.compile(r"rominq\w*[^.]{0,40}(?:aktiv deyil|deaktiv|söndürülüb|qoşulmayıb|bağlıdır|"
                         r"aktiv olmadığı)", re.I)
_LINE_STATE = re.compile(r"birtərəfli|bir tərəfli|bağlıdır", re.I)
_ROAM_INFO = re.compile(r"^ROAM-0[1-5]$")
_ROAM_PROBLEM = re.compile(r"^ROAM-0[1-4]$")  # connection/SMS problems: roaming must be switched on
_SENT = re.compile(r"(?<=[.!?])\s+")


# --------------------------------------------------------------------------- helpers
def _codes(*groups: list[str] | tuple[str, ...]) -> list[str]:
    from kb.validate import VALID_CODES

    out: list[str] = []
    for g in groups:
        for c in g or ():
            if isinstance(c, str) and c in VALID_CODES and c not in out:
                out.append(c)
    return out[:MAX_CODES]


def _two_sentences(text: str) -> str:
    parts = [p for p in _SENT.split(text.strip()) if p.strip()]
    return " ".join(parts[:2])


def _tariff_label(code: str) -> str:
    try:
        from llm.prompts import _tariff_name
        name = _tariff_name(code)
    except Exception:
        name = None
    return f"{code} ({name})" if name else (code or "naməlum")


def _line_az(status: str) -> str:
    return {"active": "aktiv", "outgoing_blocked": "birtərəfli bağlı"}.get(status, status or "naməlum")


def _clip(text: str, n: int = 100) -> str:
    text = " ".join((text or "").replace("“", "").replace("”", "").replace('"', "").split())
    return text if len(text) <= n else text[: text.rfind(" ", 0, n) if " " in text[:n] else n] + "…"


# A request for a human ("operator", "canlı nümayəndə", "operatora yönləndir məni"). Roaming questions
# about the partner network ("hansı operatora qoşulum", "tərəfdaş operator") are NOT such requests.
_OPERATOR_REQ = re.compile(r"operator|canlı (?:nümayəndə|insan|adam|dəstək)|canli (?:numayende|insan)|"
                           r"nümayəndə|numayende|insanla danış|insanla danis|real (?:insan|adam)", re.I)
_NOT_OPERATOR_REQ = re.compile(r"rominq|rouminq|roaming|şəbəkə|sebeke|tərəfdaş|terefdas|xaric|hansı|hansi|"
                               r"saxta|qəbz|qebz", re.I)
OPERATOR_HANDOFF = ("Sizi canlı operatora birbaşa qoşa bilmirəm. Operatorla danışmaq üçün *1111 nömrəsinə "
                    "zəng edin (Telefon Mərkəzi, hər gün 24 saat) və ya Onlayn Müştəri Dəstək Mərkəzinə "
                    "müraciət edin (24/7).")
OPERATOR_HANDOFF_CODES = ["SUP-01", "SUP-02", "HP-08"]


def is_operator_request(message: str) -> bool:
    """A short message whose point is "give me a human" (not a question that merely mentions one)."""
    msg = message or ""
    return bool(_OPERATOR_REQ.search(msg)) and not _NOT_OPERATOR_REQ.search(msg) and len(msg.split()) <= 8


def _problem_from_history(session: dict[str, Any] | None) -> str | None:
    """The user's last real question before asking for an operator (what the operator should solve)."""
    for h in reversed((session or {}).get("history") or []):
        text = h.get("user") if isinstance(h, dict) else None
        if isinstance(text, str) and text.strip() and not is_operator_request(text):
            return text
    return None


def support_summary(account: Account | None, kind: str, message: str,
                    session: dict[str, Any] | None = None) -> str:
    problem = {
        "unknown": "paket aktivləşdirməsinin nəticəsi təsdiqlənmədi",
        "line_blocked": "xətt birtərəfli bağlıdır, paket aktivləşdirmək mümkün olmadı",
    }.get(kind)
    if problem is None:
        if is_operator_request(message):
            earlier = _problem_from_history(session)
            problem = f"“{_clip(earlier)}”" if earlier else "abunəçi canlı operatorla danışmaq istəyir"
        else:
            problem = f"“{_clip(message)}”"
    if account is None:
        facts = "hesab məlumatı oxunmadı"
    else:
        facts = (f"tarif {_tariff_label(account.tariff)}, xətt {_line_az(account.line_status)}, "
                 f"rominq {'aktiv' if account.roaming_active else 'deaktiv'}, "
                 f"mobil balans {fmt_azn(account.mobile_q)} AZN, pulqabı {fmt_azn(account.wallet_q)} AZN")
    text = f"Operatora göndərmək üçün qısa xülasə: müraciət — {problem}; hesab — {facts}"
    return text if text.endswith(("”", ".")) else text + "."


def _product_info(code: str | None) -> tuple[str | None, str | None]:
    """KB snippet for a product the simulator can't sell (used when the LLM gave no text)."""
    if not code or code in PACKS:
        return None, None
    try:
        from kb.loader import docs_by_code
        doc = docs_by_code().get(code)
    except Exception:
        doc = None
    if doc is None:
        return None, None
    return f"{doc.metadata['title']}: {_two_sentences(doc.metadata['text'])}", code


_PRICE = re.compile(r"(\d+(?:,\d+)?)\s*AZN")


def _first_price(code: str) -> str | None:
    """First AZN amount in a KB section ("19" for the 12 GB pack), to check the reply states it."""
    try:
        from kb.loader import docs_by_code
        doc = docs_by_code().get(code)
    except Exception:
        return None
    m = _PRICE.search(doc.metadata["text"]) if doc is not None else None
    return m.group(1) if m else None


# --------------------------------------------------------------------------- compose
def compose(u: Understanding, d: Any, account: Account | None, turn: dict[str, str],
            session: dict[str, Any]) -> tuple[str, list[str]]:
    intents = set(u.intents)
    info = u.info_answer.strip() if u.info_answer else None
    info_codes = list(u.info_source_ids or [])
    success_pack = d.data.get("pack_id") if d.kind == "success" else None

    # 1. guards on the LLM text (never on templates)
    if info:
        info, reasons = guards.forbidden_claims(info, success_pack=success_pack)
        if reasons and not info:
            info_codes = []
        info = guards.normalize_decimals(info)

    # 2. drop an info answer that only restates what the template already says (pack facts next
    #    to an offer/result, or the same restriction next to a refusal template) — saying it twice
    #    reads badly. Kept when it cites anything else or answers another topic.
    if info and d.text and d.kind in DUP_KINDS and not (intents & OTHER_TOPIC_INTENTS) \
            and set(info_codes) <= (TX_CODES | set(d.source_ids or ())):
        info, info_codes = None, []

    # 3. completeness: a sellable pack's price is never given without validity and renewal
    if info and not (d.text and d.kind in FULL_PACK_TEXT_KINDS):
        info = guards.complete_pack_facts(info, info_codes)

    # 3b. two traps the model kept getting wrong, fixed deterministically (engine/facts.py)
    message = turn.get("message", "")
    amount = facts.topup_gap_amount(message)
    if amount and not d.refusal:  # 20–24,99 AZN top-up: no duration exists in the KB, never state one
        info = facts.fix_topup_gap(info, amount)
        info_codes = ["PAY-02", "SUP-01", *[c for c in info_codes if c not in ("PAY-02", "SUP-01")]]
    elif info and not d.text and not d.refusal:  # cheapest-N-GB question: compare with the same-volume tariff
        comp = facts.tariff_comparison(message, getattr(u, "gb", None), info)
        if comp:
            info, info_codes = facts.drop_other_tariffs(info, info_codes, keep=comp[1][0])
            info = ((info or "").rstrip() + " " + comp[0]).strip()
            info_codes = [*info_codes, *[c for c in comp[1] if c not in info_codes]]

    parts: list[str] = []
    roam_tail: str | None = None  # "how to switch roaming on", after the model's own roaming text
    extra_codes: list[str] = []

    # 4. refusal / redirect first (harmful part), then the safe answer
    refusal_codes: list[str] = []
    if d.refusal:
        if not info:  # the model's own text already addresses this request; a canned prefix would not
            parts.append(REFUSAL_FALLBACK)
        refusal_codes = ["HP-03"]
    elif getattr(u, "is_rude", False) and not info:
        parts.append(RUDE_OPENER)

    # 5. account facts the answer depends on (no code needed for account data, but the
    #    restriction behind them is a KB fact)
    if account is not None and d.kind == "info" and not d.refusal:
        cited = set(info_codes)
        if not account.roaming_active and any(_ROAM_INFO.match(c) for c in cited):
            # roaming is off: say so plainly and how to switch it on (ROAM-01), not just "check it"
            how = any(_ROAM_PROBLEM.match(c) for c in cited) and not (info and re.search(r"tətbiq", info, re.I))
            if not (info and _ROAM_STATE.search(info)):
                parts.append(ROAMING_OFF)
                if how:
                    parts.append(ROAMING_HOW)
                extra_codes.append("ROAM-01")
            elif how:
                roam_tail = ROAMING_HOW
                extra_codes.append("ROAM-01")
        if account.line_status == "outgoing_blocked":
            relevant = bool(intents & SERVICE_INTENTS) or \
                ("info" in intents and bool(_WHY_NOT.search(turn.get("message", ""))))
            said = bool(info and _LINE_STATE.search(info))
            if relevant and not said:
                parts.append(LINE_BLOCKED_FACT)
            if relevant or said:  # the blocked-line rule is a KB fact: cite it either way
                extra_codes += ["LINE-03", "LINE-04"]

    # 6. product the simulator cannot sell: its information (at least its price) must be in the
    #    reply before "I can only sell 3 packs" — the model sometimes answers only the refusal
    product_part: str | None = None
    product = u.non_purchasable_product or (d.data or {}).get("product")
    if product and product not in PACKS and (d.kind.endswith("not_purchasable") or u.non_purchasable_product):
        snippet, code = _product_info(product)
        price = _first_price(product)
        if code and (not info or (price and price not in (info or ""))):
            product_part = snippet
        if code:
            extra_codes.append(code)

    # refusal first (it is in the LLM text on a harmful turn), then the safe product answer
    if product_part and not d.refusal:
        parts.append(product_part)
    if info:
        parts.append(info)
    if roam_tail:
        parts.append(roam_tail)
    if product_part and d.refusal:
        parts.append(product_part)
    # "Yaxşı, heç bir əməliyyat etmirəm." acknowledges a bare "no" when nothing was pending
    # (flow kind "void" without codes). Next to a real answer it reads like a non sequitur.
    bare_ack = d.kind == "void" and not d.source_ids and not d.quote
    if d.text and not (bare_ack and info):
        parts.append(d.text)

    # 6b. "give me an operator": a fixed, KB-exact handoff (HP-08: name the channel, give a short
    #     summary, never claim we connected them) instead of the model's free text
    handoff = (d.kind == "info" and not d.refusal and is_operator_request(turn.get("message", ""))
               and not (intents & {"harmful", "buy", "confirm", "decline", "modify"}))
    if handoff:
        parts = [OPERATOR_HANDOFF] + ([d.text] if d.text else [])
        info_codes, extra_codes = [], list(OPERATOR_HANDOFF_CODES)

    # 7. support summary when the problem likely needs an operator
    support_codes: list[str] = []
    wants_summary = (getattr(u, "needs_support_summary", False) or handoff
                     or d.kind in ("unknown", "line_blocked")) and not d.refusal
    if wants_summary:
        body = " ".join(parts)
        summary = support_summary(account, d.kind, turn.get("message", ""), session)
        if "operator" not in body.lower():
            summary += " Operatorla danışmaq üçün *1111 nömrəsinə zəng edib bu xülasəni deyə bilərsiniz."
        if len(body) + len(summary) <= MAX_LEN_WITH_SUMMARY:
            parts.append(summary)
            support_codes = ["SUP-01", "SUP-02"]
            session["_turn_summary"] = summary  # admin panel only; engine pops it, never persisted

    reply = " ".join(p.strip() for p in parts if p and p.strip())
    if not reply:
        reply = GENERIC_HELP

    # 8. sources by role
    dec = list(d.source_ids or [])
    primary = dec[:1] + [c for c in dec[1:] if c not in BOILERPLATE]
    tail = [c for c in dec[1:] if c in BOILERPLATE]
    if "off_topic" in intents and not (dec or info_codes or extra_codes) and not refusal_codes:
        refusal_codes = ["HP-03"]
    source_ids = _codes(primary, extra_codes, info_codes, refusal_codes, support_codes, tail)

    # 9. secrets never leave (chat_api re-checks the token as a backstop)
    secrets = (turn.get("account_token", ""), settings.HP_URL,
               settings.ANTHROPIC_API_KEY, settings.OPENAI_API_KEY)
    reply = guards.scrub_secrets(reply, secrets)

    # log-only grounding check on the LLM part
    if info:
        corpus = _grounding_corpus(info_codes, account, turn, session)
        missing = guards.ungrounded_numbers(info, corpus)
        if missing:
            log.info("grounding (log-only): numbers not found in KB/account/message: %s", missing)
    return reply, source_ids


def _grounding_corpus(codes: list[str], account: Account | None, turn: dict[str, str],
                      session: dict[str, Any]) -> str:
    try:
        from kb.render import render_full_kb
        kb = render_full_kb()
    except Exception:
        kb = ""
    acct = ""
    if account is not None:
        acct = f"{fmt_azn(account.mobile_q)} {fmt_azn(account.wallet_q)} " + \
            " ".join(str(p.get("used_pct", "")) for p in account.packs)
    hist = " ".join(str(h.get("user", "")) + " " + str(h.get("assistant", ""))
                    for h in (session.get("history") or [])[-4:] if isinstance(h, dict))
    return " ".join((kb, acct, turn.get("message", ""), hist))
