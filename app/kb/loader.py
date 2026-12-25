"""KB JSONL -> one LangChain Document per section."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from langchain_core.documents import Document

from config import settings

SCOPES = ("core", "policy", "optional")
EXPECTED_COUNTS = {"core": 95, "policy": 8, "optional": 58}


def kb_files(kb_dir: Path | None = None) -> list[Path]:
    kb_dir = Path(kb_dir or settings.KB_DIR)
    return [kb_dir / f"{scope}.jsonl" for scope in SCOPES]


def kb_sha256(kb_dir: Path | None = None) -> str:
    """One hash over the three KB files (name + bytes), used to invalidate the index."""
    h = hashlib.sha256()
    for f in kb_files(kb_dir):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def _to_document(row: dict) -> Document:
    title, text = row["title"].strip(), row["text"].strip()
    return Document(
        id=row["source_id"],
        page_content=f"{title}. {text}",
        metadata={
            "source_id": row["source_id"],
            "scope": row["scope"],
            "topic": row.get("topic", ""),
            "title": title,
            "page": row.get("page"),
            "text": text,
        },
    )


def load_documents(kb_dir: Path | None = None, check_counts: bool = True) -> list[Document]:
    """All 161 sections in file order (core, policy, optional). Asserts counts and unique ids."""
    docs: list[Document] = []
    for scope, f in zip(SCOPES, kb_files(kb_dir)):
        rows = [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
        if check_counts and len(rows) != EXPECTED_COUNTS[scope]:
            raise ValueError(f"{f.name}: expected {EXPECTED_COUNTS[scope]} sections, got {len(rows)}")
        for row in rows:
            if row.get("scope") != scope:
                raise ValueError(f"{row.get('source_id')}: scope {row.get('scope')!r} in {f.name}")
            docs.append(_to_document(row))
    ids = [d.metadata["source_id"] for d in docs]
    if len(ids) != len(set(ids)):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        raise ValueError(f"duplicate KB ids: {dupes}")
    return docs


@lru_cache(maxsize=1)
def default_documents() -> tuple[Document, ...]:
    return tuple(load_documents())


@lru_cache(maxsize=1)
def docs_by_code() -> dict[str, Document]:
    return {d.metadata["source_id"]: d for d in default_documents()}
