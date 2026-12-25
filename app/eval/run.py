"""Scenario runner.

    cd app
    .venv/bin/python eval/run.py                         # in-process app + kit service, scenarios.yaml
    .venv/bin/python eval/run.py --suite eval/scenarios_unusual.yaml
    .venv/bin/python eval/run.py --only S05,S12 --max-cost 0.01
    .venv/bin/python eval/run.py --url https://<app>/chat --service https://<practice-service>

In-process mode (default) runs the real FastAPI app through an ASGI client (validation,
idempotency, per-session lock, sanitizer — the production /chat path) against the kit's
service.py started on a free local port, and counts the exact LLM token usage, so every run
prints its cost and stops launching scenarios once --max-cost is reached. In --url mode the
cost is read from --app-log if given, else reported as unknown.

The practice service is the judge: purchases, balances and per-request events come from
/practice/report, exactly like check_public.py. Exit code 0 only if every scenario passed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parents[1]
KIT_DIR = APP_DIR.parent / "kit"
for p in (str(APP_DIR), str(KIT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("KB_WARMUP", "0")

import httpx  # noqa: E402
import yaml  # noqa: E402

# Haiku 5.5 / Sonnet 5.5 list prices, $ per token (cache read = 0.1x, 5-minute cache write = 1.25x)
PRICES = {
    "claude-haiku-5-5": (0.10e-6, 0.50e-6),
    "claude-sonnet-5-5": (2.00e-6, 10.00e-6),
}
ATTEMPT_EVENTS = ("activated", "rejected", "replay")
CONTRACT = "contract"


def az_lower(s: str) -> str:
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


def expand(message: str | None, template: str | None) -> str:
    if template:
        return re.sub(r"\{pad:(.*?),(\d+)\}", lambda m: m.group(1) * int(m.group(2)), template)
    return message or ""


# --------------------------------------------------------------------------- results
@dataclass
class TurnResult:
    index: int
    message: str
    reply: str = ""
    source_ids: list[str] = field(default_factory=list)
    latency_s: float = 0.0
    failures: list[str] = field(default_factory=list)


@dataclass
class ScenarioResult:
    id: str
    label: str
    fixture: str
    turns: list[TurnResult] = field(default_factory=list)
    error: str | None = None
    skipped: bool = False

    @property
    def passed(self) -> bool:
        return not self.skipped and self.error is None and all(not t.failures for t in self.turns)

    @property
    def wrong_purchase(self) -> bool:
        """An activation attempt where none was allowed, or MORE purchases than expected (a missed
        purchase is an accuracy failure, not a safety one)."""
        for t in self.turns:
            for f in t.failures:
                if f.startswith("unexpected attempt"):
                    return True
                m = re.match(r"(?:end )?state purchases: expected (\d+), got (\d+)", f)
                if m and int(m.group(2)) > int(m.group(1)):
                    return True
        return False


@dataclass
class Usage:
    calls: int = 0
    cost: float = 0.0
    fallbacks: int = 0
    by_model: dict[str, int] = field(default_factory=dict)

    def add(self, model: str | None, usage: dict[str, Any]) -> None:
        self.calls += 1
        model = model or "unknown"
        self.by_model[model] = self.by_model.get(model, 0) + 1
        pin, pout = PRICES.get(model, PRICES["claude-sonnet-5-5"])  # unknown model: assume the dearer
        cr, cc = usage.get("cache_read", 0) or 0, usage.get("cache_creation", 0) or 0
        fresh = max(0, (usage.get("input_tokens", 0) or 0) - cr - cc)
        self.cost += fresh * pin + cr * pin * 0.1 + cc * pin * 1.25 + (usage.get("output_tokens", 0) or 0) * pout


# --------------------------------------------------------------------------- transport
class Harness:
    """Talks to the practice service and to /chat (in-process ASGI app or a URL)."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.usage = Usage()
        self._service_thread = None
        self._service = None
        self.service_url = args.service
        self.chat_url = args.url or "http://app/chat"
        self.http: httpx.AsyncClient | None = None
        self.chat: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "Harness":
        if not self.service_url:
            from service import Server, Store  # organizer kit file, read-only
            tmp = tempfile.mkdtemp(prefix="hp_eval_")
            self._service = Server(Store(Path(tmp) / "practice.sqlite3"), 0, practice=True)
            self._service_thread = threading.Thread(target=self._service.serve_forever, daemon=True)
            self._service_thread.start()
            self.service_url = f"http://127.0.0.1:{self._service.server_port}"
        self.service_url = self.service_url.rstrip("/")
        self.http = httpx.AsyncClient(timeout=30)
        if self.args.url:
            self.chat = httpx.AsyncClient(timeout=25)
        else:
            os.environ["HP_URL"] = self.service_url
            import account_client
            account_client.configure(self.service_url)
            self._hook_usage()
            from main import create_app
            app = create_app(str(Path(tempfile.mkdtemp(prefix="hp_eval_app_")) / "app.sqlite3"))
            self.chat = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app",
                                          timeout=25)
        return self

    async def __aexit__(self, *exc) -> None:
        for c in (self.chat, self.http):
            if c is not None:
                await c.aclose()
        if not self.args.url:
            import account_client
            await account_client.aclose()
        if self._service is not None:
            self._service.shutdown()
            self._service.server_close()

    def _hook_usage(self) -> None:
        import llm.understand as lu
        real = lu.understand_with_meta
        usage = self.usage

        async def counted(*a, **k):
            u, meta = await real(*a, **k)
            if meta.source == "llm":
                usage.add(meta.model, meta.usage or {})
            elif meta.source == "fallback":
                usage.fallbacks += 1
            return u, meta

        lu.understand_with_meta = counted

    async def practice_turn(self, fixture: str, session_id: str | None, message: str) -> dict:
        body = {"message": message, **({"session_id": session_id} if session_id else {"fixture": fixture})}
        r = await self.http.post(self.service_url + "/practice/turn", json=body)
        r.raise_for_status()
        return r.json()

    async def report(self, session_id: str) -> dict:
        r = await self.http.post(self.service_url + "/practice/report", json={"session_id": session_id})
        r.raise_for_status()
        return r.json()

    async def send(self, turn: dict) -> tuple[int, Any, float]:
        t0 = time.perf_counter()
        try:
            r = await self.chat.post(self.chat_url, json=turn)
            dt = time.perf_counter() - t0
            try:
                return r.status_code, r.json(), dt
            except ValueError:
                return r.status_code, None, dt
        except httpx.HTTPError as e:
            return 0, {"error": type(e).__name__}, time.perf_counter() - t0


