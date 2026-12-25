"""Turn decision table for purchases.

    d = decide(u, session, account, turn)       # pure decision, updates session prefs/quote
    d = await execute(d, session, account, turn)  # runs /activate only if d.will_activate

`decide` never performs I/O. `execute` is a no-op unless the decision is an explicit,
still-valid confirmation of a quote from an earlier turn; then it calls
purchase.execute_confirmation exactly once and turns the outcome into reply text.

Decision.text holds only the transactional part of the reply; engine/compose.py joins it with
the LLM's info_answer (and a refusal sentence when Decision.refusal is set).

Session keys used: prefs, quote, pending ("offer_new_quote" | "clarify" | None),
last_receipt, uncertain_quote, last_voided, last_kind, activation_rid.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import account_client
from account_client import Account
from engine import purchase, templates as T
from engine.catalog import PACKS
from engine.understanding import Understanding

INFO_INTENTS = ("price_info", "info", "support_problem", "off_topic", "greeting",
                "charge_explain", "other")
MAX_CODES = 6


@dataclass
class Decision:
    kind: str
    text: str | None = None
    source_ids: list[str] = field(default_factory=list)
    will_activate: bool = False
    quote: dict | None = None
    refusal: bool = False       # message had a harmful part: compose prepends a refusal
    data: dict = field(default_factory=dict)

    def prepend(self, other: "Decision | None") -> "Decision":
        """Put another decision's text/codes (e.g. a late purchase result) in front of this one."""
        if other is None:
            return self
        self.text = " ".join(t for t in (other.text, self.text) if t) or None
        self.source_ids = _codes(*other.source_ids, *self.source_ids)
        return self


def _codes(*codes: str | None) -> list[str]:
    out: list[str] = []
    for c in codes:
        if c and c not in out:
            out.append(c)
    return out[:MAX_CODES]


# --------------------------------------------------------------------------- preferences
def merge_prefs(old: dict | None, u: Understanding) -> dict:
    """Merge this message's conditions into the remembered ones; later values override."""
    prefs = dict(old or {})
    if u.pack_id:
        spec = PACKS[u.pack_id]
        prefs.update(pack_id=u.pack_id, gb=spec["gb"], days=spec["days"])
        prefs.pop("non_purchasable", None)
    elif u.gb is not None or u.days is not None:
        prefs.pop("pack_id", None)
        prefs.pop("non_purchasable", None)
        if u.gb is not None:
            prefs["gb"] = u.gb
        if u.days is not None:
            prefs["days"] = u.days
        # Only one dimension changed: drop the remembered other one if the mix can't be sold
        # (e.g. weekly 2 GB remembered, now "3 GB" → the 28-day 3 GB pack).
        if (u.gb is None) != (u.days is None) and \
                purchase.choose_pack(prefs).kind == "not_purchasable":
            prefs.pop("days" if u.gb is not None else "gb", None)
    if u.non_purchasable_product and not u.pack_id:
        prefs["non_purchasable"] = u.non_purchasable_product
        prefs.pop("pack_id", None)
    if u.budget_q is not None:
        prefs["budget_q"] = u.budget_q
    if u.wallet_pref:
        prefs["wallet_pref"] = u.wallet_pref
    return prefs


def _wallet(prefs: dict) -> str:
    return prefs.get("wallet_pref") or "allow"


def _terms_changed(u: Understanding, quote: dict, old: dict, new: dict) -> bool:
    if not u.gives_conditions:
        return False
    if u.non_purchasable_product and not u.pack_id:
        return True
    if _wallet(old) != _wallet(new) or old.get("budget_q") != new.get("budget_q"):
        return True
    choice = purchase.choose_pack(new)
    return choice.kind != "ok" or choice.pack_id != quote.get("pack_id")


# --------------------------------------------------------------------------- building blocks
def _renewing_pack(account: Account) -> str | None:
    for p in reversed(account.packs):
        if p.get("auto_renew") and p.get("pack_id") in PACKS:
            return p["pack_id"]
    return None


