"""SQLite session/turn store (WAL, thread-safe)."""
from __future__ import annotations

import copy
import json
import sqlite3
import threading
import time
from typing import Any

MAX_HISTORY = 12

DEFAULT_STATE: dict[str, Any] = {
    "history": [],
    "prefs": {},
    "quote": None,
    "last_receipt": None,
    "turn_count": 0,
}


def default_state() -> dict[str, Any]:
    return copy.deepcopy(DEFAULT_STATE)


class Store:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        if path != ":memory:":
            self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions(
                session_id TEXT PRIMARY KEY,
                state_json TEXT NOT NULL,
                updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS responses(
                session_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                response_json TEXT NOT NULL,
                created REAL NOT NULL,
                PRIMARY KEY(session_id, request_id));
            CREATE TABLE IF NOT EXISTS turn_log(
                id INTEGER PRIMARY KEY,
                ts REAL NOT NULL,
                session_id TEXT, request_id TEXT, origin TEXT,
                user_message TEXT, reply TEXT, source_ids TEXT, intents TEXT,
                decision TEXT, understand_source TEXT, model TEXT,
                latency_ms INTEGER, llm_ms INTEGER,
                input_tokens INTEGER, output_tokens INTEGER,
                cache_read_tokens INTEGER, cache_write_tokens INTEGER,
                cost_usd REAL,
                pack_id TEXT, price_q INTEGER, mobile_q INTEGER, wallet_q INTEGER,
                purchase_result TEXT, quote_request_id TEXT,
                safety TEXT, rude INTEGER, escalated INTEGER, support_summary TEXT, error TEXT);
            CREATE INDEX IF NOT EXISTS turn_log_ts ON turn_log(ts);
            CREATE INDEX IF NOT EXISTS turn_log_sid ON turn_log(session_id, ts);
            """
        )

    def load_session(self, sid: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute(
                "SELECT state_json FROM sessions WHERE session_id=?", (sid,)).fetchone()
        state = default_state()
        if row:
            try:
                loaded = json.loads(row[0])
                if isinstance(loaded, dict):
                    state.update(loaded)
            except json.JSONDecodeError:
                pass
        return state

    def save_session(self, sid: str, state: dict[str, Any]) -> None:
        state = dict(state)
        state["history"] = list(state.get("history") or [])[-MAX_HISTORY:]
        data = json.dumps(state, ensure_ascii=False)
        with self._lock:
            self._db.execute(
                "INSERT INTO sessions(session_id,state_json,updated) VALUES(?,?,?) "
                "ON CONFLICT(session_id) DO UPDATE SET state_json=excluded.state_json, "
                "updated=excluded.updated",
                (sid, data, time.time()))

    def get_response(self, sid: str, rid: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT response_json FROM responses WHERE session_id=? AND request_id=?",
                (sid, rid)).fetchone()
        return json.loads(row[0]) if row else None

    def put_response(self, sid: str, rid: str, resp: dict[str, Any]) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO responses(session_id,request_id,response_json,created) "
                "VALUES(?,?,?,?)",
                (sid, rid, json.dumps(resp, ensure_ascii=False), time.time()))

    # ------------------------------------------------------------------ admin panel
    TURN_LOG_COLUMNS = (
        "ts", "session_id", "request_id", "origin", "user_message", "reply", "source_ids", "intents",
        "decision", "understand_source", "model", "latency_ms", "llm_ms", "input_tokens",
        "output_tokens", "cache_read_tokens", "cache_write_tokens", "cost_usd", "pack_id", "price_q",
        "mobile_q", "wallet_q", "purchase_result", "quote_request_id", "safety", "rude", "escalated",
        "support_summary", "error")

    def log_turn(self, row: dict[str, Any]) -> None:
        cols = [c for c in self.TURN_LOG_COLUMNS if c in row]
        vals = [json.dumps(row[c], ensure_ascii=False) if isinstance(row[c], (list, dict)) else row[c]
                for c in cols]
        with self._lock:
            self._db.execute(
                f"INSERT INTO turn_log({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)

    def query(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        """Read-only helper for admin_api (fixed SQL, bound parameters)."""
        with self._lock:
            cur = self._db.execute(sql, tuple(params))
            names = [d[0] for d in cur.description or ()]
            return [dict(zip(names, r)) for r in cur.fetchall()]

    def close(self) -> None:
        with self._lock:
            self._db.close()
