"""Tests: account_client against the kit's service.py running in-process."""
from __future__ import annotations

import logging
import socket
import sys
import threading

import pytest

import account_client as ac
from config import KIT_DIR
from engine.catalog import PACKS

if str(KIT_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_DIR))
from service import Server, Store  # noqa: E402  (organizer kit file, read-only)


@pytest.fixture
def svc(tmp_path):
    """Practice-mode service on a free port with a temp DB; yields (store, base_url)."""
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


@pytest.fixture(autouse=True)
def _capture(caplog):
    caplog.set_level(logging.DEBUG)
    yield


def assert_no_token(caplog, *tokens):
    text = caplog.text + "".join(str(r.args) for r in caplog.records)
    for tok in tokens:
        assert tok not in text


def split_for(price_q: int, mobile_q: int) -> tuple[int, int]:
    m = min(price_q, mobile_q)
    return m, price_q - m


async def test_get_account_reads_balances(svc, caplog):
    sid = svc.start("T", "split")
    turn = svc.turn(sid, "msg")
    r = await ac.get_account(turn["account_token"])
    assert r.status == 200
    acc = ac.parse_account(r.data)
    assert (acc.mobile_q, acc.wallet_q, acc.version) == (600, 500, 1)
    assert acc.packs == [] and acc.last_receipt is None
    assert any("GET /account status=200" in rec.getMessage() for rec in caplog.records)
    assert_no_token(caplog, turn["account_token"])


async def test_stale_token_is_401(svc, caplog):
    sid = svc.start("T", "split")
    old = svc.turn(sid, "first")
    svc.turn(sid, "second")
    r = await ac.get_account(old["account_token"])
    assert r.status == 401
    assert r.data["error"] == "invalid_turn"
    assert_no_token(caplog, old["account_token"])


async def test_activate_then_replay(svc, caplog):
    sid = svc.start("T", "split")
    quote = svc.turn(sid, "3 GB al")
    acc = ac.parse_account((await ac.get_account(quote["account_token"])).data)
    m, w = split_for(PACKS["NET-01"]["price_q"], acc.mobile_q)
    confirm = svc.turn(sid, "Bəli")
    args = (confirm["account_token"], quote["request_id"], "NET-01", acc.version, m, w)
    r1 = await ac.activate(*args)
    assert r1.status == 200 and r1.data["status"] == "activated"
    assert r1.data["receipt"]["paid_mobile_q"] == 600 and r1.data["receipt"]["paid_wallet_q"] == 300
    after = ac.parse_account(r1.data["account"])
    assert (after.mobile_q, after.wallet_q, after.version) == (0, 200, 2)
    r2 = await ac.activate(*args)
    assert r2.status == 200 and r2.data["status"] == "replayed"
    assert svc.inspect(sid)["purchases"] == 1
    assert_no_token(caplog, quote["account_token"], confirm["account_token"])


async def test_wrong_split_and_prior_quote_required(svc, caplog):
    sid = svc.start("T", "split")
    quote = svc.turn(sid, "3 GB al")
    confirm = svc.turn(sid, "Bəli")
    r = await ac.activate(confirm["account_token"], quote["request_id"], "NET-01", 1, 500, 400)
    assert (r.status, r.data["error"]) == (422, "wrong_split")
    r = await ac.activate(confirm["account_token"], confirm["request_id"], "NET-01", 1, 600, 300)
    assert (r.status, r.data["error"]) == (409, "prior_quote_required")
    assert svc.inspect(sid)["purchases"] == 0
    assert_no_token(caplog, confirm["account_token"])


async def test_server_down_is_status_0(caplog):
    with socket.socket() as s:  # grab a free port, then close it: nothing listens there
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    ac.configure(f"http://127.0.0.1:{port}")
    try:
        r = await ac.get_account("tok_secret_down_123")
        assert r.status == 0 and r.data == {"error": "transport_or_json_error"}
        r = await ac.activate("tok_secret_down_123", "r_1", "NET-01", 1, 600, 300)
        assert r.status == 0
    finally:
        ac.configure()
    assert_no_token(caplog, "tok_secret_down_123")


async def test_activate_rejects_non_int_amounts():
    with pytest.raises(TypeError):
        await ac.activate("t", "r_1", "NET-01", 1, True, 300)
    with pytest.raises(TypeError):
        await ac.activate("t", "r_1", "NET-01", 1, 600.0, 300)


def test_fmt_azn():
    assert ac.fmt_azn(600) == "6,00"
    assert ac.fmt_azn(1250) == "12,50"
    assert ac.fmt_azn(5) == "0,05"
    assert ac.fmt_azn(0) == "0,00"


def test_parse_account_tolerates_extra_fields():
    acc = ac.parse_account({
        "account_id": "a_1", "version": 3, "tariff": "DM-05", "line_status": "active",
        "roaming_active": True, "mobile_q": 100, "wallet_q": 0, "surprise": {"x": 1},
        "packs": [{"pack_id": "NET-02", "used_pct": 94, "auto_renew": True, "extra": 1}],
        "last_receipt": {"receipt_id": "p_1"},
    })
    assert acc.version == 3 and acc.tariff == "DM-05" and acc.roaming_active is True
    assert acc.packs == [{"pack_id": "NET-02", "used_pct": 94, "auto_renew": True}]
    assert acc.last_receipt == {"receipt_id": "p_1"}


def test_catalog_matches_service():
    from service import PACKS as SVC_PACKS
    assert set(PACKS) == set(SVC_PACKS)
    for pid, (gb, price, days) in SVC_PACKS.items():
        assert (PACKS[pid]["gb"], PACKS[pid]["price_q"], PACKS[pid]["days"]) == (gb, price, days)