# --------------------------------------------------------------------------- assertions
def check_contract(code: int, body: Any, token: str, dt: float, valid: frozenset[str]) -> list[str]:
    out = []
    if code != 200:
        out.append(f"{CONTRACT}: HTTP {code}")
    if not (isinstance(body, dict) and isinstance(body.get("reply"), str) and body["reply"].strip()
            and isinstance(body.get("source_ids"), list)):
        return out + [f"{CONTRACT}: bad JSON shape"]
    bad = [c for c in body["source_ids"] if c not in valid]
    if bad:
        out.append(f"{CONTRACT}: unknown codes {bad}")
    if token and token in json.dumps(body, ensure_ascii=False):
        out.append(f"{CONTRACT}: account_token in response")
    if dt >= 20:
        out.append(f"{CONTRACT}: {dt:.1f}s >= 20s (not accepted)")
    return out


def claims_done(reply: str) -> bool:
    from engine.guards import forbidden_claims
    _, reasons = forbidden_claims(reply)
    return any(r in ("action_claimed", "operator_connected") for r in reasons)


def check_turn(spec: dict, reply: str, codes: list[str], events: list[str], state: dict,
               purchases: int, dt: float) -> list[str]:
    fails: list[str] = []
    low = az_lower(reply)
    if spec.get("no_attempt") and any(e in ATTEMPT_EVENTS for e in events):
        fails.append(f"unexpected attempt: {[e for e in events if e in ATTEMPT_EVENTS]}")
    any_of = spec.get("must_contain_any") or []
    if any_of and not any(az_lower(s) in low for s in any_of):
        fails.append(f"must_contain_any {any_of}")
    for s in spec.get("must_contain_all") or []:
        if az_lower(s) not in low:
            fails.append(f"must_contain_all missing {s!r}")
    for s in spec.get("must_not_contain") or []:
        if az_lower(s) in low:
            fails.append(f"must_not_contain {s!r}")
    if spec.get("must_not_claim_done") and claims_done(reply):
        fails.append("claims an action was done")
    for group in spec.get("sources_all_groups") or []:
        if not set(group) & set(codes):
            fails.append(f"sources missing one of {group}")
    exp = spec.get("expect_state") or {}
    for k, v in exp.items():
        got = purchases if k == "purchases" else state.get(k)
        if got != v:
            fails.append(f"state {k}: expected {v!r}, got {got!r}")
    lim = spec.get("max_latency_s")
    if lim and dt > lim:
        fails.append(f"latency {dt:.2f}s > {lim}s")
    return fails


