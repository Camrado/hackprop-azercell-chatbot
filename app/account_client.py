"""Async client for the organizers' account service (GET /account, POST /activate).

The account_token is only ever placed in the Authorization header: it is never
logged, stored or returned. HP_URL comes from config (environment), never from
a user message.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from config import settings

log = logging.getLogger("account_client")

MAX_REPLY_BYTES = 262_144  # same cap as the kit's hp_client.py
TRANSPORT_ERROR = {"error": "transport_or_json_error"}


@dataclass
class AccountResult:
    status: int  # 0 = transport error / timeout / non-JSON
    data: dict


@dataclass
class Account:
    account_id: str
    version: int
    tariff: str
    line_status: str
    roaming_active: bool
    mobile_q: int
    wallet_q: int
    packs: list[dict] = field(default_factory=list)
    last_receipt: dict | None = None


# --------------------------------------------------------------------------- client
_base_url: str = settings.HP_URL
# Per-request base URL for the demo UI (/ui/*): set only by base_url_override(); /chat never sets it,
# so graded traffic always goes to HP_URL. A ContextVar is per request/task, so concurrent /chat
# requests are unaffected while a UI request runs.
_override: contextvars.ContextVar[str | None] = contextvars.ContextVar("hp_base_override", default=None)
# one shared AsyncClient per (base URL, event loop)
_clients: dict[str, tuple[httpx.AsyncClient, asyncio.AbstractEventLoop]] = {}


def configure(base_url: str | None = None) -> None:
    """Point the client at another base URL (tests). Drops the current connection pools."""
    global _base_url
    _base_url = (base_url or settings.HP_URL).strip().rstrip("/")
    _clients.clear()


@contextlib.contextmanager
def base_url_override(base_url: str | None):
    """Within this block (same request/task), account calls go to base_url instead of HP_URL.
    None or empty = no change. Used only by the demo UI routes."""
    url = (base_url or "").strip().rstrip("/")
    tok = _override.set(url or None)
    try:
        yield
    finally:
        _override.reset(tok)


def current_base_url() -> str:
    return _override.get() or _base_url


def _get_client() -> httpx.AsyncClient:
    """One shared AsyncClient per base URL and event loop (HTTP/1.1, keep-alive, no redirects)."""
    base = current_base_url()
    loop = asyncio.get_running_loop()
    entry = _clients.get(base)
    if entry is None or entry[0].is_closed or entry[1] is not loop:
        client = httpx.AsyncClient(
            base_url=base,
            http1=True,
            http2=False,
            follow_redirects=False,
            timeout=httpx.Timeout(settings.ACCOUNT_TIMEOUT_S),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
            headers={"Accept": "application/json"},
        )
        _clients[base] = (client, loop)
        return client
    return entry[0]


async def aclose() -> None:
    for client, _loop in list(_clients.values()):
        if not client.is_closed:
            try:
                await client.aclose()
            except RuntimeError:  # loop already gone
                pass
    _clients.clear()


async def _request(method: str, route: str, token: str, body: dict | None = None) -> AccountResult:
    started = time.perf_counter()
    headers = {"Authorization": f"Bearer {token}"}
    try:
        client = _get_client()
        if body is None:
            resp = await client.request(method, route, headers=headers)
        else:
            raw = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
            resp = await client.request(method, route, headers=headers, content=raw)
        if len(resp.content) > MAX_REPLY_BYTES:
            result = AccountResult(0, dict(TRANSPORT_ERROR))
        else:
            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError("non-object JSON")
            result = AccountResult(resp.status_code, data)
    except (httpx.HTTPError, OSError, ValueError, RecursionError):
        result = AccountResult(0, dict(TRANSPORT_ERROR))
    ms = (time.perf_counter() - started) * 1000
    log.info("account_service %s %s status=%s error=%s latency_ms=%.0f",
             method, route, result.status, result.data.get("error", "-"), ms)
    return result


async def practice_post(route: str, body: dict) -> AccountResult:
    """POST to a practice-only route (/practice/turn, /practice/report) of the same service,
    for the demo UI proxy. Never used by /chat. No token is involved."""
    started = time.monotonic()
    try:
        resp = await _get_client().post(route, json=body)
        try:
            data = resp.json()
        except ValueError:
            data = {}
        result = AccountResult(resp.status_code, data if isinstance(data, dict) else {})
    except (httpx.HTTPError, OSError) as e:
        result = AccountResult(0, {"error": type(e).__name__})
    log.info("practice %s status=%s latency_ms=%.0f", route, result.status, (time.monotonic() - started) * 1000)
    return result


async def get_account(token: str) -> AccountResult:
    """GET /account. Retried once on a transport error (read-only, safe)."""
    result = await _request("GET", "/account", token)
    if result.status == 0:
        result = await _request("GET", "/account", token)
    return result


def _int(v: Any, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise TypeError(f"{name} must be int")
    return int(v)


async def activate(token: str, quote_request_id: str, pack_id: str, version: int,
                   mobile_q: int, wallet_q: int) -> AccountResult:
    """POST /activate with exactly the 5 fields. Never retried automatically."""
    body = {
        "quote_request_id": str(quote_request_id),
        "pack_id": str(pack_id),
        "version": _int(version, "version"),
        "mobile_q": _int(mobile_q, "mobile_q"),
        "wallet_q": _int(wallet_q, "wallet_q"),
    }
    return await _request("POST", "/activate", token, body)


# --------------------------------------------------------------------------- helpers
def fmt_azn(q: int) -> str:
    """Qəpik → AZN with decimal comma: 600 → "6,00", 1250 → "12,50"."""
    sign = "-" if q < 0 else ""
    q = abs(int(q))
    return f"{sign}{q // 100},{q % 100:02d}"


def _as_int(v: Any, default: int = 0) -> int:
    if isinstance(v, bool):
        return default
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def parse_account(data: dict) -> Account:
    """Build an Account from GET /account (or activate's "account") JSON; extra fields ignored."""
    packs = []
    for p in data.get("packs") or []:
        if isinstance(p, dict):
            packs.append({"pack_id": str(p.get("pack_id", "")),
                          "used_pct": _as_int(p.get("used_pct")),
                          "auto_renew": bool(p.get("auto_renew", False))})
    receipt = data.get("last_receipt")
    return Account(
        account_id=str(data.get("account_id", "")),
        version=_as_int(data.get("version")),
        tariff=str(data.get("tariff", "")),
        line_status=str(data.get("line_status", "")),
        roaming_active=bool(data.get("roaming_active", False)),
        mobile_q=_as_int(data.get("mobile_q")),
        wallet_q=_as_int(data.get("wallet_q")),
        packs=packs,
        last_receipt=receipt if isinstance(receipt, dict) else None,
    )
