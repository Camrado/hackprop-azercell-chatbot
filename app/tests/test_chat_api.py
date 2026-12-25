"""Tests for the /chat HTTP shell."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

import engine
from chat_api import INVALID_REPLY
from main import create_app


def body(sid="s_1", rid="r_1", message="Salam", token="tok_secret_123456"):
    return {"session_id": sid, "request_id": rid, "message": message, "account_token": token}


@pytest.fixture
def app(tmp_path):
    return create_app(str(tmp_path / "test.sqlite3"))


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_valid_body_returns_reply_and_sources(client):
    r = await client.post("/chat", json=body())
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert "utf-8" in r.headers["content-type"]
    assert r.headers["cache-control"] == "no-store"
    data = r.json()
    assert set(data) == {"reply", "source_ids"}
    assert isinstance(data["reply"], str) and data["reply"].strip()
    assert isinstance(data["source_ids"], list)


async def test_idempotent_retry_calls_engine_once(client, monkeypatch):
    calls = 0

    async def counting(turn, session):
        nonlocal calls
        calls += 1
        return {"reply": f"cavab {calls}", "source_ids": ["NET-01"]}

    monkeypatch.setattr(engine, "handle_turn", counting)
    r1 = await client.post("/chat", json=body(token="tok_a_111111"))
    r2 = await client.post("/chat", json=body(token="tok_b_222222"))  # retry, new token
    assert r1.status_code == r2.status_code == 200
    assert r1.content == r2.content
    assert calls == 1


async def test_concurrent_duplicate_waits_and_returns_stored(client, monkeypatch):
    calls = 0

    async def slow(turn, session):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.2)
        return {"reply": "bir dəfə", "source_ids": []}

    monkeypatch.setattr(engine, "handle_turn", slow)
    rs = await asyncio.gather(*[client.post("/chat", json=body(rid="dup")) for _ in range(3)])
    assert {r.content for r in rs} == {rs[0].content}
    assert calls == 1


async def test_sessions_concurrent_same_session_serialized(client, monkeypatch):
    active: dict[str, int] = {}
    max_same = 0
    running = 0
    max_running = 0

    async def tracked(turn, session):
        nonlocal max_same, running, max_running
        sid = turn["session_id"]
        active[sid] = active.get(sid, 0) + 1
        running += 1
        max_same = max(max_same, active[sid])
        max_running = max(max_running, running)
        await asyncio.sleep(0.1)
        active[sid] -= 1
        running -= 1
        return {"reply": f"ok {sid} {turn['request_id']}", "source_ids": []}

    monkeypatch.setattr(engine, "handle_turn", tracked)
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    rs = await asyncio.gather(*[client.post("/chat", json=body(sid=f"s_{i}", rid="r_1"))
                                for i in range(10)])
    elapsed = loop.time() - t0
    assert all(r.status_code == 200 for r in rs)
    assert max_running > 1 and elapsed < 0.9  # different sessions run in parallel

    rs = await asyncio.gather(*[client.post("/chat", json=body(sid="same", rid=f"r_{i}"))
                                for i in range(5)])
    assert all(r.status_code == 200 for r in rs)
    assert max_same == 1  # same session never runs two turns at once


async def test_history_kept_in_session(app, client):
    for i in range(3):
        await client.post("/chat", json=body(sid="h", rid=f"r_{i}", message=f"m{i}"))
    state = app.state.store.load_session("h")
    assert state["turn_count"] == 3
    assert [h["user"] for h in state["history"]] == ["m0", "m1", "m2"]
    assert "tok_secret_123456" not in json.dumps(state)


@pytest.mark.parametrize("raw", [
    b"not json", b"[]", b"{}", b'{"session_id":"s","request_id":"r","message":"x"}',
    b'{"session_id":"s","request_id":"r","message":"   ","account_token":"t"}',
    b'{"session_id":1,"request_id":"r","message":"x","account_token":"t"}',
    b"\xff\xfe", b'{"message":"' + b"a" * 70000 + b'"}',
])
async def test_garbage_body_returns_200_fallback(client, raw):
    r = await client.post("/chat", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 200
    assert r.json() == {"reply": INVALID_REPLY, "source_ids": []}


async def test_engine_exception_and_timeout_return_fallback(client, monkeypatch):
    async def boom(turn, session):
        raise RuntimeError("x")

    monkeypatch.setattr(engine, "handle_turn", boom)
    r = await client.post("/chat", json=body(rid="e1"))
    assert r.status_code == 200 and r.json() == {"reply": engine.FALLBACK_REPLY, "source_ids": []}

    import dataclasses

    import chat_api
    monkeypatch.setattr(chat_api, "settings",
                        dataclasses.replace(chat_api.settings, TURN_DEADLINE_S=0.05))

    async def hang(turn, session):
        await asyncio.sleep(5)

    monkeypatch.setattr(engine, "handle_turn", hang)
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    r = await client.post("/chat", json=body(rid="e2"))
    assert loop.time() - t0 < 1
    assert r.status_code == 200 and r.json()["reply"] == engine.FALLBACK_REPLY


async def test_token_never_in_response(client, monkeypatch):
    async def echo(turn, session):
        return {"reply": f"Sizin tokeniniz: {turn['account_token']}. {turn['message']}",
                "source_ids": ["NET-01"]}

    monkeypatch.setattr(engine, "handle_turn", echo)
    token = "tok_ZXCV_9876543210"
    r = await client.post("/chat", json=body(rid="t1", token=token, message=f"token {token}"))
    assert r.status_code == 200
    assert token not in r.text
    assert r.json()["source_ids"] == []


async def test_unknown_codes_removed_and_deduped(client, monkeypatch):
    async def codes(turn, session):
        return {"reply": "Məlumat", "source_ids": ["NET-01", "FAKE-99", "NET-01", 5, "HP-05",
                                                   " GEN-01 "]}

    monkeypatch.setattr(engine, "handle_turn", codes)
    r = await client.post("/chat", json=body(rid="c1"))
    assert r.json()["source_ids"] == ["NET-01", "HP-05", "GEN-01"]


async def test_bad_engine_output_is_sanitized(client, monkeypatch):
    async def bad(turn, session):
        return {"reply": "", "source_ids": "NET-01"}

    monkeypatch.setattr(engine, "handle_turn", bad)
    r = await client.post("/chat", json=body(rid="b1"))
    data = r.json()
    assert data["reply"] and data["source_ids"] == []


async def test_long_reply_truncated(client, monkeypatch):
    async def long(turn, session):
        return {"reply": "söz " * 1000, "source_ids": []}

    monkeypatch.setattr(engine, "handle_turn", long)
    r = await client.post("/chat", json=body(rid="l1"))
    assert len(r.json()["reply"]) <= 1201


async def test_health_and_index(client):
    r = await client.get("/health")
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True
    assert body["llm_profile"] in ("fast", "smart") and body["llm_model"]
    assert "sk-" not in r.text
    r = await client.get("/")
    assert r.status_code == 200 and "HackProp" in r.text
