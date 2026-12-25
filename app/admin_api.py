"""Read-only admin panel API, prefix /admin/api.

Auth: POST /admin/api/login sets an HMAC-signed cookie `hp_admin` ("<expiry>.<hmac>"), 8 h,
HttpOnly, SameSite=Strict, Secure on HTTPS. Every other route needs it. ADMIN_PASSWORD empty →
every /admin* route answers 404 (feature off). Nothing here changes the product: no writes except
the login cookie. Responses never contain an account_token (turn_log is redacted at write time) or
HP_URL.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import statistics
import time
from collections import Counter, defaultdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from config import APP_DIR, settings

router = APIRouter(prefix="/admin/api")
COOKIE = "hp_admin"
SESSION_S = 8 * 3600
NO_STORE = {"Cache-Control": "no-store"}
FAIL_LIMIT, FAIL_WINDOW_S = 5, 300
FAIL_DELAY_S = 0.3
_fails: dict[str, list[float]] = defaultdict(list)
_process_secret = secrets.token_hex(32)

BOUGHT = ("success", "lost_recovered")


def _settings():
    import admin_api  # tests monkeypatch admin_api.settings
    return admin_api.settings


def enabled() -> bool:
    return bool(_settings().ADMIN_PASSWORD)


def _key() -> bytes:
    return (_settings().ADMIN_SECRET or _process_secret).encode()


def _sign(expiry: int) -> str:
    mac = hmac.new(_key(), str(expiry).encode(), hashlib.sha256).hexdigest()
    return f"{expiry}.{mac}"


def valid_cookie(value: str | None) -> bool:
    if not value or "." not in value:
        return False
    exp, _, mac = value.partition(".")
    if not exp.isdigit() or int(exp) < time.time():
        return False
    return hmac.compare_digest(_sign(int(exp)), value)


def _json(body: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(body, status_code=status, headers=NO_STORE)


def require_enabled() -> None:
    if not enabled():
        raise HTTPException(status_code=404)


def require_admin(request: Request) -> None:
    require_enabled()
    if not valid_cookie(request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail="unauthorized")


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


# --------------------------------------------------------------------------- auth
@router.post("/login", dependencies=[Depends(require_enabled)])
async def login(request: Request):
    s = _settings()
    ip = _client_ip(request)
    now = time.time()
    _fails[ip] = [t for t in _fails[ip] if now - t < FAIL_WINDOW_S]
    if len(_fails[ip]) >= FAIL_LIMIT:
        return _json({"error": "too_many_attempts"}, 429)
    try:
        data = await request.json()
    except Exception:
        data = {}
    user = str(data.get("username") or "") if isinstance(data, dict) else ""
    pw = str(data.get("password") or "") if isinstance(data, dict) else ""
    ok_user = hmac.compare_digest(user.encode(), s.ADMIN_USERNAME.encode())
    ok_pw = hmac.compare_digest(pw.encode(), s.ADMIN_PASSWORD.encode())
    if not (ok_user and ok_pw):
        _fails[ip].append(now)
        await asyncio.sleep(FAIL_DELAY_S)
        return _json({"error": "invalid_credentials"}, 401)
    _fails.pop(ip, None)
    resp = _json({"ok": True, "username": s.ADMIN_USERNAME})
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    resp.set_cookie(COOKIE, _sign(int(now) + SESSION_S), max_age=SESSION_S, httponly=True,
                    samesite="strict", secure=https, path="/")
    return resp


@router.post("/logout", dependencies=[Depends(require_enabled)])
async def logout():
    resp = _json({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@router.get("/me", dependencies=[Depends(require_admin)])
async def me():
    return _json({"username": _settings().ADMIN_USERNAME})


# --------------------------------------------------------------------------- helpers
def _store(request: Request):
    return request.app.state.store


def _loads(v: Any, default: Any) -> Any:
    if not v:
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def _row_out(r: dict[str, Any]) -> dict[str, Any]:
    r = dict(r)
    for k in ("source_ids", "intents", "safety"):
        r[k] = _loads(r.get(k), [])
    r["rude"], r["escalated"] = bool(r.get("rude")), bool(r.get("escalated"))
    return r


def _pct(n: int, d: int) -> float:
    return round(100.0 * n / d, 1) if d else 0.0


def _percentile(values: list[int], p: float) -> int:
    if not values:
        return 0
    v = sorted(values)
    k = max(0, min(len(v) - 1, int(round(p / 100 * (len(v) - 1)))))
    return int(v[k])


def _since(range_: str) -> float:
    now = time.time()
    if range_ == "24h":
        return now - 86400
    if range_ == "today":  # Baku (UTC+4) calendar day
        baku = now + 4 * 3600
        return now - (baku % 86400)
    return 0.0


def _live_info() -> dict[str, Any]:
    info: dict[str, Any] = {"commit": ""}
    try:
        info.update(json.loads((APP_DIR / "BUILD_INFO.json").read_text()))
    except (OSError, ValueError):
        pass
    info["commit"] = os.getenv("RAILWAY_GIT_COMMIT_SHA") or info.get("commit") or "unknown"
    try:
        import llm.model
        live = llm.model.describe_live()
    except Exception:
        live = {}
    return {"commit": str(info["commit"])[:12], "llm_profile": live.get("llm_profile"),
            "model_live": live.get("llm_model")}


# --------------------------------------------------------------------------- views
@router.get("/overview", dependencies=[Depends(require_admin)])
async def overview(request: Request, range: str = "today"):
    rows = _store(request).query(
        "SELECT ts, session_id, latency_ms, understand_source, decision, cost_usd, input_tokens,"
        " output_tokens, cache_read_tokens, intents, source_ids, model FROM turn_log WHERE ts>=? ORDER BY ts",
        (_since(range),))
    all_cost = _store(request).query("SELECT COALESCE(SUM(cost_usd),0) AS c FROM turn_log")[0]["c"]
    today_cost = _store(request).query("SELECT COALESCE(SUM(cost_usd),0) AS c FROM turn_log WHERE ts>=?",
                                       (_since("today"),))[0]["c"]
    unknown_cost = _store(request).query(
        "SELECT COUNT(*) AS n FROM turn_log WHERE cost_usd IS NULL")[0]["n"]
    n = len(rows)
    lat = [int(r["latency_ms"] or 0) for r in rows]
    src = Counter(r["understand_source"] for r in rows)
    errors = sum(1 for r in rows if r["decision"] in ("timeout", "error"))
    intents: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    hourly: dict[int, list[int]] = defaultdict(list)
    for r in rows:
        intents.update(_loads(r["intents"], []))
        sources.update(_loads(r["source_ids"], []))
        hourly[int(r["ts"] // 3600 * 3600)].append(int(r["latency_ms"] or 0))
    hours = sorted(hourly)[-24:]
    return _json({
        "range": range, "turns": n, "sessions": len({r["session_id"] for r in rows}),
        "p50_ms": _percentile(lat, 50), "p95_ms": _percentile(lat, 95), "max_ms": max(lat) if lat else 0,
        "llm_pct": _pct(src.get("llm", 0), n), "fast_path_pct": _pct(src.get("fast_path", 0), n),
        "fallback_pct": _pct(src.get("fallback", 0), n), "errors": errors,
        "cost_usd": round(float(all_cost or 0), 4), "cost_today_usd": round(float(today_cost or 0), 4),
        "cost_unknown_turns": int(unknown_cost or 0),
        "tokens": {"in": sum(int(r["input_tokens"] or 0) for r in rows),
                   "out": sum(int(r["output_tokens"] or 0) for r in rows),
                   "cache_read": sum(int(r["cache_read_tokens"] or 0) for r in rows)},
        **_live_info(),
        "hourly": [{"hour": h, "turns": len(hourly[h]), "p95_ms": _percentile(hourly[h], 95)} for h in hours],
        "top_intents": intents.most_common(8), "top_sources": sources.most_common(8),
    })


def _session_status(turns: list[dict[str, Any]], state: dict[str, Any] | None) -> str:
    if any(t.get("escalated") for t in turns):
        return "escalated"
    if any(t.get("purchase_result") in BOUGHT for t in turns):
        return "bought"
    if state and state.get("quote"):
        return "offer_pending"
    if turns and turns[-1].get("decision") in ("void",):
        return "declined"
    if any(_loads(t.get("safety"), []) if isinstance(t.get("safety"), str) else t.get("safety")
           for t in turns):
        return "blocked"
    return "info"


def _states(store, sids: list[str]) -> dict[str, dict[str, Any]]:
    if not sids:
        return {}
    rows = store.query(f"SELECT session_id, state_json FROM sessions WHERE session_id IN "
                       f"({','.join('?' * len(sids))})", sids)
    return {r["session_id"]: _loads(r["state_json"], {}) for r in rows}


@router.get("/sessions", dependencies=[Depends(require_admin)])
async def sessions(request: Request, limit: int = 50, offset: int = 0, status: str = ""):
    store = _store(request)
    limit = max(1, min(int(limit), 200))
    rows = store.query("SELECT session_id, ts, origin, user_message, decision, purchase_result, escalated,"
                       " safety FROM turn_log ORDER BY ts")
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by[r["session_id"]].append(r)
    states = _states(store, list(by))
    out = []
    for sid, turns in by.items():
        st = _session_status(turns, states.get(sid))
        out.append({"session_id": sid, "origin": turns[0]["origin"], "first_ts": turns[0]["ts"],
                    "last_ts": turns[-1]["ts"], "turns": len(turns),
                    "last_user_message": (turns[-1]["user_message"] or "")[:120], "status": st,
                    "purchases": sum(1 for t in turns if t["purchase_result"] in BOUGHT),
                    "escalated": any(t["escalated"] for t in turns)})
    out.sort(key=lambda x: x["last_ts"], reverse=True)
    counts = Counter(x["status"] for x in out)
    if status:
        out = [x for x in out if x["status"] == status]
    return _json({"total": len(out), "counts": counts, "rows": out[offset:offset + limit]})


@router.get("/sessions/{sid}", dependencies=[Depends(require_admin)])
async def session_detail(request: Request, sid: str):
    store = _store(request)
    turns = [_row_out(r) for r in store.query(
        "SELECT * FROM turn_log WHERE session_id=? ORDER BY ts, id", (sid,))]
    state = _states(store, [sid]).get(sid)
    if not turns and state:  # session from before turn_log existed: history only
        turns = [{"ts": h.get("ts"), "user_message": h.get("user"), "reply": h.get("assistant"),
                  "source_ids": h.get("source_ids") or [], "legacy": True}
                 for h in state.get("history") or [] if isinstance(h, dict)]
    if not turns:
        return _json({"error": "not_found"}, 404)
    return _json({"session_id": sid, "status": _session_status(turns, state), "turns": turns})


@router.get("/purchases", dependencies=[Depends(require_admin)])
async def purchases(request: Request):
    rows = _store(request).query(
        "SELECT ts, session_id, request_id, pack_id, price_q, mobile_q, wallet_q, purchase_result AS result,"
        " quote_request_id FROM turn_log WHERE purchase_result IS NOT NULL ORDER BY ts DESC")
    totals = Counter(r["result"] for r in rows)
    amount = sum(int(r["price_q"] or 0) for r in rows if r["result"] in BOUGHT)
    keys = Counter((r["session_id"], r["quote_request_id"]) for r in rows if r["result"] in BOUGHT)
    dup = sum(1 for k, c in keys.items() if c > 1)
    return _json({"rows": rows, "totals": {"success": totals.get("success", 0),
                                           "rejected": totals.get("rejected", 0),
                                           "lost_recovered": totals.get("lost_recovered", 0),
                                           "unknown": totals.get("unknown", 0),
                                           "not_charged": totals.get("not_charged", 0),
                                           "refused": totals.get("refused", 0),
                                           "amount_q": amount},
                  "duplicate_payments": dup})


@router.get("/safety", dependencies=[Depends(require_admin)])
async def safety(request: Request):
    rows = _store(request).query(
        "SELECT ts, session_id, safety, rude, user_message, reply FROM turn_log"
        " WHERE (safety IS NOT NULL AND safety!='[]') OR rude=1 ORDER BY ts DESC")
    counts: Counter[str] = Counter()
    examples = []
    for r in rows:
        cats = _loads(r["safety"], [])
        counts.update(cats)
        if cats and len(examples) < 50:
            examples.append({"ts": r["ts"], "session_id": r["session_id"], "categories": cats,
                             "user_message": (r["user_message"] or "")[:200],
                             "reply": (r["reply"] or "")[:200]})
    return _json({"counts": counts, "rude": sum(1 for r in rows if r["rude"]), "examples": examples})


@router.get("/escalations", dependencies=[Depends(require_admin)])
async def escalations(request: Request):
    rows = _store(request).query(
        "SELECT ts, session_id, user_message, support_summary, decision FROM turn_log"
        " WHERE escalated=1 ORDER BY ts DESC LIMIT 50")
    return _json({"rows": rows})