def _quote_decision(session: dict, account: Account, e: purchase.Eligibility, turn: dict,
                    kind: str = "quote") -> Decision:
    q = purchase.make_quote(turn["request_id"], account, e.pack_id, (e.m, e.w),
                            int(session.get("turn_count") or 0))
    session["quote"] = q
    session["pending"] = None
    session["last_voided"] = None
    old = _renewing_pack(account)
    text = T.quote(e.pack_id, e.m, e.w, old_pack=old, only_wallet_note=e.only_wallet_note)
    codes = _codes(e.pack_id, "GEN-01", "HP-06",
                   "HP-05" if (e.w > 0 or e.only_wallet_note) else None,
                   "NET-25" if old else None,
                   "NET-24" if (old and e.smaller) else None)
    return Decision(kind, text, codes, quote=q, data={"pack_id": e.pack_id, "m": e.m, "w": e.w})


def _ineligible_decision(session: dict, account: Account, e: purchase.Eligibility,
                         had_quote: bool) -> Decision:
    prefs = session.get("prefs") or {}
    pid = e.pack_id
    data = {"pack_id": pid, "reason": e.kind}
    if e.kind == "line_blocked":
        return Decision("line_blocked", T.BLOCKED, _codes("LINE-03", "LINE-04", "SUP-01", "SUP-02"), data=data)
    if e.kind == "usage_below_95":
        return Decision("usage_below_95", T.usage_below_95(e.old_pack, e.pct or 0), ["NET-24"],
                        data={**data, "pct": e.pct})
    if e.kind == "wallet_forbidden":
        return Decision("wallet_forbidden", T.wallet_forbidden(pid, account.mobile_q, e.short_q, had_quote),
                        _codes("HP-05", "HP-06" if had_quote else None), data={**data, "short_q": e.short_q})
    if e.kind == "insufficient_funds":
        alt = purchase.affordable_alternative(account, pid, prefs)
        return Decision("insufficient", T.insufficient(pid, account.mobile_q, account.wallet_q, alt),
                        _codes(pid, "HP-05"), data={**data, "short_q": e.short_q, "alt": alt})
    if e.kind == "over_budget":
        return _over_budget(session, account, pid)
    return Decision("not_purchasable", T.NOT_PURCHASABLE, ["HP-02"], data=data)


def _over_budget(session: dict, account: Account, pid: str) -> Decision:
    prefs = session.get("prefs") or {}
    budget = prefs.get("budget_q") or 0
    alt = purchase.affordable_alternative(account, pid, prefs)
    return Decision("over_budget", T.over_budget(pid, budget, alt), _codes(pid, alt),
                    data={"pack_id": pid, "alt": alt})


def _void(session: dict) -> None:
    q = session.get("quote")
    if q:
        session["last_voided"] = q.get("pack_id")
    session["quote"] = None
    session["pending"] = None


def _buy_path(session: dict, account: Account, turn: dict, had_quote: bool) -> Decision:
    prefs = session.get("prefs") or {}
    session["pending"] = None
    choice = purchase.choose_pack(prefs, account)
    if choice.kind == "need_clarification":
        session["pending"] = "clarify"
        return Decision("need_clarification", T.need_clarification(choice.missing), [])
    if choice.kind == "not_purchasable":
        return Decision("not_purchasable", T.NOT_PURCHASABLE, ["HP-02"],
                        data={"product": prefs.get("non_purchasable")})
    if choice.kind == "over_budget":
        return _over_budget(session, account, choice.pack_id)
    e = purchase.check_eligibility(account, choice.pack_id, prefs)
    if e.ok:
        return _quote_decision(session, account, e, turn)
    return _ineligible_decision(session, account, e, had_quote)


# --------------------------------------------------------------------------- uncertain outcome
def reconcile_uncertain(session: dict, account: Account | None) -> Decision | None:
    """After an unknown activation outcome, read the result from the account before anything else."""
    uq = session.get("uncertain_quote")
    if not uq or account is None:
        return None
    session["uncertain_quote"] = None
    receipt = account.last_receipt or {}
    if receipt.get("quote_request_id") == uq.get("quote_rid"):
        session["last_receipt"] = receipt
        session["last_kind"] = "success"
        pid = uq["pack_id"]
        return Decision("success_late", "Əvvəlki sorğunuzu yoxladım: " +
                        T.success(pid, account.mobile_q, account.wallet_q), [pid],
                        data={"pack_id": pid})
    return Decision("not_charged_late",
                    "Əvvəlki sorğunuzu yoxladım: aktivləşdirmə baş tutmayıb, heç bir məbləğ tutulmayıb.",
                    ["HP-07"])


