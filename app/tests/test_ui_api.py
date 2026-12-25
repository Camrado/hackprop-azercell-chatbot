"""Backend tests: /ui/* demo routes. The LLM is blocked (conftest), so understanding comes from the
regex fallback / fast paths — enough for a split purchase. The kit service runs in-process."""
from __future__ import annotations

import dataclasses
import re
import sys
import threading

import httpx
import pytest

import account_client as ac
import main
from config import KIT_DIR

if str(KIT_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_DIR))
from service import Server, Store  # noqa: E402  (organizer kit file, read-only)


def _serve(tmp_path, practice: bool):
    store = Store(tmp_path / f"svc_{practice}.sqlite3")
    http = Server(store, 0, practice=practice)
    t = threading.Thread(target=http.serve_forever, daemon=True)
    t.start()
    ac.configure(f"http://127.0.0.1:{http.server_port}")
    return http, t


@pytest.fixture
def svc(tmp_path):
    http, t = _serve(tmp_path, practice=True)
    yield http
    http.shutdown(); http.server_close(); t.join(); ac.configure()


@pytest.fixture
async def client(tmp_path, monkeypatch):
    tokens: list[str] = []
    real = ac.practice_post

    async def spy(route, body):  # remember every token the server received, to prove none leaks
        res = await real(route, body)
        if isinstance(res.data.get("account_token"), str):
            tokens.append(res.data["account_token"])
        return res

    monkeypatch.setattr(ac, "practice_post", spy)
    app = main.create_app(str(tmp_path / "app.sqlite3"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        c.tokens = tokens  # type: ignore[attr-defined]
        yield c
    await ac.aclose()


def no_token(resp: httpx.Response, tokens: list[str]) -> bool:
    text = resp.text
    return "account_token" not in text and not any(t in text for t in tokens)


async def test_split_purchase_through_ui_never_exposes_token(svc, client):
    r1 = await client.post("/ui/message", json={"fixture": "split", "message": "3 GB aylıq paket istəyirəm"})
    assert r1.status_code == 200 and no_token(r1, client.tokens)
    d1 = r1.json()
    assert set(d1) == {"session_id", "reply", "sources", "account", "quote", "lang", "latency_ms"}
    assert d1["quote"] == {"pack_id": "NET-01", "gb": 3, "days": 28, "price_q": 900, "mobile_q": 600, "wallet_q": 300}
    assert d1["account"]["mobile_q"] == 600 and d1["account"]["tariff_name"] == "DigiMax 10 GB"
    assert any(s["code"] == "NET-01" and s["title"] and s["text"] for s in d1["sources"])

    r2 = await client.post("/ui/message", json={"session_id": d1["session_id"], "message": "Bəli, təsdiq edirəm"})
    d2 = r2.json()
    assert r2.status_code == 200 and no_token(r2, client.tokens)
    assert d2["quote"] is None and "aktivləşdirildi" in d2["reply"]
    assert (d2["account"]["mobile_q"], d2["account"]["wallet_q"]) == (0, 200)
    assert d2["account"]["packs"] == [{"pack_id": "NET-01", "used_pct": 0, "auto_renew": True}]

    rep = await client.post("/ui/report", json={"session_id": d1["session_id"]})
    st = rep.json()
    assert rep.status_code == 200 and no_token(rep, client.tokens)
    assert st["purchases"] == 1 and (st["state"]["mobile_q"], st["state"]["wallet_q"]) == (0, 200)


async def test_fixtures_list(client):
    r = await client.get("/ui/fixtures")
    names = [f["name"] for f in r.json()]
    assert r.status_code == 200 and len(names) == 12 and names[0] == "standard"
    assert all(set(f) == {"name", "label", "description"} for f in r.json())  # seeds stay server-side


async def test_unknown_fixture_and_bad_body(svc, client):
    r = await client.post("/ui/message", json={"fixture": "nope", "message": "salam"})
    assert r.status_code == 400 and r.json()["error"] == "invalid_request"
    r = await client.post("/ui/message", json={"fixture": "split", "message": ""})
    assert r.status_code == 422


async def test_unknown_session(svc, client):
    r = await client.post("/ui/message", json={"session_id": "s_missing", "message": "salam"})
    assert r.status_code == 404 and r.json()["error"] == "session_not_found"


async def test_event_mode_service_gives_practice_notice(tmp_path, client):
    http, t = _serve(tmp_path, practice=False)  # organizer-like service: /practice/* are 404
    try:
        r = await client.post("/ui/message", json={"fixture": "split", "message": "salam"})
        assert r.status_code == 503 and r.json()["error"] == "practice_unavailable"
    finally:
        http.shutdown(); http.server_close(); t.join(); ac.configure()


async def test_lang_is_remembered(svc, client):
    d = (await client.post("/ui/message", json={"fixture": "standard", "message": "salam"})).json()
    r = await client.post("/ui/lang", json={"session_id": d["session_id"], "lang": "en"})
    assert r.json()["lang"] == "en"
    d2 = (await client.post("/ui/message", json={"session_id": d["session_id"], "message": "hello"})).json()
    assert d2["lang"] == "en"


async def test_ui_routes_absent_without_practice_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, PRACTICE_MODE=False))
    app = main.create_app(str(tmp_path / "app2.sqlite3"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/ui/fixtures")).status_code == 404
        r = await c.post("/chat", json={"session_id": "s", "request_id": "r", "message": "salam",
                                        "account_token": "tok_123456789"})
        assert r.status_code == 200  # /chat unaffected


async def test_ui_uses_practice_url_while_hp_url_is_event_service(tmp_path, client, monkeypatch):
    """HP_URL = organizer-like event service (no /practice); PRACTICE_URL = practice service.
    The demo UI works through PRACTICE_URL, while /chat keeps using HP_URL."""
    import ui_api
    from service import Server as _S, Store as _St
    pstore = _St(tmp_path / "practice.sqlite3")
    phttp = _S(pstore, 0, practice=True)
    pt = threading.Thread(target=phttp.serve_forever, daemon=True); pt.start()
    ehttp, et = _serve(tmp_path, practice=False)  # configure(): HP_URL -> event service
    practice_url = f"http://127.0.0.1:{phttp.server_port}"
    monkeypatch.setattr(ui_api, "settings", dataclasses.replace(ui_api.settings, PRACTICE_URL=practice_url))
    try:
        event_url = ac.current_base_url()
        assert event_url != practice_url
        r1 = await client.post("/ui/message", json={"fixture": "split", "message": "3 GB aylıq paket istəyirəm"})
        assert r1.status_code == 200 and no_token(r1, client.tokens)
        d1 = r1.json()
        assert d1["account"]["mobile_q"] == 600
        r2 = await client.post("/ui/message", json={"session_id": d1["session_id"], "message": "Bəli, təsdiq edirəm"})
        assert r2.status_code == 200 and (r2.json()["account"]["mobile_q"], r2.json()["account"]["wallet_q"]) == (0, 200)
        rep = await client.post("/ui/report", json={"session_id": d1["session_id"]})
        assert rep.status_code == 200 and rep.json()["purchases"] == 1
        # outside UI requests the base URL is still HP_URL (graded /chat path)
        assert ac.current_base_url() == event_url
        with ac.base_url_override(practice_url):
            assert ac.current_base_url() == practice_url
        assert ac.current_base_url() == event_url
        with ac.base_url_override(""):  # empty PRACTICE_URL = unchanged behaviour
            assert ac.current_base_url() == event_url
    finally:
        ehttp.shutdown(); ehttp.server_close(); et.join()
        phttp.shutdown(); phttp.server_close(); pt.join(); ac.configure()
