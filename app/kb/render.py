"""Render KB sections for prompts and the UI; build the per-turn KB block for each KB_MODE."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from langchain_core.documents import Document

from config import settings
from kb.loader import default_documents, docs_by_code

KB_MODES = ("hybrid", "full")


def render_section(doc: Document) -> str:
    m = doc.metadata
    return f"[{m['source_id']}] {m['title']} — {m['text']}"


def render_sections(docs: Iterable[Document]) -> str:
    """One line per section, in the given order (retrieval order is deterministic), deduped."""
    seen: set[str] = set()
    lines = []
    for d in docs:
        code = d.metadata["source_id"]
        if code not in seen:
            seen.add(code)
            lines.append(render_section(d))
    return "\n".join(lines)


@lru_cache(maxsize=1)
def render_full_kb() -> str:
    """All 103 graded (core + policy) sections in KB file order: stable bytes for prompt caching."""
    return render_sections(d for d in default_documents() if d.metadata["scope"] in ("core", "policy"))


def section_payload(code: str) -> dict | None:
    """UI source chip: {code, title, text, page}, or None for an unknown code."""
    d = docs_by_code().get(code)
    if d is None:
        return None
    m = d.metadata
    return {"code": code, "title": m["title"], "text": m["text"], "page": m.get("page")}


@dataclass(frozen=True)
class KBContext:
    """What one turn's prompt gets from the KB."""
    mode: str
    text: str                  # rendered block for the prompt
    codes: tuple[str, ...]     # every code shown to the model (pass as `allowed` to validate_codes)
    retrieved: tuple[str, ...]  # retrieval result (for logs / evals)


def kb_context(query: str, history_hint: str = "", tariff_code: str | None = None,
               mode: str | None = None, k: int = 8,
               scopes: Sequence[str] = ("core", "policy", "optional")) -> KBContext:
    """hybrid: retrieved + pinned (+ tariff) sections. full: all core+policy + retrieved optional."""
    from kb.index import retrieve

    mode = (mode or settings.KB_MODE).lower()
    if mode not in KB_MODES:
        mode = "hybrid"
    docs = retrieve(query, k=k, scopes=scopes, history_hint=history_hint, tariff_code=tariff_code)
    retrieved = tuple(d.metadata["source_id"] for d in docs)
    if mode == "full":
        optional = [d for d in docs if d.metadata["scope"] == "optional"]
        graded = [d for d in default_documents() if d.metadata["scope"] in ("core", "policy")]
        text = render_full_kb()
        if optional:
            text += "\n" + render_sections(optional)
        codes = tuple(d.metadata["source_id"] for d in graded + optional)
    else:
        text = render_sections(docs)
        codes = retrieved
    return KBContext(mode=mode, text=text, codes=codes, retrieved=retrieved)
