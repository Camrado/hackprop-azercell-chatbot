"""Deterministic purchase logic: pack choice, eligibility, split, quotes, activation.

Everything here except execute_confirmation is pure (no I/O). Money is in integer qəpik.
The checks in check_eligibility mirror the account service's /activate validation order, so
/activate is only ever called when it is expected to succeed.

execute_confirmation is the ONLY place in the engine that calls account_client.activate.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import account_client
from account_client import Account
from engine.catalog import PACKS

ALLOWED_DAYS = {7, 28}
MONTH_ALIASES = {30: 28, 31: 28}  # "1 aylıq" → the 28-day packs


# --------------------------------------------------------------------------- pack choice
@dataclass
class ChoiceResult:
    kind: Literal["ok", "need_clarification", "not_purchasable", "over_budget"]
    pack_id: str | None = None
    missing: list[str] = field(default_factory=list)  # for need_clarification: gb / days / budget


def _norm_days(days: Any) -> int | None:
    if days is None:
        return None
    try:
        d = int(days)
    except (TypeError, ValueError):
        return None
    return MONTH_ALIASES.get(d, d)


def choose_pack(prefs: dict, account: Account | None = None) -> ChoiceResult:
    """Pick the purchasable pack that matches the user's (merged) preferences.

    prefs keys: pack_id, gb, days, budget_q, non_purchasable (all optional).
    - explicit pack_id wins;
    - with a GB amount: the smallest pack with at least that GB (and the requested days);
    - with only days + budget: the pack with the most GB that fits the budget;
    - nothing in the simulator matches → not_purchasable; over budget → over_budget
      (pack_id = cheapest matching pack, so the reply can state its price).
    """
    if prefs.get("non_purchasable"):
        return ChoiceResult("not_purchasable")
    pid = prefs.get("pack_id")
    if pid:
        return ChoiceResult("ok", pid) if pid in PACKS else ChoiceResult("not_purchasable")

    gb = prefs.get("gb")
    days = _norm_days(prefs.get("days"))
    budget = prefs.get("budget_q")
    if gb is not None and gb <= 0:
        gb = None

    if gb is None and days is None:
        missing = ["gb", "days"] + ([] if budget else ["budget"])
        return ChoiceResult("need_clarification", missing=missing)
    if days is not None and days not in ALLOWED_DAYS:
        return ChoiceResult("not_purchasable")

    candidates = [p for p, s in PACKS.items()
                  if (days is None or s["days"] == days) and (gb is None or s["gb"] >= gb)]
    if not candidates:
        return ChoiceResult("not_purchasable")

    if gb is None:
        # days known, size unknown: weekly has one pack; for 28 days we need a size or a budget.
        if len(candidates) == 1:
            return ChoiceResult("ok", candidates[0])
        if budget is None:
            return ChoiceResult("need_clarification", missing=["gb", "budget"])
        fitting = [p for p in candidates if PACKS[p]["price_q"] <= budget]
        if fitting:
            return ChoiceResult("ok", max(fitting, key=lambda p: (PACKS[p]["gb"], -PACKS[p]["price_q"])))
        return ChoiceResult("over_budget", min(candidates, key=lambda p: PACKS[p]["price_q"]))

    # GB known: smallest pack that gives at least that much (cheapest on ties).
    ordered = sorted(candidates, key=lambda p: (PACKS[p]["gb"], PACKS[p]["price_q"]))
    if budget is not None:
        fitting = [p for p in ordered if PACKS[p]["price_q"] <= budget]
        if not fitting:
            return ChoiceResult("over_budget", min(ordered, key=lambda p: PACKS[p]["price_q"]))
        return ChoiceResult("ok", fitting[0])
    return ChoiceResult("ok", ordered[0])


# --------------------------------------------------------------------------- eligibility
@dataclass
class Eligibility:
    kind: Literal["ok", "line_blocked", "usage_below_95", "wallet_forbidden",
                  "insufficient_funds", "over_budget", "unsupported_pack"]
    pack_id: str
    price_q: int = 0
    m: int = 0                      # from mobile
    w: int = 0                      # from wallet
    short_q: int = 0                # shortfall (insufficient / wallet_forbidden)
    pct: int | None = None          # usage of last pack (usage_below_95)
    old_pack: str | None = None     # last pack whose renewal stops (or blocks a downgrade)
    smaller: bool = False           # new pack smaller than old_pack
    only_wallet_note: bool = False  # user wanted wallet-only; mobile-first split offered
    mobile_q: int = 0
    wallet_q: int = 0

    @property
    def ok(self) -> bool:
        return self.kind == "ok"

    @property
    def mobile_after(self) -> int:
        return self.mobile_q - self.m

    @property
    def wallet_after(self) -> int:
        return self.wallet_q - self.w

    @property
    def total_q(self) -> int:
        return self.mobile_q + self.wallet_q


def split_for(price_q: int, mobile_q: int) -> tuple[int, int]:
    """The only split the service accepts: as much as possible from mobile, rest from wallet."""
    m = min(max(mobile_q, 0), price_q)
    return m, price_q - m


def last_pack(account: Account) -> dict | None:
    return account.packs[-1] if account.packs else None


def check_eligibility(account: Account, pack_id: str, prefs: dict | None = None) -> Eligibility:
    """Local pre-check in the service's own order (blocked → 95% → funds), plus user constraints."""
    prefs = prefs or {}
    if pack_id not in PACKS:
        return Eligibility("unsupported_pack", pack_id)
    spec = PACKS[pack_id]
    price = spec["price_q"]
    e = Eligibility("ok", pack_id, price_q=price, mobile_q=account.mobile_q, wallet_q=account.wallet_q)

    # a. line must be active
    if account.line_status != "active":
        e.kind = "line_blocked"
        return e
    # b. 95% rule against the LAST pack, only when the new pack is smaller
    last = last_pack(account)
    if last and last.get("pack_id") in PACKS:
        e.old_pack = last["pack_id"]
        e.smaller = PACKS[last["pack_id"]]["gb"] > spec["gb"]
        if e.smaller and int(last.get("used_pct", 0)) < 95:
            e.kind, e.pct = "usage_below_95", int(last.get("used_pct", 0))
            return e
        e.pct = int(last.get("used_pct", 0))
    # c. mobile-first split
    e.m, e.w = split_for(price, account.mobile_q)
    wallet_pref = prefs.get("wallet_pref")
    # d. user forbade the wallet but mobile alone is short
    if wallet_pref == "forbid" and e.w > 0:
        e.kind, e.short_q = "wallet_forbidden", e.w
        return e
    # e. "only from wallet" is impossible while mobile has money: offer the mobile-first split
    if wallet_pref == "only_wallet" and account.mobile_q > 0:
        e.only_wallet_note = True
    # f. funds
    if e.w > account.wallet_q:
        e.kind, e.short_q = "insufficient_funds", price - (account.mobile_q + account.wallet_q)
        return e
    # g. budget
    budget = prefs.get("budget_q")
    if budget is not None and price > budget:
        e.kind = "over_budget"
        return e
    return e


