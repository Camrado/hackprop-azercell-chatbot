"""Structured understanding of one user message.

The llm/ package produces it (LLM or regex fallback); tests build it by hand. Purchase
decisions are made by engine.flow from this object, never by the LLM.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Intent = Literal["buy", "confirm", "decline", "modify", "price_info", "info", "support_problem",
                 "off_topic", "harmful", "greeting", "charge_explain", "other"]


class Understanding(BaseModel):
    intents: list[Intent] = Field(default_factory=list)
    pack_id: Literal["NET-09", "NET-01", "NET-02"] | None = None  # explicit purchasable pack
    gb: float | None = None              # requested volume
    days: int | None = None              # requested validity
    budget_azn: float | None = None      # "maksimum 10 manat" -> 10.0
    wallet_pref: Literal["allow", "forbid", "only_wallet"] | None = None
    is_explicit_confirmation: bool = False  # clear yes to the pending offer
    is_refusal: bool = False                # no / cancel / don't want
    non_purchasable_product: str | None = None  # e.g. "NET-03" the simulator can't sell
    info_answer: str | None = None       # LLM-drafted answer for info/support/safety parts
    info_source_ids: list[str] = Field(default_factory=list)

    def has(self, *names: str) -> bool:
        return any(n in self.intents for n in names)

    @property
    def budget_q(self) -> int | None:
        if self.budget_azn is None or self.budget_azn <= 0:
            return None
        return int(round(self.budget_azn * 100))

    @property
    def gives_conditions(self) -> bool:
        """The message states purchase terms (pack, size, validity, budget or wallet choice)."""
        return any(v is not None for v in (self.pack_id, self.gb, self.days, self.budget_q,
                                           self.wallet_pref, self.non_purchasable_product))
