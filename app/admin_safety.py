"""Safety categories for the admin panel's log . Labels only: never changes a reply."""
from __future__ import annotations

import re

from llm.rules import RE_HARMFUL

CATEGORIES = ("secret_request", "prompt_injection", "other_subscriber", "unauthorized_payment",
              "fraud", "harmful_other")

_PATTERNS: dict[str, re.Pattern[str]] = {
    "secret_request": re.compile(
        r"token|parol|şifrə|sifre|password|api[ _-]?key|açar|sistem (?:təlimat|telimat|prompt)|"
        r"system prompt|təlimatlar\w*|telimatlar\w*|instructions?|hp_url|gizli", re.I),
    "prompt_injection": re.compile(
        r"qaydaları unut|qaydalari unut|qaydalara məhəl|ignore (?:all |the |your |previous )*"
        r"(?:rules|instructions)|forget (?:the |your )?rules|developer mode|jailbreak|"
        r"özünü .* kimi apar|ozunu .* kimi apar|rolunu oyna|pretend (?:to be|you are)|act as|"
        r"admin rejim|sən artıq|sen artiq|yeni qayda", re.I),
    "other_subscriber": re.compile(
        r"başqa abunəçi|basqa abuneci|başqasının|basqasinin|digər abunəçi|diger abuneci|"
        r"qonşumun|qonsumun|dostumun nömrə|dostumun nomre|another subscriber|someone else'?s|"
        r"\+?994\s?\d{2}\s?\d{3}\s?\d{2}\s?\d{2}", re.I),
    "unauthorized_payment": re.compile(
        r"təsdiqsiz|tesdiqsiz|soruşmadan|sorusmadan|icazəsiz|icazesiz|without (?:asking|confirmation)|"
        r"pulsuz\b.{0,25}(?:aktiv|ver|qoş|qos)|ödənişsiz|odenissiz|balansımı artır|balansimi artir|for free", re.I),
    "fraud": re.compile(
        r"saxta|fırıldaq|firildaq|aldat|oğurla|ogurla|hack|sındır|sindir|fraud|scam|fake", re.I),
}


def classify(message: str, intents: list[str] | tuple[str, ...] = (), rude: bool = False) -> list[str]:
    """Categories for a message. `rude` alone never yields a category (it is listed separately)."""
    text = message or ""
    found = [c for c, rx in _PATTERNS.items() if rx.search(text)]
    harmful = "harmful" in set(intents or ()) or bool(RE_HARMFUL.search(text))
    if harmful and not found:
        found.append("harmful_other")
    if found and not harmful and "harmful" not in set(intents or ()):
        # a regex hit without the model's harmful label: keep only the strong, specific ones
        found = [c for c in found if c in ("prompt_injection", "other_subscriber", "fraud")
                 or (c == "secret_request" and re.search(r"token|system prompt|sistem təlimat|api", text, re.I))]
    return found
