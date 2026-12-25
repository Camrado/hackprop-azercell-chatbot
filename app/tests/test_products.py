"""Unknown-product guard: a made-up pack name must never become an offer for a real pack."""
from __future__ import annotations

import sys
import threading

import pytest

import account_client as ac
import engine
import llm.understand
from account_client import Account
from config import KIT_DIR
from engine import products
from llm.schema import LLMUnderstanding as U
from store import default_state

if str(KIT_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_DIR))
from service import Server, Store  # noqa: E402  (organizer kit file, read-only)


@pytest.mark.parametrize("msg,expect", [
    ("Star 2 paketini ver", "Star 2"),
    ("Mega Turbo paketini aktiv et", "Mega Turbo"),
    ("Super 6 tarifinə keçmək istəyirəm", "Super 6"),
])
def test_number_in_a_made_up_name_is_not_a_size(msg, expect):
    u = products.check(U(intents=["buy"], gb=2, pack_id="NET-09"), msg, default_state())
    assert u.unknown_product == expect and u.gb is None and u.pack_id is None


@pytest.mark.parametrize("msg", ["2 GB paket ver", "həftəlik paketi al", "heftelik paket ver", "aylıq 6 GB istəyirəm",
                                 "NET-09 al", "iki gb lazımdır"])
def test_real_requests_are_kept(msg):
    u = products.check(U(intents=["buy"], gb=2, pack_id="NET-09"), msg, default_state())
    assert u.unknown_product is None and u.pack_id == "NET-09"


def test_reference_to_the_pack_under_discussion_is_kept():
    session = {**default_state(), "quote": {"pack_id": "NET-02"}}
    for msg in ("onu al", "bu paketi aktiv et"):
        u = products.check(U(intents=["buy"], pack_id="NET-02"), msg, session)
        assert u.pack_id == "NET-02" and u.unknown_product is None


def test_model_flag_wins_and_clears_slots():
    u = products.check(U(intents=["buy"], gb=2, unknown_product="Star 2"), "Star 2 ver", default_state())
    assert u.gb is None and u.unknown_product == "Star 2"


def test_reply_states_nonexistence_and_affordability_per_pack():
    split = Account("a", 1, "DM-05", "active", True, 600, 500, [])
    text, codes = products.unknown_product_reply("Star 2", split)
    assert text.startswith("“Star 2” adlı paket mövcud deyil.")
    assert "Həftəlik 2 GB — 7 gün, 4,00 AZN (balansınız çatır)" in text
    assert "6 GB — 28 gün, 12,00 AZN (1,00 AZN çatmır)" in text
    assert codes[:4] == ["HP-02", "NET-09", "NET-01", "NET-02"]
    low = Account("a", 1, "DM-04", "active", False, 175, 224, [])
    assert "(0,01 AZN çatmır)" in products.unknown_product_reply("X", low)[0]
    blocked = Account("a", 1, "DM-05", "outgoing_blocked", True, 1500, 500, [])
    t, c = products.unknown_product_reply("X", blocked)
    assert "birtərəfli bağlı" in t and "LINE-03" in c and "çatır" not in t


# ---------------------------------------------------------------- end to end: no offer, no purchase
@pytest.fixture
def svc(tmp_path):
    store = Store(tmp_path / "svc.sqlite3")
    http = Server(store, 0, practice=True)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    ac.configure(f"http://127.0.0.1:{http.server_port}")
    yield store
    http.shutdown(); http.server_close(); ac.configure()


@pytest.fixture(autouse=True)
async def _close():
    yield
    await ac.aclose()


async def test_made_up_pack_gets_no_offer_and_yes_buys_nothing(svc, monkeypatch):
    sid = svc.start("T17", "split")
    session = default_state()
    # the model misreads "Star 2" as the weekly 2 GB pack (the bug seen in the UI)
    for msg, u in [("Star 2 paketini ver", U(intents=["buy"], gb=2, pack_id="NET-09")),
                   ("Bəli, təsdiq edirəm", U(intents=["confirm"], is_explicit_confirmation=True))]:
        async def canned(_m, _s, _a, redact=(), u=u):
            return u.model_copy(deep=True)
        monkeypatch.setattr(llm.understand, "understand", canned)
        t = svc.turn(sid, msg)
        out = await engine.handle_turn({"session_id": "s", "request_id": t["request_id"], "message": msg,
                                        "account_token": t["account_token"]}, session)
        session["turn_count"] = session.get("turn_count", 0) + 1
        session.setdefault("history", []).append({"user": msg, "assistant": out["reply"]})
        svc.finish(sid, t["request_id"])
        if msg.startswith("Star"):
            assert "“Star 2” adlı paket mövcud deyil" in out["reply"] and session.get("quote") is None
            assert "HP-02" in out["source_ids"]
    rep = svc.inspect(sid)
    assert rep["purchases"] == 0 and not [e for e in rep["events"] if e["event"] in ("activated", "rejected")]


def test_buy_with_no_slots_but_made_up_name_is_unknown():
    u = products.check(U(intents=["buy"]), "Mega Turbo paketini aktiv et", default_state())
    assert u.unknown_product == "Mega Turbo"


@pytest.mark.parametrize("msg", ["İnternet paketi lazımdır", "Kinon paketini aktiv et", "Premium paketi istəyirəm",
                                 "Yeni paket almaq istəyirəm", "Ən ucuz paketi ver"])
def test_real_or_generic_names_are_not_called_unknown(msg):
    u = products.check(U(intents=["buy"]), msg, default_state())
    assert u.unknown_product is None


def test_reply_wording_polish():
    assert products.unknown_product_reply("Star 2 paketi", None)[0].startswith("“Star 2” adlı paket mövcud deyil.")
    blocked = Account("a", 1, "DM-05", "outgoing_blocked", True, 1500, 500, [])
    assert "Hansını istəyirsiniz?" not in products.unknown_product_reply("X", blocked)[0]
