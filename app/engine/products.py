"""Unknown-product guard: never turn a pack name that doesn't exist into a real pack.

Bug it fixes: "Star 2 paketini ver" (no such pack) became an offer for the weekly 2 GB pack, because
the model read the "2" in the made-up name as 2 GB. A prompt rule alone can't be trusted with money,
so this runs in code before any offer:

- the model may name the product itself (`unknown_product`), or
- the model set a pack / GB amount the user's words don't support (no "GB", no weekly/monthly, no
  pack code) and the conversation doesn't supply it either.

Then no offer is made; the reply says the product doesn't exist and lists the three real packs with
what THIS user can do right now (engine eligibility: line status, 95% rule, money).
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from account_client import Account, fmt_azn
from engine import purchase
from engine.catalog import PACKS

# Words that legitimately name or size a sellable pack in the user's own message.
_EVIDENCE = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:gb|qb|giq|gig|gigabayt|mb)\b|\bnet-0[129]\b|"
    r"h[əe]ft[əe]lik|bir h[əe]ft[əe]|\b7\s*g[üu]n|ayl[ıi]q|\b28\s*g[üu]n|\bbir ay\b|\b30\s*g[üu]n|"
    r"\b(?:iki|üç|uc|altı|alti)\s*(?:gb|qb|giq|gigabayt)",
    re.I)
# "onu / bunu / həmin" = the pack already being discussed
_REFERENCE = re.compile(r"\b(?:onu|bunu|h[əe]min|o paket|bu paket|eynisi|eyni paket)\b", re.I)
_NAMED = re.compile(r"([A-Za-zƏəĞğİıÖöŞşÜüÇç][\w+\-]*(?:\s+[\w+\-]+){0,3}?)\s+(?:paket|tarif)\w*", re.I)
_FILLER = {"bu", "o", "həmin", "hemin", "mənə", "mene", "bir", "yeni", "internet", "əlavə", "elave", "al", "ver"}


# Generic qualifiers people put before "paket" ("ən ucuz paket", "yeni paket"): not product names.
_GENERIC = frozenset("""ucuz ucuzu bahalı bahali yaxşı yaxsi sərfəli serfeli böyük boyuk kiçik kicik balaca yeni
digər diger başqa basqa hansı hansi bütün butun sürətli suretli normal adi standart uyğun uygun münasib munasib
mənim menim sizin həmin hemin elə ele belə bele hər her ilk son daha çox cox az""".split())


def _fold(text: str) -> str:
    """Azerbaijani-aware lowercase (İ->i, I->ı) so "İnternet" matches "internet"."""
    return (text or "").replace("İ", "i").replace("I", "ı").lower()


@lru_cache(maxsize=1)
def kb_vocabulary() -> frozenset[str]:
    """Every word in every KB section (titles + text, all 161 sections): real product names live here."""
    from kb.loader import docs_by_code
    words: set[str] = set()
    for doc in docs_by_code().values():
        words.update(re.findall(r"[^\W\d_]{3,}", _fold(doc.metadata["title"] + " " + doc.metadata["text"])))
    return frozenset(words)


def is_unknown_name(name: str | None) -> bool:
    """True when no word (3+ letters) of the name occurs anywhere in the KB, e.g. "Star 2", "Mega Turbo"."""
    if not name:
        return False
    words = [w for w in re.findall(r"[^\W\d_]{3,}", _fold(name)) if w not in _GENERIC]
    return bool(words) and not any(w in kb_vocabulary() for w in words)


def _remembered(session: dict[str, Any], pack_id: str | None, gb: float | None) -> bool:
    """The pack/size comes from the conversation (a pending offer or stated preference)."""
    quote = session.get("quote") or {}
    prefs = session.get("prefs") or {}
    if pack_id and pack_id in (quote.get("pack_id"), prefs.get("pack_id")):
        return True
    if gb is not None and prefs.get("gb") is not None and float(prefs["gb"]) == float(gb):
        return True
    return bool(pack_id and session.get("last_receipt") and session["last_receipt"].get("pack_id") == pack_id)


def named_product(message: str) -> str | None:
    """The name the user gave before "paket"/"tarif" ("Star 2 paketini ver" -> "Star 2")."""
    for m in _NAMED.finditer(message or ""):
        words = [w for w in m.group(1).split() if w.lower() not in _FILLER]
        if words:
            name = " ".join(words)[:40].strip(" .,!?:;\"'“”")
            return name or None
    return None


def check(u: Any, message: str, session: dict[str, Any]) -> Any:
    """Clear pack/GB slots the user didn't actually ask for; set u.unknown_product when needed."""
    if getattr(u, "unknown_product", None):
        u.pack_id, u.gb, u.days = None, None, None
        return u
    msg = message or ""
    if _EVIDENCE.search(msg) or _REFERENCE.search(msg) or getattr(u, "non_purchasable_product", None):
        return u
    name = named_product(msg)
    has_slots = bool(u.pack_id or u.gb is not None)
    if has_slots and _remembered(session, u.pack_id, u.gb):
        return u
    # (a) the model gave a pack/size the user's words don't support, for a named product, or
    # (b) a purchase request names a product none of whose words exist anywhere in the KB
    if name and ((has_slots and is_unknown_name(name)) or (u.has("buy") and not has_slots and is_unknown_name(name))):
        u.unknown_product = name
        u.pack_id, u.gb, u.days = None, None, None
    return u


def clean_name(name: str | None) -> str | None:
    """"Star 2 paketi" -> "Star 2" (the reply already says "paket"); quotes and spaces trimmed."""
    if not name:
        return None
    name = re.sub(r"\s+(?:paket|tarif)\w*\s*$", "", name.strip(), flags=re.I).strip(" .,!?:;\"'“”")
    return name[:40] or None


def unknown_product_reply(name: str | None, account: Account | None) -> tuple[str, list[str]]:
    name = clean_name(name)
    head = (f"“{name}” adlı paket mövcud deyil." if name else "Bu adda paket mövcud deyil.")
    lines, codes = [], ["HP-02"]
    blocked = account is not None and account.line_status != "active"
    for pid, spec in PACKS.items():
        item = f"{spec['name_az']} — {spec['days']} gün, {fmt_azn(spec['price_q'])} AZN"
        if account is not None and not blocked:
            e = purchase.check_eligibility(account, pid)
            if e.ok:
                item += " (balansınız çatır)"
            elif e.kind == "insufficient_funds":
                item += f" ({fmt_azn(e.short_q)} AZN çatmır)"
            elif e.kind == "usage_below_95":
                item += f" (cari paketin {e.pct}%-i istifadə olunub, 95% lazımdır)"
                codes.append("NET-24")
        lines.append(item)
        codes.append(pid)
    text = f"{head} Bu köməkçi yalnız bu internet paketlərini aktivləşdirə bilir: " + "; ".join(lines) + "."
    if blocked:
        text += (" Xəttiniz hazırda birtərəfli bağlı olduğu üçün heç bir paket aktivləşdirilə bilməz; "
                 "bərpa üçün balansınızı ən azı 1 AZN artırın.")
        codes += ["LINE-03", "LINE-04"]
    else:  # only ask which one when one can actually be bought
        text += " Hansını istəyirsiniz?"
    return text, list(dict.fromkeys(codes))[:6]