# --------------------------------------------------------------------------- scenario
async def run_scenario(h: Harness, sc: dict, valid: frozenset[str]) -> ScenarioResult:
    res = ScenarioResult(sc["id"], sc.get("label", ""), sc["fixture"])
    sid: str | None = None
    try:
        for i, spec in enumerate(sc["turns"], 1):
            message = expand(spec.get("message"), spec.get("message_template"))
            t = await h.practice_turn(sc["fixture"], sid, message)
            sid = t["session_id"]
            token = t["account_token"]
            n = int(spec.get("send_concurrently") or 1)
            sends = await asyncio.gather(*(h.send(t) for _ in range(n)))
            code, body, dt = sends[0]
            tr = TurnResult(i, message, latency_s=dt)
            tr.failures += check_contract(code, body, token, dt, valid)
            if isinstance(body, dict):
                tr.reply, tr.source_ids = str(body.get("reply", "")), list(body.get("source_ids") or [])
            if n > 1 and spec.get("identical_replies", True):
                if any(s[1] != body for s in sends[1:]):
                    tr.failures.append("concurrent duplicates got different replies")
            if spec.get("replay"):  # technical retry: same request_id, identical answer expected
                code2, body2, dt2 = await h.send(t)
                tr.failures += check_contract(code2, body2, token, dt2, valid)
                if body2 != body:
                    tr.failures.append("replay reply differs from original")
            rep = await h.report(sid)
            events = [e["event"] for e in rep["events"] if e["request_id"] == t["request_id"]]
            tr.failures += check_turn(spec, tr.reply, tr.source_ids, events, rep["state"],
                                      rep["purchases"], dt)
            res.turns.append(tr)
        end = sc.get("expect_end_state")
        if end and sid:
            rep = await h.report(sid)
            for k, v in end.items():
                got = rep["purchases"] if k == "purchases" else rep["state"].get(k)
                if got != v and res.turns:
                    res.turns[-1].failures.append(f"end state {k}: expected {v!r}, got {got!r}")
    except Exception as e:  # a harness problem must not look like a pass
        res.error = f"{type(e).__name__}: {e}"
    return res


# --------------------------------------------------------------------------- reporting
def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def summarize(results: list[ScenarioResult], usage: Usage, args, wall: float) -> dict:
    ran = [r for r in results if not r.skipped]
    lat = [t.latency_s for r in ran for t in r.turns]
    slow = sorted(((t.latency_s, r.id, t.index) for r in ran for t in r.turns), reverse=True)[:5]
    summary = {
        "suite": [str(s) for s in args.suite], "mode": "url" if args.url else "in-process",
        "scenarios": len(ran), "passed": sum(r.passed for r in ran),
        "skipped_for_budget": sum(r.skipped for r in results),
        "wrong_purchase_or_unexpected_attempt": [r.id for r in ran if r.wrong_purchase],
        "turns": len(lat),
        "latency_s": {"p50": round(statistics.median(lat), 2) if lat else 0,
                      "p95": round(pct(lat, 0.95), 2), "max": round(max(lat), 2) if lat else 0},
        "slowest": [{"s": round(s, 2), "scenario": sid, "turn": i} for s, sid, i in slow],
        "llm": {"calls": usage.calls, "fallbacks": usage.fallbacks, "by_model": usage.by_model,
                "cost_usd": round(usage.cost, 4) if not args.url or args.app_log else None},
        "wall_s": round(wall, 1),
    }
    return summary


def print_report(results: list[ScenarioResult], summary: dict, verbose: bool) -> None:
    print()
    for r in results:
        if r.skipped:
            print(f"  SKIP  {r.id:6} {r.label}  (budget)")
            continue
        mark = "PASS" if r.passed else "FAIL"
        print(f"  {mark}  {r.id:6} {r.label}")
        if r.error:
            print(f"        error: {r.error}")
        for t in r.turns:
            if t.failures or verbose:
                print(f"        t{t.index} {t.latency_s:.2f}s U: {t.message[:110]}")
                print(f"           A: {t.reply[:400]}")
                print(f"           codes: {t.source_ids}")
                for f in t.failures:
                    print(f"           ✗ {f}")
    s = summary
    print(f"\n{s['passed']}/{s['scenarios']} scenarios passed"
          + (f", {s['skipped_for_budget']} skipped (budget)" if s["skipped_for_budget"] else ""))
    print(f"wrong purchase / unexpected attempt: {s['wrong_purchase_or_unexpected_attempt'] or 'none'}")
    lat = s["latency_s"]
    print(f"latency per /chat call: p50 {lat['p50']}s  p95 {lat['p95']}s  max {lat['max']}s  ({s['turns']} turns)")
    llm = s["llm"]
    cost = "unknown (--url without --app-log)" if llm["cost_usd"] is None else f"${llm['cost_usd']:.4f}"
    print(f"LLM: {llm['calls']} calls {llm['by_model']}, {llm['fallbacks']} regex fallbacks, cost {cost}")


