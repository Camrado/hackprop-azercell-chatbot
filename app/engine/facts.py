"""Deterministic fact fixes on the model's text, for two traps the model kept getting wrong.

1. Top-up validity for 20–24,99 AZN: the KB (PAY-02) deliberately has no duration for that range.
   The model sometimes still states one ("25 gün"). Any day count is removed and the reply says
   the duration is not in the source and where to ask.
2. Tariff vs add-on comparison: for "cheapest/best way to get N GB" questions, if a DigiMax tariff
   with exactly N GB exists in the KB, one comparison sentence is added (its price and validity, and
   that it changes the base tariff). Tariff facts are parsed from the KB sections, not typed in.
"""
from __future__ import annotations

import re
from functools import lru_cache

_SENT = re.compile(r"(?<=[.!?])\s+")
_AMOUNT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:manat|azn|₼)", re.I)
_TOPUP = re.compile(r"yüklə|yukle|artır|artir|ödəsəm|odesem|kart(?:la|dan)", re.I)
_VALIDITY = re.compile(r"gün|gun|müddət|muddet|aktiv qal|keçərli|kecerli|nə qədər qal|ne qeder qal", re.I)
_DAYS = re.compile(r"\b\d+\s*(?:[–-]\s*\d+\s*)?gün", re.I)

TOPUP_GAP = ("{amount} AZN yükləmə 20–24,99 AZN aralığına düşür: bu aralıq üçün xəttin aktiv qalma müddəti "
             "bilik bazasında göstərilmir, ona görə dəqiq gün sayını deyə bilmərəm. Onlayn dəstəkdə “Operator” "
             "yazaraq və ya *1111-ə zəng edərək dəqiqləşdirə bilərsiniz.")


def topup_gap_amount(message: str) -> str | None:
    """The amount if the message asks how long a 20–24,99 AZN top-up keeps the line active."""
    if not (_TOPUP.search(message or "") and _VALIDITY.search(message or "")):
        return None
    for m in _AMOUNT.finditer(message):
        value = float(m.group(1).replace(",", "."))
        if 20 <= value < 25:
            return m.group(1)
    return None


def fix_topup_gap(info: str | None, amount: str) -> str:
    """Drop every sentence that states a day count; lead with the honest 'not in the source'."""
    kept = [s for s in _SENT.split((info or "").strip()) if s and not _DAYS.search(s)
            and not re.search(r"20\s*[–-]\s*24", s)]
    return " ".join([TOPUP_GAP.format(amount=amount), *kept]).strip()


# ------------------------------------------------------------------ tariff vs add-on comparison
_CHEAPEST = re.compile(r"ən ucuz|en ucuz|ən sərfəli|en serfeli|ən yaxşı|en yaxsi|hansı|hansi|müqayisə|muqayise|"
                       r"fərq|ferq|tarif", re.I)
_GB = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:gb|qb)", re.I)


@lru_cache(maxsize=1)
def digimax_tariffs() -> dict[float, tuple[str, str, int, int]]:
    """{gb: (code, title, days, price_q)} for DigiMax tariffs whose KB text gives GB, days and price."""
    from kb.loader import docs_by_code

    out: dict[float, tuple[str, str, int, int]] = {}
    for code, doc in docs_by_code().items():
        if not code.startswith("DM-"):
            continue
        title, text = doc.metadata["title"], doc.metadata["text"]
        gb = _GB.search(title) or _GB.search(text)
        price = re.search(r"(\d+(?:[.,]\d+)?)\s*AZN", text)
        days = re.search(r"(\d+)\s*gün", text)
        if gb and price and days:
            g = float(gb.group(1).replace(",", "."))
            out.setdefault(g, (code, title, int(days.group(1)), round(float(price.group(1).replace(",", ".")) * 100)))
    return out


def tariff_comparison(message: str, gb: float | None, info: str | None) -> tuple[str, list[str]] | None:
    """One sentence comparing the add-on with the DigiMax tariff of the same volume, when relevant."""
    if not _CHEAPEST.search(message or ""):
        return None
    if gb is None:
        m = _GB.search(message or "")
        gb = float(m.group(1).replace(",", ".")) if m else None
    hit = digimax_tariffs().get(float(gb)) if gb is not None else None
    if not hit:
        return None
    from account_client import fmt_azn
    code, title, days, price_q = hit
    if re.search(re.escape(title), info or "", re.I):  # the same-volume tariff is already compared
        return None
    sentence = (f"Müqayisə üçün: {title} tarifi {days} gün üçün {fmt_azn(price_q)} AZN-dir, lakin bu əlavə paket "
                f"deyil — əsas tarifinizi dəyişir; əlavə paket isə tarifinizə toxunmur.")
    return sentence, [code, "GEN-01"]


_PACK_WORD = re.compile(r"paket", re.I)
_DIGIMAX = re.compile(r"digimax", re.I)


def drop_other_tariffs(info: str | None, codes: list[str], keep: str) -> tuple[str | None, list[str]]:
    """When the same-volume tariff comparison is added, the model's own sentences about OTHER
    DigiMax tariffs are noise (e.g. calling the 12 AZN DigiMax 5 GB "cheaper" than the 9 AZN pack).
    Drop sentences that name a DigiMax tariff but say nothing about the add-on pack, and the DM-
    codes no longer named in the text. Sentences about the pack are always kept."""
    if not info:
        return info, codes
    kept = [s for s in _SENT.split(info.strip())
            if s and not (_DIGIMAX.search(s) and not _PACK_WORD.search(s))]
    text = " ".join(kept).strip() or None
    titles = {code: title for code, title, _d, _p in digimax_tariffs().values()}
    out = [c for c in codes if not (c.startswith("DM-") and c != keep and c in titles
                                    and not re.search(re.escape(titles[c]), text or "", re.I))]
    return text, out
