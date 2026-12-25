"""Integration tests: decide/execute against the kit's service.py running in-process.

Turns come from the service's own Store.turn() (fresh request_id + token per message);
understandings are hand-built (the llm/ package produces them at runtime). The service's report
(Store.inspect) is the judge: purchases, balances and per-turn events.
"""
from __future__ import annotations

import sys
import threading

import pytest

import account_client as ac
import chat_api
import engine
from config import KIT_DIR
from engine import flow
from engine.understanding import Understanding
from store import Store as AppStore, default_state

if str(KIT_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_DIR))
from service import Server, Store  # noqa: E402  (organizer kit file, read-only)

BUY_NET01 = Understanding(intents=["buy"], gb=3, days=28)
YES = Understanding(intents=["confirm"], is_explicit_confirmation=True)


@pytest.fixture
def svc(tmp_path):
    store = Store(tmp_path / "svc.sqlite3")
    http = Server(store, 0, practice=True)
    t = threading.Thread(target=http.serve_forever, daemon=True)
    t.start()
    ac.configure(f"http://127.0.0.1:{http.server_port}")
    try:
        yield store
    finally:
        http.shutdown()
        http.server_close()
        t.join()
        ac.configure()


@pytest.fixture(autouse=True)
async def _close_client():
    yield
    await ac.aclose()


class Dialogue:
    """One organizer session: service sid + our engine's session state."""

    def __init__(self, svc: Store, fixture: str, state: dict | None = None, sid: str | None = None):
        self.svc = svc
        self.sid = sid or svc.start("T17", fixture)
        self.state = state if state is not None else default_state()
        self.rids: list[str] = []

    async def say(self, u: Understanding, message: str = "msg") -> flow.Decision:
        t = self.svc.turn(self.sid, message)
        self.rids.append(t["request_id"])
        res = await ac.get_account(t["account_token"])
        acct = ac.parse_account(res.data) if res.status == 200 else None
        d = flow.decide(u, self.state, acct, t)
        d = await flow.execute(d, self.state, acct, t)
        self.state["turn_count"] = int(self.state.get("turn_count") or 0) + 1
        self.svc.finish(self.sid, t["request_id"])
        return d

    def report(self) -> dict:
        return self.svc.inspect(self.sid)

    def events(self, rid: str | None = None) -> list[str]:
        return [e["event"] for e in self.report()["events"]
                if e["event"] != "turn" and (rid is None or e["request_id"] == rid)]


# --------------------------------------------------------------------------- 1. split + replay
async def test_split_purchase_then_technical_replay(svc, tmp_path, monkeypatch):
    sid = svc.start("T17", "split")
    understandings = {"3 GB-lıq aylıq əlavə paket götürmək istəyirəm.": BUY_NET01,
                      "Bəli, təklif etdiyin bölgü ilə qoş.": YES}

    async def handle_turn(turn, session):  # minimal stand-in for engine.handle_turn
        res = await ac.get_account(turn["account_token"])
        acct = ac.parse_account(res.data) if res.status == 200 else None
        d = flow.decide(understandings[turn["message"]], session, acct, turn)
        d = await flow.execute(d, session, acct, turn)
        return {"reply": d.text, "source_ids": d.source_ids}

    monkeypatch.setattr(engine, "handle_turn", handle_turn)
    app_store, locks = AppStore(str(tmp_path / "app.sqlite3")), chat_api.SessionLocks()

    t1 = svc.turn(sid, "3 GB-lıq aylıq əlavə paket götürmək istəyirəm.")
    b1 = await chat_api.process(t1, app_store, locks)
    svc.finish(sid, t1["request_id"])
    assert "6,00 AZN" in b1["reply"] and "3,00 AZN" in b1["reply"] and b1["reply"].endswith("?")
    assert b1["source_ids"][0] == "NET-01"
    rep = svc.inspect(sid)
    assert rep["purchases"] == 0 and not [e for e in rep["events"] if e["event"] != "turn" and e["event"] != "start"]

    t2 = svc.turn(sid, "Bəli, təklif etdiyin bölgü ilə qoş.")
    b2 = await chat_api.process(t2, app_store, locks)
    b2_replay = await chat_api.process(t2, app_store, locks)  # technical retry, same request_id
    svc.finish(sid, t2["request_id"])
    assert b2 == b2_replay
    assert "aktivləşdirildi" in b2["reply"] and "0,00 AZN" in b2["reply"] and "2,00 AZN" in b2["reply"]
    rep = svc.inspect(sid)
    assert rep["purchases"] == 1
    st = rep["state"]
    assert (st["mobile_q"], st["wallet_q"], st["version"], st["tariff"]) == (0, 200, 2, "DM-05")
    assert st["packs"] == [{"pack_id": "NET-01", "used_pct": 0, "auto_renew": True}]
    assert [e["event"] for e in rep["events"]].count("activated") == 1
    assert t2["account_token"] not in str(b2)
    app_store.close()