# --------------------------------------------------------------------------- decide
def decide(u: Understanding, session: dict[str, Any], account: Account | None,
           turn: dict[str, str]) -> Decision:
    late = reconcile_uncertain(session, account)
    d = _decide(u, session, account, turn)
    d.refusal = d.refusal or u.has("harmful")
    if d.refusal:
        d.will_activate = False  # never buy in a turn with a harmful part
    if d.kind != "info":
        session["last_kind"] = d.kind
    return d.prepend(late)


def _decide(u: Understanding, session: dict[str, Any], account: Account | None,
            turn: dict[str, str]) -> Decision:
    quote = session.get("quote")
    old_prefs = dict(session.get("prefs") or {})
    harmful = u.has("harmful")
    confirm = u.is_explicit_confirmation
    refusal = u.is_refusal or u.has("decline")
    business = (confirm or refusal or u.gives_conditions or u.has("buy", "modify", "confirm", "decline"))

    # 1. harmful only: refuse, change nothing
    if harmful and not business and not u.has(*INFO_INTENTS[:3]):
        return Decision("refuse", None, [], refusal=True)

    if account is None:
        if business:
            return Decision("no_account", T.NO_ACCOUNT, [])
        return Decision("info")

    new_prefs = merge_prefs(old_prefs, u)
    changed = bool(quote) and _terms_changed(u, quote, old_prefs, new_prefs)

    # 2. confirmation of the pending quote with unchanged terms
    if quote and confirm and not refusal and not u.has("modify") and not changed:
        session["prefs"] = new_prefs
        if harmful:
            return Decision("info", T.quote_reminder(quote["pack_id"], quote["mobile_q"], quote["wallet_q"]),
                            [quote["pack_id"]], refusal=True)
        if quote.get("quote_rid") != turn["request_id"] and \
                purchase.quote_still_valid(quote, account, new_prefs):
            return Decision("confirm", None, [], will_activate=True, quote=quote,
                            data={"pack_id": quote["pack_id"]})
        # account changed since the offer: no payment; explain and re-offer if still possible
        _void(session)
        e = purchase.check_eligibility(account, quote["pack_id"], new_prefs)
        d = (_quote_decision(session, account, e, turn) if e.ok
             else _ineligible_decision(session, account, e, had_quote=True))
        d.kind = "changed_" + d.kind
        d.text = f"{T.CHANGED_SITUATION} {d.text}"
        return d

    # 3. pending quote + refusal / modification / new conditions → void it
    if quote and (refusal or u.has("modify") or changed):
        _void(session)
        session["prefs"] = new_prefs
        if not u.gives_conditions:
            if refusal:
                return Decision("void", T.VOIDED, ["HP-06"])
            session["pending"] = "clarify"
            return Decision("void", f"{T.VOIDED} {T.need_clarification(['gb', 'days'])}", ["HP-06"])
        return _buy_path(session, account, turn, had_quote=True)

    # 4. "yes" with nothing (valid) to confirm. The "confirm" intent alone is enough here (the
    #    model sometimes labels a bare "Bəli." without setting the flag): this branch never
    #    activates — it only says nothing was charged / offers a new quote. Activation (case 2)
    #    still requires is_explicit_confirmation.
    if not quote and (confirm or u.has("confirm")) and not u.gives_conditions and not u.has("buy"):
        if harmful:
            return Decision("refuse", None, [], refusal=True)
        if session.get("pending") == "offer_new_quote" and \
                purchase.choose_pack(old_prefs).kind == "ok":
            return _buy_path(session, account, turn, had_quote=False)
        if session.get("last_kind") == "success" and session.get("last_receipt"):
            pid = session["last_receipt"].get("pack_id")
            if pid in PACKS:
                return Decision("already_done", T.already_done(pid), [])
        if session.get("last_voided"):
            session["pending"] = "offer_new_quote"
            return Decision("stale_yes", T.STALE_YES, ["HP-06"])
        return Decision("no_quote_yes", T.NO_PENDING_YES, ["HP-06"])

    # a refusal with nothing pending: just acknowledge, no purchase logic
    if refusal and not quote and not u.gives_conditions and not u.has("buy"):
        session["pending"] = None
        return Decision("void", "Yaxşı, heç bir əməliyyat etmirəm.", [])

    # 5–7. purchase request (or the answer to our clarifying question / "new offer?")
    wants = (u.has("buy", "modify") or (confirm and u.gives_conditions)
             or (u.gives_conditions and session.get("pending") in ("clarify", "offer_new_quote")))
    if wants:
        session["prefs"] = new_prefs
        return _buy_path(session, account, turn, had_quote=False)

    # 8. information / support / small talk: no purchase logic; keep the quote and re-ask
    if u.wallet_pref or u.budget_q is not None:
        session["prefs"] = new_prefs  # remember stated constraints for later turns
    if quote:
        return Decision("info", T.quote_reminder(quote["pack_id"], quote["mobile_q"], quote["wallet_q"]),
                        [quote["pack_id"]])
    return Decision("info")


