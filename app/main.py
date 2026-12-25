"""FastAPI app factory + uvicorn entry. Run from app/: `uvicorn main:app` or `python main.py`."""
from __future__ import annotations

import argparse
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import account_client
import kb.index
import llm.model
from llm.profiles import resolve_profile
from chat_api import SessionLocks, router as chat_router
from config import APP_DIR, settings
from store import Store

STATIC_DIR = APP_DIR / "static"


class TokenRedactingFilter(logging.Filter):
    """Belt and braces: drop Authorization/bearer-looking values if they ever reach a log line."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "account_token" in msg or "Bearer " in msg:
            record.msg, record.args = "[redacted log line]", ()
        return True


def setup_logging() -> None:
    logging.basicConfig(level=settings.LOG_LEVEL,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for h in logging.getLogger().handlers:
        h.addFilter(TokenRedactingFilter())


log = logging.getLogger("hackprop")


def create_app(db_path: str | None = None) -> FastAPI:
    resolve_profile()  # unknown LLM_PROFILE -> fail at startup with a clear error
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        log.info("LLM %s", " ".join(f"{k}={v}" for k, v in llm.model.describe_live().items()))
        if settings.KB_WARMUP:
            import asyncio
            await asyncio.to_thread(kb.index.warmup)  # build/load index, log counts + timing
        yield
        await account_client.aclose()
        app.state.store.close()

    app = FastAPI(title="HackProp assistant", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.store = Store(db_path or settings.DB_PATH)
    app.state.locks = SessionLocks()
    app.include_router(chat_router)
    if settings.PRACTICE_MODE:  # demo UI proxy to the practice service; off for grading
        from ui_api import router as ui_router
        app.include_router(ui_router)

    import admin_api  # read-only admin panel; 404 everywhere when ADMIN_PASSWORD is empty
    app.include_router(admin_api.router)

    @app.get("/admin")
    @app.get("/admin/")
    @app.get("/admin/{rest:path}")
    async def admin_page(rest: str = ""):
        if not admin_api.enabled() or rest.startswith("api"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8",
                            headers={"Cache-Control": "no-store"})

    @app.get("/health")
    async def health():
        return JSONResponse({"ok": True, **llm.model.describe_live()},
                            headers={"Cache-Control": "no-store"})

    @app.get("/version")
    async def version():
        """Which build is live (proves the frozen version on demo day)."""
        import json, os
        info = {"commit": "", "built_at": ""}
        try:
            info.update(json.loads((APP_DIR / "BUILD_INFO.json").read_text()))
        except (OSError, ValueError):
            pass
        info["commit"] = os.getenv("RAILWAY_GIT_COMMIT_SHA") or info["commit"] or "unknown"
        return JSONResponse({**info, **llm.model.describe_live()}, headers={"Cache-Control": "no-store"})

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")

    if (STATIC_DIR / "assets").is_dir():  # Vite build output
        app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")
    return app


setup_logging()
app = create_app()


if __name__ == "__main__":
    import uvicorn

    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    a = p.parse_args()
    uvicorn.run("main:app", host=a.host, port=a.port, workers=1, app_dir=str(Path(__file__).parent))