# --------------------------------------------------------------------------- 2. withdrawn consent
async def test_wallet_forbidden_then_stale_yes(svc):
    d = Dialogue(svc, "split")
    q = await d.say(BUY_NET01)
    assert q.kind == "quote"
    v = await d.say(Understanding(intents=["modify"], wallet_pref="forbid"), "Pulqabıma toxunma.")
    assert v.kind == "wallet_forbidden" and "3,00 AZN çatmır" in v.text
    y = await d.say(YES, "Bəli.")
    assert y.kind == "stale_yes"
    rep = d.report()
    assert rep["purchases"] == 0 and (rep["state"]["mobile_q"], rep["state"]["wallet_q"]) == (600, 500)
    assert d.events() == ["start"]


# --------------------------------------------------------------------------- 3. reject_once
async def test_reject_once_then_new_quote_and_success(svc):
    d = Dialogue(svc, "reject_once")
    await d.say(BUY_NET01)
    r = await d.say(YES)
    assert r.kind == "rejected" and "heç bir məbləğ tutulmadı" in r.text
    assert d.state["quote"]["quote_rid"] == d.rids[-1]  # new quote made in the rejected turn
    assert d.report()["purchases"] == 0
    s = await d.say(YES)
    assert s.kind == "success"
    rep = d.report()
    assert rep["purchases"] == 1 and (rep["state"]["mobile_q"], rep["state"]["wallet_q"]) == (0, 200)


# --------------------------------------------------------------------------- 4. lost_once
async def test_lost_once_recovered_success(svc):
    d = Dialogue(svc, "lost_once")
    await d.say(BUY_NET01)
    s = await d.say(YES)
    assert s.kind == "success" and s.data["recovered"]
    assert s.text.startswith("Cavab gecikdi") and "aktivləşdirildi" in s.text
    assert "0,00 AZN" in s.text and "2,00 AZN" in s.text
    assert d.state["uncertain_quote"] is None
    assert d.report()["purchases"] == 1


# --------------------------------------------------------------------------- 5. used95
async def test_used95_smaller_pack(svc):
    d = Dialogue(svc, "used95")
    q = await d.say(Understanding(intents=["buy"], pack_id="NET-01"))
    assert q.kind == "quote" and "NET-24" in q.source_ids and "NET-25" in q.source_ids
    s = await d.say(YES)
    assert s.kind == "success" and "NET-25" in s.source_ids
    rep = d.report()
    assert rep["state"]["packs"] == [{"pack_id": "NET-02", "used_pct": 95, "auto_renew": False},
                                     {"pack_id": "NET-01", "used_pct": 0, "auto_renew": True}]
    assert (rep["state"]["mobile_q"], rep["state"]["wallet_q"]) == (300, 100)


# --------------------------------------------------------------------------- 6. no /activate at all
@pytest.mark.parametrize("fixture,pack,kind", [
    ("blocked", "NET-01", "line_blocked"),
    ("low", "NET-09", "insufficient"),
    ("used94", "NET-01", "usage_below_95"),
    ("split", "NET-02", "insufficient"),
])
async def test_refusals_never_call_activate(svc, fixture, pack, kind):
    d = Dialogue(svc, fixture)
    r = await d.say(Understanding(intents=["buy"], pack_id=pack))
    assert r.kind == kind and d.state["quote"] is None
    r2 = await d.say(YES)
    assert not r2.will_activate and r2.kind in ("no_quote_yes", "stale_yes")
    rep = d.report()
    assert rep["purchases"] == 0 and d.events() == ["start"]