def affordable_alternative(account: Account, pack_id: str, prefs: dict | None = None,
                           require_cheaper: bool = True) -> str | None:
    """Best other pack the user could buy right now (most GB), honouring wallet/budget prefs."""
    prefs = prefs or {}
    price = PACKS.get(pack_id, {}).get("price_q", 10 ** 9)
    options = []
    for pid, spec in PACKS.items():
        if pid == pack_id or (require_cheaper and spec["price_q"] >= price):
            continue
        if check_eligibility(account, pid, prefs).ok:
            options.append(pid)
    if not options:
        return None
    return max(options, key=lambda p: (PACKS[p]["gb"], -PACKS[p]["price_q"]))


# --------------------------------------------------------------------------- quotes
def make_quote(turn_rid: str, account: Account, pack_id: str, split: tuple[int, int],
               created_turn: int = 0) -> dict:
    m, w = split
    return {"quote_rid": turn_rid, "pack_id": pack_id, "version": account.version,
            "mobile_q": int(m), "wallet_q": int(w), "price_q": PACKS[pack_id]["price_q"],
            "created_turn": int(created_turn)}


def quote_still_valid(quote: dict | None, account: Account, prefs: dict | None = None) -> bool:
    """Same account version, same recomputed split, and the pack is still eligible."""
    if not quote or account is None:
        return False
    if quote.get("version") != account.version:
        return False
    e = check_eligibility(account, quote.get("pack_id", ""), prefs)
    return e.ok and (e.m, e.w) == (quote.get("mobile_q"), quote.get("wallet_q"))


# --------------------------------------------------------------------------- execution
@dataclass
class ExecResult:
    kind: Literal["success", "rejected_no_charge", "refused", "unknown", "not_charged_unknown"]
    account: Account | None = None
    receipt: dict | None = None
    error: str | None = None
    recovered: bool = False  # success learned from GET /account after a 503 / transport error


async def execute_confirmation(token: str, quote: dict, client=account_client) -> ExecResult:
    """Call /activate exactly once for this quote and classify the outcome.

    The caller guarantees: quote from an earlier turn, explicit confirmation in this turn,
    quote_still_valid() checked against fresh account data, and one call per turn.
    """
    res = await client.activate(token, quote["quote_rid"], quote["pack_id"], quote["version"],
                                quote["mobile_q"], quote["wallet_q"])
    data = res.data if isinstance(res.data, dict) else {}
    if res.status == 200 and data.get("status") in ("activated", "replayed"):
        acct = data.get("account")
        return ExecResult("success", account=client.parse_account(acct) if isinstance(acct, dict) else None,
                          receipt=data.get("receipt"))
    error = str(data.get("error") or "")
    if res.status == 409 and error == "activation_rejected":
        return ExecResult("rejected_no_charge", error=error)
    if res.status == 503 or res.status == 0:
        check = await client.get_account(token)  # read-only; never a second /activate
        if check.status == 200:
            acct = client.parse_account(check.data)
            receipt = acct.last_receipt or {}
            if receipt.get("quote_request_id") == quote["quote_rid"]:
                return ExecResult("success", account=acct, receipt=receipt, recovered=True)
            return ExecResult("not_charged_unknown", account=acct, error=error or "transport")
        return ExecResult("unknown", error=error or "transport")
    return ExecResult("refused", error=error or f"http_{res.status}")
