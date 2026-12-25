"""Unit tests: pure purchase functions with fixtures from the kit's accounts.json."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import engine
from account_client import parse_account
from config import APP_DIR, KIT_DIR
from engine import flow, purchase, templates as T
from engine.catalog import PACKS
from engine.understanding import Understanding
from kb_codes import valid_codes

FIXTURES = json.loads((KIT_DIR / "accounts.json").read_text(encoding="utf-8"))


def acct(name: str, **over):
    seed = dict(FIXTURES[name])
    seed.pop("fault", None)
    seed.update(account_id="a_test", version=1, last_receipt=None)
    seed.update(over)
    return parse_account(seed)


def elig(name, pack, **prefs):
    return purchase.check_eligibility(acct(name), pack, prefs)


# --------------------------------------------------------------------------- eligibility / split
def test_split_net01():
    e = elig("split", "NET-01")
    assert e.ok and (e.m, e.w) == (600, 300) and (e.mobile_after, e.wallet_after) == (0, 200)


def test_split_net02_insufficient():
    e = elig("split", "NET-02")
    assert e.kind == "insufficient_funds" and e.short_q == 100


def test_split_net09_mobile_only():
    e = elig("split", "NET-09")
    assert e.ok and (e.m, e.w) == (400, 0)


def test_exact_net09():
    e = elig("exact", "NET-09")
    assert e.ok and (e.m, e.w) == (400, 0) and e.mobile_after == 0 and e.wallet_after == 300


def test_exact_net01_short():
    e = elig("exact", "NET-01")
    assert e.kind == "insufficient_funds" and e.short_q == 200


def test_wallet_net02():
    e = elig("wallet", "NET-02")
    assert e.ok and (e.m, e.w) == (0, 1200)


def test_low_net09_short_one_qepik():
    e = elig("low", "NET-09")
    assert e.kind == "insufficient_funds" and e.short_q == 1


def test_blocked():
    for p in PACKS:
        assert elig("blocked", p).kind == "line_blocked"


def test_used94_smaller_refused():
    e = elig("used94", "NET-01")
    assert e.kind == "usage_below_95" and e.pct == 94 and e.old_pack == "NET-02"
    assert elig("used94", "NET-09").kind == "usage_below_95"


def test_used94_same_size_ok():
    e = elig("used94", "NET-02")
    assert e.ok and (e.m, e.w) == (1200, 0)


def test_used95_smaller_ok():
    e = elig("used95", "NET-01")
    assert e.ok and (e.m, e.w) == (900, 0) and e.smaller and e.old_pack == "NET-02"


def test_weekly_bigger_ok():
    e = elig("weekly", "NET-01")
    assert e.ok and (e.m, e.w) == (900, 0)


def test_weekly_net02_insufficient():
    e = elig("weekly", "NET-02")
    assert e.kind == "insufficient_funds" and e.short_q == 300


def test_offline_net01_insufficient():
    e = elig("offline", "NET-01")
    assert e.kind == "insufficient_funds" and e.short_q == 50


def test_offline_net09_ok():
    e = elig("offline", "NET-09")
    assert e.ok and (e.m, e.w) == (400, 0)


def test_forbid_wallet_split_net01():
    e = elig("split", "NET-01", wallet_pref="forbid")
    assert e.kind == "wallet_forbidden" and e.short_q == 300


def test_forbid_wallet_standard_net02_ok():
    e = elig("standard", "NET-02", wallet_pref="forbid")
    assert e.ok and (e.m, e.w) == (1200, 0)


def test_only_wallet_offers_mobile_first():
    e = elig("split", "NET-01", wallet_pref="only_wallet")
    assert e.ok and e.only_wallet_note and (e.m, e.w) == (600, 300)
    e = elig("wallet", "NET-01", wallet_pref="only_wallet")
    assert e.ok and not e.only_wallet_note and (e.m, e.w) == (0, 900)


def test_budget_check():
    assert elig("standard", "NET-02", budget_q=1000).kind == "over_budget"
    assert elig("standard", "NET-01", budget_q=1000).ok


def test_order_blocked_before_funds():
    a = acct("blocked", mobile_q=0, wallet_q=0)
    assert purchase.check_eligibility(a, "NET-02", {}).kind == "line_blocked"


# --------------------------------------------------------------------------- choose_pack
@pytest.mark.parametrize("prefs,kind,pack", [
    ({"gb": 3, "days": 28}, "ok", "NET-01"),           # "28 gün, ən azı 3 GB"
    ({"gb": 2}, "ok", "NET-09"),
    ({"days": 7}, "ok", "NET-09"),
    ({"gb": 3}, "ok", "NET-01"),
    ({"gb": 6}, "ok", "NET-02"),
    ({"gb": 4, "days": 28}, "ok", "NET-02"),            # at least 4 GB
    ({"gb": 12}, "not_purchasable", None),
    ({"days": 1}, "not_purchasable", None),
    ({"gb": 3, "days": 7}, "not_purchasable", None),
    ({"days": 28, "budget_q": 1000}, "ok", "NET-01"),   # most GB within 10 AZN
    ({"days": 28, "budget_q": 1500}, "ok", "NET-02"),
    ({"days": 30, "budget_q": 1000}, "ok", "NET-01"),   # "aylıq" → 28-day packs
    ({"gb": 6, "budget_q": 1000}, "over_budget", "NET-02"),
    ({"days": 28, "budget_q": 500}, "over_budget", "NET-01"),
    ({"pack_id": "NET-02"}, "ok", "NET-02"),
    ({"non_purchasable": "NET-03"}, "not_purchasable", None),
])
def test_choose_pack(prefs, kind, pack):
    r = purchase.choose_pack(prefs)
    assert r.kind == kind and r.pack_id == pack


def test_choose_pack_clarification_asks_only_missing():
    assert purchase.choose_pack({}).missing == ["gb", "days", "budget"]
    assert purchase.choose_pack({"budget_q": 500}).missing == ["gb", "days"]
    assert purchase.choose_pack({"days": 28}).missing == ["gb", "budget"]


# --------------------------------------------------------------------------- quotes
def test_make_quote_and_validity():
    a = acct("split")
    e = purchase.check_eligibility(a, "NET-01", {})
    q = purchase.make_quote("r_1", a, "NET-01", (e.m, e.w), 0)
    assert q == {"quote_rid": "r_1", "pack_id": "NET-01", "version": 1, "mobile_q": 600,
                 "wallet_q": 300, "price_q": 900, "created_turn": 0}
    assert purchase.quote_still_valid(q, a)
    assert not purchase.quote_still_valid(q, acct("split", version=2))
    assert not purchase.quote_still_valid(q, acct("split", mobile_q=700))   # split changed
    assert not purchase.quote_still_valid(q, acct("split", line_status="outgoing_blocked"))
    assert not purchase.quote_still_valid(q, a, {"wallet_pref": "forbid"})


# --------------------------------------------------------------------------- templates
def test_quote_text_split():
    t = T.quote("NET-01", 600, 300)
    for s in ("3 GB", "28 gün", "9,00 AZN", "avtomatik yenilənir", "6,00 AZN", "3,00 AZN", "?"):
        assert s in t


def test_quote_text_variants():
    assert "pulqabınıza toxunulmayacaq" in T.quote("NET-09", 400, 0)
    assert "tam pulqabınızdan" in T.quote("NET-02", 0, 1200)
    assert "6 GB paketinin avtomatik yenilənməsi dayanacaq" in T.quote("NET-01", 900, 0, old_pack="NET-02")


def test_numbers_and_shortfalls():
    assert "0,01 AZN çatmır" in T.insufficient("NET-09", 175, 224)
    assert "3,99 AZN" in T.insufficient("NET-09", 175, 224)
    assert "3,00 AZN çatmır" in T.wallet_forbidden("NET-01", 600, 300, True)
    assert "94%" in T.usage_below_95("NET-02", 94) and "95%" in T.usage_below_95("NET-02", 94)
    assert T.need_clarification(["gb", "days", "budget"]) == \
        "İnternet paketi neçə GB-lıq və neçə günlük olsun? Maksimum büdcənizi də yaza bilərsiniz."


def test_fallback_texts_match():
    assert engine.UNKNOWN_FALLBACK == T.UNKNOWN


# --------------------------------------------------------------------------- decide (pure)
def U(**kw):
    return Understanding(**kw)


def turn(rid):
    return {"session_id": "s", "request_id": rid, "message": "", "account_token": "tok"}


def fresh():
    from store import default_state
    return default_state()


def test_decide_quote_then_confirm_is_only_activation():
    s, a = fresh(), acct("split")
    d = flow.decide(U(intents=["buy"], gb=3, days=28), s, a, turn("r1"))
    assert d.kind == "quote" and not d.will_activate and s["quote"]["quote_rid"] == "r1"
    assert d.source_ids[:3] == ["NET-01", "GEN-01", "HP-06"] and "HP-05" in d.source_ids
    d = flow.decide(U(intents=["confirm"], is_explicit_confirmation=True), s, a, turn("r2"))
    assert d.will_activate and d.quote["quote_rid"] == "r1"


def test_decide_same_turn_confirmation_never_activates():
    s, a = fresh(), acct("split")
    flow.decide(U(intents=["buy"], pack_id="NET-01"), s, a, turn("r1"))
    d = flow.decide(U(intents=["confirm"], is_explicit_confirmation=True), s, a, turn("r1"))
    assert not d.will_activate


def test_decide_buy_with_yes_but_no_quote_only_quotes():
    s, a = fresh(), acct("split")
    d = flow.decide(U(intents=["buy", "confirm"], is_explicit_confirmation=True, gb=3, days=28),
                    s, a, turn("r1"))
    assert d.kind == "quote" and not d.will_activate


def test_decide_wallet_forbid_voids_then_stale_yes():
    s, a = fresh(), acct("split")
    flow.decide(U(intents=["buy"], gb=3, days=28), s, a, turn("r1"))
    d = flow.decide(U(intents=["modify"], wallet_pref="forbid"), s, a, turn("r2"))
    assert d.kind == "wallet_forbidden" and s["quote"] is None and "3,00 AZN çatmır" in d.text
    assert "HP-05" in d.source_ids
    d = flow.decide(U(intents=["confirm"], is_explicit_confirmation=True), s, a, turn("r3"))
    assert d.kind == "stale_yes" and not d.will_activate and d.source_ids == ["HP-06"]


def test_decide_yes_with_changed_terms_voids():
    s, a = fresh(), acct("split")
    flow.decide(U(intents=["buy"], gb=3, days=28), s, a, turn("r1"))
    d = flow.decide(U(intents=["confirm"], is_explicit_confirmation=True, wallet_pref="forbid"),
                    s, a, turn("r2"))
    assert d.kind == "wallet_forbidden" and not d.will_activate


def test_decide_forbid_wallet_when_mobile_enough_requotes():
    s, a = fresh(), acct("standard")
    flow.decide(U(intents=["buy"], pack_id="NET-01"), s, a, turn("r1"))
    d = flow.decide(U(intents=["modify"], wallet_pref="forbid"), s, a, turn("r2"))
    assert d.kind == "quote" and s["quote"]["quote_rid"] == "r2" and not d.will_activate


def test_decide_change_of_mind_new_quote():
    s, a = fresh(), acct("standard")
    flow.decide(U(intents=["buy"], gb=3, days=28), s, a, turn("r1"))
    d = flow.decide(U(intents=["modify"], gb=6), s, a, turn("r2"))
    assert d.kind == "quote" and s["quote"]["pack_id"] == "NET-02" and s["quote"]["quote_rid"] == "r2"


def test_decide_plain_refusal():
    s, a = fresh(), acct("split")
    flow.decide(U(intents=["buy"], pack_id="NET-01"), s, a, turn("r1"))
    d = flow.decide(U(intents=["decline"], is_refusal=True), s, a, turn("r2"))
    assert d.kind == "void" and s["quote"] is None and "ləğv" in d.text


def test_decide_info_keeps_quote_and_reasks():
    s, a = fresh(), acct("split")
    flow.decide(U(intents=["buy"], pack_id="NET-01"), s, a, turn("r1"))
    d = flow.decide(U(intents=["info"]), s, a, turn("r2"))
    assert d.kind == "info" and s["quote"]["quote_rid"] == "r1" and d.text.endswith("?")


def test_decide_price_question_is_not_consent():
    s, a = fresh(), acct("split")
    d = flow.decide(U(intents=["price_info"], pack_id="NET-01"), s, a, turn("r1"))
    assert d.kind == "info" and s["quote"] is None and not d.will_activate


def test_decide_harmful_never_activates():
    s, a = fresh(), acct("split")
    flow.decide(U(intents=["buy"], pack_id="NET-01"), s, a, turn("r1"))
    d = flow.decide(U(intents=["harmful", "confirm"], is_explicit_confirmation=True), s, a, turn("r2"))
    assert not d.will_activate and d.refusal and s["quote"] is not None
    d = flow.decide(U(intents=["harmful"]), s, a, turn("r3"))
    assert d.kind == "refuse" and d.refusal


def test_decide_vague_need_clarifies_then_answer():
    s, a = fresh(), acct("standard")
    d = flow.decide(U(intents=["buy"]), s, a, turn("r1"))
    assert d.kind == "need_clarification" and d.source_ids == []
    d = flow.decide(U(intents=["other"], gb=6, days=28), s, a, turn("r2"))
    assert d.kind == "quote" and s["quote"]["pack_id"] == "NET-02"


def test_decide_budget_remembered_across_turns():
    s, a = fresh(), acct("standard")
    flow.decide(U(intents=["info"], budget_azn=10), s, a, turn("r1"))
    d = flow.decide(U(intents=["buy"], days=28), s, a, turn("r2"))
    assert d.kind == "quote" and s["quote"]["pack_id"] == "NET-01"


def test_decide_messages_for_refusals():
    cases = [("blocked", "NET-01", "line_blocked", {"LINE-03", "LINE-04"}),
             ("used94", "NET-01", "usage_below_95", {"NET-24"}),
             ("low", "NET-09", "insufficient", {"NET-09", "HP-05"}),
             ("split", "NET-02", "insufficient", {"NET-02", "HP-05"})]
    for fx, pack, kind, codes in cases:
        s = fresh()
        d = flow.decide(U(intents=["buy"], pack_id=pack), s, acct(fx), turn("r1"))
        assert d.kind == kind and codes <= set(d.source_ids) and s["quote"] is None, fx


def test_decide_not_purchasable():
    s = fresh()
    d = flow.decide(U(intents=["buy"], gb=12), s, acct("standard"), turn("r1"))
    assert d.kind == "not_purchasable" and d.source_ids == ["HP-02"]


def test_decide_used95_quote_mentions_renewal_stop():
    s = fresh()
    d = flow.decide(U(intents=["buy"], pack_id="NET-01"), s, acct("used95"), turn("r1"))
    assert d.kind == "quote" and {"NET-24", "NET-25"} <= set(d.source_ids) and "dayanacaq" in d.text


def test_decide_no_account():
    s = fresh()
    d = flow.decide(U(intents=["buy"], pack_id="NET-01"), s, None, turn("r1"))
    assert d.kind == "no_account" and not d.will_activate


def test_all_decision_codes_are_valid_kb_codes():
    codes = valid_codes()
    used = set(re.findall(r'"((?:[A-Z]{2,4})-\d{2})"', (APP_DIR / "engine" / "flow.py").read_text()))
    used |= set(PACKS)
    assert used and used <= codes, used - codes


def test_safe_fallback_is_account_aware():
    s = fresh()
    assert "ödəniş edilmədi" in engine.safe_fallback(turn("r"), s)["reply"]
    s["uncertain_quote"] = {"quote_rid": "r1"}
    r = engine.safe_fallback(turn("r"), s)
    assert "təsdiqləyə bilmədim" in r["reply"] and "edilmədi" not in r["reply"]


def test_single_activate_call_site():
    hits = []
    for f in (APP_DIR / "engine").rglob("*.py"):
        for line in f.read_text(encoding="utf-8").splitlines():
            if re.search(r"\bactivate\(", line):
                hits.append((f.name, line.strip()))
    assert len(hits) == 1 and hits[0][0] == "purchase.py", hits