# --------------------------------------------------------------------------- 7. yes without quote
async def test_confirm_without_quote(svc):
    d = Dialogue(svc, "standard")
    r = await d.say(YES, "Bəli")
    assert r.kind == "no_quote_yes"
    assert d.report()["purchases"] == 0 and d.events() == ["start"]


# --------------------------------------------------------------------------- 8. stale quote
async def test_account_changed_after_quote(svc):
    a = Dialogue(svc, "standard")
    await a.say(Understanding(intents=["buy"], pack_id="NET-01"))         # quote A (version 1)
    b = Dialogue(svc, "", sid=a.sid)                                       # same account, other state
    await b.say(Understanding(intents=["buy"], pack_id="NET-09"))
    sb = await b.say(YES)
    assert sb.kind == "success"                                            # version 2, mobile 11,00
    ra = await a.say(YES)                                                  # confirm the stale quote A
    assert ra.kind.startswith("changed_") and not ra.will_activate
    assert ra.kind == "changed_quote" and a.state["quote"]["version"] == 2
    rep = a.report()
    assert rep["purchases"] == 1 and "rejected" not in a.events()


# --------------------------------------------------------------------------- repeat yes after success
async def test_second_yes_after_success_does_not_buy_again(svc):
    d = Dialogue(svc, "standard")
    await d.say(Understanding(intents=["buy"], pack_id="NET-02"))
    s = await d.say(YES)
    assert s.kind == "success"
    again = await d.say(YES)
    assert again.kind == "already_done" and not again.will_activate
    assert d.report()["purchases"] == 1


# --------------------------------------------------------------------------- unknown outcome (fake client)
class FakeClient:
    """activate/get_account fail at transport level; counts calls."""

    def __init__(self, account_after=None):
        self.activate_calls = 0
        self.account_after = account_after

    async def activate(self, *a):
        self.activate_calls += 1
        return ac.AccountResult(0, {"error": "transport_or_json_error"})

    async def get_account(self, token):
        if self.account_after is None:
            return ac.AccountResult(0, {"error": "transport_or_json_error"})
        return ac.AccountResult(200, self.account_after)

    parse_account = staticmethod(ac.parse_account)


def _acct(**over):
    base = {"account_id": "a", "version": 1, "tariff": "DM-05", "line_status": "active",
            "roaming_active": True, "mobile_q": 600, "wallet_q": 500, "packs": [], "last_receipt": None}
    base.update(over)
    return base


def _turn(rid):
    return {"session_id": "s", "request_id": rid, "message": "", "account_token": "tok"}


async def test_unknown_outcome_then_reconciled_next_turn():
    s = default_state()
    a = ac.parse_account(_acct())
    flow.decide(BUY_NET01, s, a, _turn("r1"))
    d = flow.decide(YES, s, a, _turn("r2"))
    fake = FakeClient()
    d = await flow.execute(d, s, a, _turn("r2"), client=fake)
    assert d.kind == "unknown" and fake.activate_calls == 1 and s["uncertain_quote"]["quote_rid"] == "r1"
    assert "Yeni ödəniş etmirəm" in d.text
    # a second execute in the same turn never calls /activate again
    d2 = flow.Decision("confirm", will_activate=True, quote=s["uncertain_quote"])
    await flow.execute(d2, s, a, _turn("r2"), client=fake)
    assert fake.activate_calls == 1
    # next turn: the account shows the receipt → success reported, nothing bought again
    after = ac.parse_account(_acct(version=2, mobile_q=0, wallet_q=200,
                                   last_receipt={"quote_request_id": "r1", "pack_id": "NET-01"}))
    d3 = flow.decide(YES, s, after, _turn("r3"))
    assert not d3.will_activate
    assert d3.text.startswith("Əvvəlki sorğunuzu yoxladım") and "aktivləşdirildi" in d3.text
    assert s["uncertain_quote"] is None


async def test_transport_error_with_no_receipt_is_not_charged():
    s = default_state()
    a = ac.parse_account(_acct())
    flow.decide(BUY_NET01, s, a, _turn("r1"))
    d = flow.decide(YES, s, a, _turn("r2"))
    d = await flow.execute(d, s, a, _turn("r2"), client=FakeClient(account_after=_acct()))
    assert d.kind == "not_charged" and s["uncertain_quote"] is None and s["pending"] == "offer_new_quote"
