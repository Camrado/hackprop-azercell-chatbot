"""Settings loaded from environment variables (and app/.env via python-dotenv)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

APP_DIR = Path(__file__).resolve().parent
KIT_DIR = APP_DIR.parent / "kit"  # organizers' practice account service + test accounts

# .env next to this file; real environment variables win over .env values.
load_dotenv(APP_DIR / ".env", override=False)


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    try:
        return float(raw) if raw not in (None, "") else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    HP_URL: str
    PRACTICE_URL: str
    LLM_PROFILE: str
    LLM_FALLBACK_PROFILE: str
    LLM_PROVIDER: str
    LLM_MODEL: str
    ANTHROPIC_API_KEY: str
    OPENAI_API_KEY: str
    LLM_TIMEOUT_S: float
    LLM_MAX_TOKENS: int
    LLM_HISTORY_TURNS: int
    LANGSMITH_TRACING: bool
    ACCOUNT_TIMEOUT_S: float
    TURN_DEADLINE_S: float
    DB_PATH: str
    PRACTICE_MODE: bool
    LOG_LEVEL: str
    KB_DIR: Path
    KB_MODE: str
    EMBED_MODEL: str
    INDEX_DIR: Path
    EMBED_CACHE_DIR: str
    KB_WARMUP: bool
    KB_VECTOR_WEIGHT: float
    KB_BM25_FLOOR: int
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = ""
    ADMIN_SECRET: str = ""

    def __repr__(self) -> str:  # never print keys
        return (f"Settings(HP_URL={self.HP_URL!r}, PRACTICE_URL={self.PRACTICE_URL!r}, LLM_PROFILE={self.LLM_PROFILE!r}, "
                f"LLM_PROVIDER={self.LLM_PROVIDER!r}, "
                f"LLM_MODEL={self.LLM_MODEL!r}, TURN_DEADLINE_S={self.TURN_DEADLINE_S}, "
                f"DB_PATH={self.DB_PATH!r}, PRACTICE_MODE={self.PRACTICE_MODE}, "
                f"KB_MODE={self.KB_MODE!r}, EMBED_MODEL={self.EMBED_MODEL!r})")


def _app_path(raw: str | None, default: Path) -> Path:
    p = Path(raw.strip()) if raw and raw.strip() else default
    return p if p.is_absolute() else APP_DIR / p


def load_settings() -> Settings:
    db_path = os.getenv("DB_PATH") or "app_state.sqlite3"
    if not os.path.isabs(db_path):
        db_path = str(APP_DIR / db_path)
    return Settings(
        HP_URL=(os.getenv("HP_URL") or "http://127.0.0.1:8765").strip().rstrip("/"),
        # demo UI only (/ui/*): practice service with /practice routes; empty = same as HP_URL
        PRACTICE_URL=(os.getenv("PRACTICE_URL") or "").strip().rstrip("/"),
        # fast = Claude Haiku 5.5 (testing), smart = Claude Sonnet 5.5 (demo); see llm/profiles.py
        LLM_PROFILE=(os.getenv("LLM_PROFILE") or "fast").strip().lower(),
        LLM_FALLBACK_PROFILE=(os.getenv("LLM_FALLBACK_PROFILE") or "").strip().lower(),
        # optional overrides of the profile's provider/model; empty = use the profile
        LLM_PROVIDER=(os.getenv("LLM_PROVIDER") or "").strip().lower(),
        LLM_MODEL=(os.getenv("LLM_MODEL") or "").strip(),
        ANTHROPIC_API_KEY=os.getenv("ANTHROPIC_API_KEY") or "",
        OPENAI_API_KEY=os.getenv("OPENAI_API_KEY") or "",
        LLM_TIMEOUT_S=_float("LLM_TIMEOUT_S", 8.0),
        LLM_MAX_TOKENS=int(_float("LLM_MAX_TOKENS", 600)),
        LLM_HISTORY_TURNS=int(_float("LLM_HISTORY_TURNS", 6)),
        LANGSMITH_TRACING=_bool("LANGSMITH_TRACING", False),
        ACCOUNT_TIMEOUT_S=_float("ACCOUNT_TIMEOUT_S", 5.0),
        TURN_DEADLINE_S=_float("TURN_DEADLINE_S", 14.0),
        DB_PATH=db_path,
        PRACTICE_MODE=_bool("PRACTICE_MODE", True),
        LOG_LEVEL=(os.getenv("LOG_LEVEL") or "INFO").upper(),
        KB_DIR=Path(os.getenv("KB_DIR") or APP_DIR / "data" / "kb"),
        # full = whole graded KB in the cached system block (measured 19 Dec: better sources, cheaper, faster)
        KB_MODE=(os.getenv("KB_MODE") or "full").strip().lower(),
        EMBED_MODEL=(os.getenv("EMBED_MODEL")
                     or "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2").strip(),
        INDEX_DIR=_app_path(os.getenv("INDEX_DIR"), APP_DIR / "data" / "index"),
        EMBED_CACHE_DIR=str(_app_path(os.getenv("EMBED_CACHE_DIR"), APP_DIR / "data" / "models")),
        KB_WARMUP=_bool("KB_WARMUP", True),
        KB_VECTOR_WEIGHT=_float("KB_VECTOR_WEIGHT", 0.5),
        KB_BM25_FLOOR=int(_float("KB_BM25_FLOOR", 4)),
        # admin panel: empty password = panel disabled (all /admin* routes 404)
        ADMIN_USERNAME=(os.getenv("ADMIN_USERNAME") or "admin").strip(),
        ADMIN_PASSWORD=os.getenv("ADMIN_PASSWORD") or "",
        ADMIN_SECRET=os.getenv("ADMIN_SECRET") or "",
    )


settings = load_settings()
