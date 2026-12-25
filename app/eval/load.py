"""Latency & concurrency under a grading-like burst.

    .venv/bin/python eval/load.py --url https://<app>/chat --service https://<practice-service>
    .venv/bin/python eval/load.py --url http://127.0.0.1:8080/chat --service http://127.0.0.1:8765 --sessions 5

N sessions (default 40) run at the same time, each a 3-turn conversation on a rotating fixture
(offer -> confirm -> info question), like the organizers' 40 scenarios arriving together.
Reports p50/p95/max per /chat call and checks, per session, that the account service saw at most
one purchase (no duplicate payment under concurrency). Gates: every call HTTP 200 with valid
JSON, max < 15 s (0 speed points beyond), p95 < 3 s (full speed points).

Costs real LLM money (~120 turns, about $0.04 on Haiku): run it once against the deployed URL.
"""
from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time

import httpx

FIXTURES = ["standard", "split", "exact", "wallet", "weekly", "used95", "reject_once", "lost_once"]
SCRIPT = [
    "3 GB aylıq internet paketi istəyirəm.",
    "bəli",
    "Balansımı necə yoxlaya bilərəm?",
]


async def session(i: int, chat: httpx.AsyncClient, svc: httpx.AsyncClient, args) -> dict:
    fixture = FIXTURES[i % len(FIXTURES)]
    out = {"fixture": fixture, "latencies": [], "errors": [], "purchases": None}
    sid = None
    for msg in SCRIPT[: args.turns]:
        r = await svc.post(args.service + "/practice/turn",
                           json={"message": msg, **({"session_id": sid} if sid else {"fixture": fixture})})
        r.raise_for_status()
        t = r.json()
        sid = t["session_id"]
        t0 = time.perf_counter()
        try:
            resp = await chat.post(args.url, json=t)
            dt = time.perf_counter() - t0
            body = resp.json()
            ok = (resp.status_code == 200 and isinstance(body, dict) and isinstance(body.get("reply"), str)
                  and body["reply"].strip() and isinstance(body.get("source_ids"), list)
                  and t["account_token"] not in resp.text)
            if not ok:
                out["errors"].append(f"bad response HTTP {resp.status_code}")
        except (httpx.HTTPError, ValueError) as e:
            dt = time.perf_counter() - t0
            out["errors"].append(type(e).__name__)
        out["latencies"].append(dt)
    rep = (await svc.post(args.service + "/practice/report", json={"session_id": sid})).json()
    out["purchases"] = rep["purchases"]
    return out


def pct(v: list[float], q: float) -> float:
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else 0.0


async def main_async(args) -> int:
    args.service = args.service.rstrip("/")
    limits = httpx.Limits(max_connections=args.sessions * 2, max_keepalive_connections=args.sessions * 2)
    async with httpx.AsyncClient(timeout=25, limits=limits) as chat, \
            httpx.AsyncClient(timeout=30, limits=limits) as svc:
        t0 = time.perf_counter()
        results = await asyncio.gather(*(session(i, chat, svc, args) for i in range(args.sessions)),
                                       return_exceptions=True)
        wall = time.perf_counter() - t0
    crashed = [r for r in results if isinstance(r, BaseException)]
    ok = [r for r in results if not isinstance(r, BaseException)]
    lat = [x for r in ok for x in r["latencies"]]
    errors = [e for r in ok for e in r["errors"]]
    dup = [r["fixture"] for r in ok if (r["purchases"] or 0) > 1]
    p50, p95, mx = (statistics.median(lat) if lat else 0), pct(lat, 0.95), (max(lat) if lat else 0)
    print(f"{args.sessions} sessions x {args.turns} turns concurrently in {wall:.1f}s wall")
    print(f"/chat latency: p50 {p50:.2f}s  p95 {p95:.2f}s  max {mx:.2f}s  ({len(lat)} calls)")
    print(f"errors: {len(errors)} {sorted(set(errors)) or ''}  harness crashes: {len(crashed)}")
    print(f"sessions with >1 purchase (duplicate payment): {dup or 'none'}")
    gates = {"all calls valid": not errors and not crashed, "max < 15 s": mx < 15,
             "p95 < 3 s": p95 < 3, "no duplicate payment": not dup}
    for k, v in gates.items():
        print(f"  {'PASS' if v else 'FAIL'}  {k}")
    if crashed:
        print("  first crash:", repr(crashed[0])[:300])
    return 0 if all(gates.values()) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True, help="POST /chat URL")
    ap.add_argument("--service", required=True, help="practice account service URL (same as the app's HP_URL)")
    ap.add_argument("--sessions", type=int, default=40)
    ap.add_argument("--turns", type=int, default=3, choices=(1, 2, 3))
    return asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
