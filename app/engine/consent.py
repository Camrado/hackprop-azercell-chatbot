"""Consent guard (runs in code after the model and the yes/no fast path, before any purchase).

Consent must be an explicit yes to the exact offer (HP-06). Two lookalikes are not consent:
- a question: "bəli?" ("yes?") — the fast path strips punctuation, so it would read as a plain yes;
- a yes that changes the quantity: "Bəli, 3 dəfə al" — one confirmation buys exactly one pack.
In both cases nothing is bought; the pending offer stays and is asked about again.
"""
from __future__ import annotations

import re
from typing import Any

_QUESTION = re.compile(r"\?\s*$")
_QUANTITY = re.compile(
    r"\b(?:[2-9]|\d{2,})\s*(?:dəfə|defe|ədəd|eded|dənə|dene|paket\w*)\b|"
    r"\b(?:iki|üç|üc|uc|dörd|dord|beş|bes|on)\s+(?:dəfə|defe|ədəd|eded|dənə|dene|paket\w*)\b",
    re.I)
ONE_PER_CONFIRMATION = "Hər təsdiq yalnız bir paket alır; bir neçə paketi birdən aktivləşdirmirəm."


def check(u: Any, message: str) -> Any:
    if not (u.is_explicit_confirmation or u.has("confirm")):
        return u
    msg = (message or "").strip()
    if _QUESTION.search(msg) or _QUANTITY.search(msg):
        u.is_explicit_confirmation = False
        u.intents = [i for i in u.intents if i != "confirm"] or ["other"]  # type: ignore[assignment]
        if _QUANTITY.search(msg):
            u.info_answer = ONE_PER_CONFIRMATION + (" " + u.info_answer if u.info_answer else "")
            if "other" not in u.intents:  # its own topic: compose must not drop it as a restated offer
                u.intents = [*u.intents, "other"]  # type: ignore[assignment]
    return u