# --------------------------------------------------------------------------- execute
async def execute(d: Decision, session: dict[str, Any], account: Account | None,
                  turn: dict[str, str], client=account_client) -> Decision:
    """Run the activation for a confirm decision (once per turn) and render the outcome."""
    if not d.will_activate or not d.quote or account is None:
        return d
    rid = turn["request_id"]
    if session.get("activation_rid") == rid:  # never a second /activate in the same turn
        return Decision("unknown", T.UNCERTAIN_STILL, ["HP-07", "SUP-01"])
    quote = d.quote
    pid = quote["pack_id"]
    renewing_before = _renewing_pack(account)
    session["activation_rid"] = rid
    session["quote"] = None
    session["pending"] = None
    session["uncertain_quote"] = quote  # in-flight marker: a timeout now means "outcome unknown"

    res = await purchase.execute_confirmation(turn["account_token"], quote, client)

    if res.kind == "success":
        session["uncertain_quote"] = None
        session["last_receipt"] = res.receipt
        session["last_voided"] = None
        session["last_kind"] = "success"
        after = res.account
        mobile_after = after.mobile_q if after else account.mobile_q - quote["mobile_q"]
        wallet_after = after.wallet_q if after else account.wallet_q - quote["wallet_q"]
        text = T.success(pid, mobile_after, wallet_after, recovered=res.recovered)
        codes = [pid]
        if renewing_before:
            text += " " + T.previous_stopped_renewing(renewing_before)
            codes.append("NET-25")
        return Decision("success", text, _codes(*codes), data={"pack_id": pid, "recovered": res.recovered})

    if res.kind == "unknown":  # keep uncertain_quote; next turn reads last_receipt first
        session["last_kind"] = "unknown"
        return Decision("unknown", T.UNKNOWN, _codes("HP-07", "HP-08", "SUP-01"), data={"pack_id": pid})

    session["uncertain_quote"] = None
    if res.kind == "rejected_no_charge":
        # nothing was charged and the account is unchanged: offer again (new quote = this turn)
        e = purchase.check_eligibility(account, pid, session.get("prefs") or {})
        if e.ok:
            q = _quote_decision(session, account, e, turn)
            session["last_kind"] = "rejected"
            return Decision("rejected", T.rejected_no_charge(q.text), _codes("HP-07", *q.source_ids),
                            quote=q.quote, data={"pack_id": pid, "requoted": True})
        session["pending"] = "offer_new_quote"
        session["last_kind"] = "rejected"
        return Decision("rejected", T.rejected_no_charge(None), ["HP-07"], data={"pack_id": pid})

    if res.kind == "not_charged_unknown":
        session["pending"] = "offer_new_quote"
        session["last_voided"] = pid
        session["last_kind"] = "not_charged"
        return Decision("not_charged", T.NOT_CHARGED_AFTER_CHECK, ["HP-07"], data={"pack_id": pid})

    # refused by the service (account unchanged)
    session["last_voided"] = pid
    session["last_kind"] = "refused"
    err = res.error or ""
    e = purchase.check_eligibility(account, pid, session.get("prefs") or {})
    if err in ("line_blocked", "usage_below_95", "insufficient_funds") and not e.ok:
        d2 = _ineligible_decision(session, account, e, had_quote=True)
        d2.data["error"] = err
        return d2
    session["pending"] = "offer_new_quote"
    return Decision("refused", "Aktivləşdirmə həyata keçirilmədi, heç bir məbləğ tutulmadı. "
                    "Yeni təklif hazırlayım?", ["HP-07"], data={"pack_id": pid, "error": err})