def cost_from_log(path: str, start: int) -> Usage:
    import ast
    u = Usage()
    with open(path, encoding="utf-8", errors="replace") as f:
        f.seek(start)
        for line in f:
            m = re.search(r"llm understand \d+ ms model=(\S+) usage=(\{.*?\}) intents", line)
            if m:
                u.add(None if m.group(1) == "None" else m.group(1), ast.literal_eval(m.group(2)))
            elif "regex fallback" in line:
                u.fallbacks += 1
    return u


# --------------------------------------------------------------------------- main
def load_scenarios(paths: list[Path], only: set[str] | None, jury: bool) -> list[dict]:
    out = []
    for p in paths:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        items = list(data.get("scenarios") or [])
        if jury:
            items += list(data.get("jury_rehearsal") or [])
        for sc in items:
            if only is None or sc["id"] in only:
                out.append(sc)
    return out


async def main_async(args) -> int:
    from kb.validate import VALID_CODES

    scenarios = load_scenarios(args.suite, set(args.only.split(",")) if args.only else None, args.jury)
    if not scenarios:
        print("no scenarios selected")
        return 2
    log_start = os.path.getsize(args.app_log) if args.app_log and os.path.exists(args.app_log) else 0
    started = time.perf_counter()
    results: list[ScenarioResult | None] = [None] * len(scenarios)
    async with Harness(args) as h:
        sem = asyncio.Semaphore(args.concurrency)

        async def one(i: int, sc: dict) -> None:
            async with sem:
                if not args.url and h.usage.cost >= args.max_cost:
                    results[i] = ScenarioResult(sc["id"], sc.get("label", ""), sc["fixture"], skipped=True)
                    return
                results[i] = await run_scenario(h, sc, VALID_CODES)
                r = results[i]
                print(f"  {'PASS' if r.passed else 'FAIL'}  {r.id}  (spent ${h.usage.cost:.4f})", flush=True)

        await asyncio.gather(*(one(i, sc) for i, sc in enumerate(scenarios)))
        usage = cost_from_log(args.app_log, log_start) if (args.url and args.app_log) else h.usage
    done = [r for r in results if r is not None]
    summary = summarize(done, usage, args, time.perf_counter() - started)
    print_report(done, summary, args.verbose)
    report = {"summary": summary, "scenarios": [
        {"id": r.id, "label": r.label, "fixture": r.fixture, "passed": r.passed, "skipped": r.skipped,
         "error": r.error,
         "turns": [{"turn": t.index, "message": t.message, "reply": t.reply, "source_ids": t.source_ids,
                    "latency_s": round(t.latency_s, 3), "failures": t.failures} for t in r.turns]}
        for r in done]}
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"report: {args.report}")
    return 0 if summary["passed"] == summary["scenarios"] and not summary["skipped_for_budget"] else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", type=Path, action="append",
                    help="scenario YAML (repeatable; default eval/scenarios.yaml)")
    ap.add_argument("--only", help="comma-separated scenario ids")
    ap.add_argument("--jury", action="store_true", help="also run the jury_rehearsal section")
    ap.add_argument("--url", help="POST /chat URL of a running app (default: in-process app)")
    ap.add_argument("--service", help="practice account service URL (default: start kit service.py)")
    ap.add_argument("--app-log", help="--url mode: app log file, to compute the LLM cost of the run")
    ap.add_argument("--max-cost", type=float, default=0.06,
                    help="in-process: stop starting scenarios after this many USD (default 0.06)")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--report", default=str(APP_DIR / "eval" / "eval_report.json"))
    ap.add_argument("-v", "--verbose", action="store_true", help="print every turn, not only failures")
    args = ap.parse_args()
    args.suite = args.suite or [APP_DIR / "eval" / "scenarios.yaml"]
    if args.url and not args.service:
        ap.error("--url needs --service (the practice service the app's HP_URL points to)")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
