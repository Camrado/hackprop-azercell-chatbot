"""Hybrid retrieval over the KB: FAISS (vector) + BM25 (lexical), fused with reciprocal rank fusion.

Index files live in INDEX_DIR (data/index/):
  faiss/index.faiss, faiss/index.pkl   FAISS store (langchain_community)
  bm25.pkl                             rank_bm25 model + doc id order
  manifest.json                        KB sha256, embed model, file sha256s, counts, build time

Files are only deserialized when the manifest matches the current KB hash and EMBED_MODEL and
each file's sha256 matches the manifest (they are our own files; anything else is rebuilt).
If the embedding model cannot be loaded, the index runs BM25-only (logged as degraded) instead of
failing the service.
"""
from __future__ import annotations

import hashlib
import json
import logging
import pickle
import re
import shutil
import threading
import time
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from rank_bm25 import BM25Okapi

from config import settings
from kb.embeddings import EmbeddingsUnavailable, cached_embeddings
from kb.loader import kb_sha256, load_documents

log = logging.getLogger("kb.index")

MANIFEST_VERSION = 1
RRF_K = 60
CANDIDATES = 20          # top-N taken from each retriever before fusion
OPTIONAL_MAX_RANK = 5    # optional-scope docs only if they rank in the fused top-5
ALL_SCOPES = ("core", "policy", "optional")

# Govern every purchase turn; always added (cheap, small).
PINNED_CODES: tuple[str, ...] = (
    "HP-01", "HP-02", "HP-03", "HP-04", "HP-05", "HP-06", "HP-07", "HP-08",
    "NET-01", "NET-02", "NET-09", "NET-24", "NET-25", "GEN-01",
)

# --- Azerbaijani normaliser (same rules as the kit's starter.py) -----------------------------
_FOLD = str.maketrans("əğıöşüç", "egiosuc")
_STOP = {"de", "bir", "ve", "ne", "ucun", "bu", "ki", "mi", "men", "ile", "da"}


def normalize(s: str) -> str:
    return unicodedata.normalize("NFKC", s).casefold().replace("\u0307", "").translate(_FOLD)


def tokenize(text: str) -> list[str]:
    """NFKC -> casefold -> drop U+0307 -> fold Azerbaijani letters -> \\w+ -> 6-char prefixes."""
    return [w[:6] for w in re.findall(r"\w+", normalize(text)) if w not in _STOP]


def _bm25_text(doc: Document) -> str:
    m = doc.metadata
    return f"{m['title']} {m['title']} {m.get('topic', '')} {m['text']}"


def _sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rrf(rankings: Iterable[Sequence[str]], k: int = RRF_K,
        weights: Sequence[float] | None = None) -> dict[str, float]:
    """Weighted reciprocal rank fusion: score(d) = sum over lists of w / (k + rank), rank from 1."""
    scores: dict[str, float] = {}
    for i, ranking in enumerate(rankings):
        w = 1.0 if weights is None else weights[i]
        if w <= 0:
            continue
        for rank, code in enumerate(ranking, start=1):
            scores[code] = scores.get(code, 0.0) + w / (k + rank)
    return scores


@dataclass
class KBIndex:
    docs: list[Document]
    bm25: BM25Okapi
    faiss: object | None = None             # langchain_community FAISS store, None = BM25-only
    embed_model: str = ""
    info: dict = field(default_factory=dict)  # counts, timings, mode for logs/README

    def __post_init__(self) -> None:
        self.by_code = {d.metadata["source_id"]: d for d in self.docs}
        self.order = [d.metadata["source_id"] for d in self.docs]

    @property
    def vector_enabled(self) -> bool:
        return self.faiss is not None

    # --- single retrievers --------------------------------------------------------------------
    def bm25_ranking(self, query: str, scopes: Sequence[str] = ALL_SCOPES, n: int = CANDIDATES) -> list[str]:
        toks = tokenize(query)
        if not toks:
            return []
        scores = self.bm25.get_scores(toks)
        ranked = sorted(range(len(self.order)), key=lambda i: (-scores[i], i))
        out = []
        for i in ranked:
            if scores[i] <= 0:
                break
            code = self.order[i]
            if self.by_code[code].metadata["scope"] in scopes:
                out.append(code)
                if len(out) >= n:
                    break
        return out

    def vector_ranking(self, query: str, scopes: Sequence[str] = ALL_SCOPES, n: int = CANDIDATES) -> list[str]:
        if self.faiss is None or not query.strip():
            return []
        scope_set = set(scopes)
        hits = self.faiss.similarity_search_with_score(
            query, k=n, fetch_k=len(self.docs), filter=lambda md: md.get("scope") in scope_set)
        return [d.metadata["source_id"] for d, _score in hits]

    # --- hybrid -------------------------------------------------------------------------------
    def ranked(self, query: str, scopes: Sequence[str] = ALL_SCOPES, history_hint: str = "",
               method: str = "hybrid", vector_weight: float | None = None,
               bm25_floor: int | None = None) -> list[str]:
        """Fused ranking (no pinned sections). method: hybrid | vector | bm25.

        hybrid = weighted RRF of vector and BM25 lists (vector weight KB_VECTOR_WEIGHT, BM25 1.0),
        then BM25's top `bm25_floor` hits (KB_BM25_FLOOR) are moved up to stay inside the top-k:
        BM25 is our stronger retriever on Azerbaijani, so vector search may add sections but must
        not push BM25's best hits out.
        """
        vw = settings.KB_VECTOR_WEIGHT if vector_weight is None else vector_weight
        floor = settings.KB_BM25_FLOOR if bm25_floor is None else bm25_floor
        queries = [query]
        hint = history_hint.strip()
        if hint:
            queries.append(f"{query} {hint}")
        lists: list[list[str]] = []
        weights: list[float] = []
        bm25_lists: list[list[str]] = []
        for q in queries:
            if method in ("hybrid", "vector"):
                lists.append(self.vector_ranking(q, scopes))
                weights.append(vw if method == "hybrid" else 1.0)
            if method in ("hybrid", "bm25"):
                b = self.bm25_ranking(q, scopes)
                lists.append(b)
                weights.append(1.0)
                bm25_lists.append(b)
        scores = rrf(lists, weights=weights)
        fused = sorted(scores, key=lambda c: (-scores[c], self.order.index(c)))
        if method == "hybrid" and floor > 0:
            keep: list[str] = []
            for i in range(floor):  # interleave the BM25 lists' top hits (message first, then hinted)
                for b in bm25_lists:
                    if i < len(b) and b[i] not in keep:
                        keep.append(b[i])
            fused = keep + [c for c in fused if c not in keep]
        return fused

    def retrieve(self, query: str, k: int = 8, scopes: Sequence[str] = ALL_SCOPES,
                 history_hint: str = "", tariff_code: str | None = None,
                 pinned: bool = True, method: str = "hybrid", vector_weight: float | None = None,
                 bm25_floor: int | None = None) -> list[Document]:
        fused = self.ranked(query, scopes, history_hint, method, vector_weight, bm25_floor)
        picked: list[str] = []
        for rank, code in enumerate(fused, start=1):
            if len(picked) >= k:
                break
            if self.by_code[code].metadata["scope"] == "optional" and rank > OPTIONAL_MAX_RANK:
                continue
            picked.append(code)
        extra = list(PINNED_CODES) if pinned else []
        if tariff_code:
            extra.append(tariff_code)
        for code in extra:
            if code in self.by_code and code not in picked:
                picked.append(code)
        return [self.by_code[c] for c in picked]


# --- build / load -----------------------------------------------------------------------------
def _build_bm25(docs: list[Document]) -> BM25Okapi:
    return BM25Okapi([tokenize(_bm25_text(d)) for d in docs])


def build_index(index_dir: Path | None = None, kb_dir: Path | None = None,
                embeddings: Embeddings | None = None, embed_model: str | None = None) -> KBIndex:
    """Build FAISS + BM25 from the KB and save them with a manifest."""
    from langchain_community.vectorstores import FAISS

    index_dir = Path(index_dir or settings.INDEX_DIR)
    embed_model = embed_model or settings.EMBED_MODEL
    t0 = time.perf_counter()
    docs = load_documents(kb_dir)
    bm25 = _build_bm25(docs)
    if embeddings is None:
        embeddings = cached_embeddings(embed_model, settings.EMBED_CACHE_DIR)
    store = FAISS.from_documents(docs, embeddings, ids=[d.metadata["source_id"] for d in docs])

    tmp = index_dir.with_name(index_dir.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    store.save_local(str(tmp / "faiss"))
    with open(tmp / "bm25.pkl", "wb") as f:
        pickle.dump({"ids": [d.metadata["source_id"] for d in docs], "bm25": bm25}, f)
    files = {str(p.relative_to(tmp)): _sha256_file(p) for p in sorted(tmp.rglob("*")) if p.is_file()}
    manifest = {
        "version": MANIFEST_VERSION,
        "kb_sha256": kb_sha256(kb_dir),
        "embed_model": embed_model,
        "count": len(docs),
        "files": files,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    shutil.rmtree(index_dir, ignore_errors=True)
    tmp.rename(index_dir)
    ms = (time.perf_counter() - t0) * 1000
    return KBIndex(docs, bm25, store, embed_model,
                   info={"source": "built", "ms": round(ms), "dir": str(index_dir)})


def manifest_matches(index_dir: Path, kb_dir: Path | None = None, embed_model: str | None = None) -> bool:
    """True if index files exist, belong to this KB + embed model, and are unmodified."""
    mf = index_dir / "manifest.json"
    if not mf.is_file():
        return False
    try:
        m = json.loads(mf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if (m.get("version") != MANIFEST_VERSION or m.get("kb_sha256") != kb_sha256(kb_dir)
            or m.get("embed_model") != (embed_model or settings.EMBED_MODEL)):
        return False
    files = m.get("files") or {}
    if not files:
        return False
    for rel, digest in files.items():
        p = index_dir / rel
        if not p.is_file() or _sha256_file(p) != digest:
            return False
    return True


def load_index(index_dir: Path | None = None, kb_dir: Path | None = None,
               embeddings: Embeddings | None = None, embed_model: str | None = None) -> KBIndex:
    """Load the saved index (only after manifest_matches)."""
    from langchain_community.vectorstores import FAISS

    index_dir = Path(index_dir or settings.INDEX_DIR)
    embed_model = embed_model or settings.EMBED_MODEL
    t0 = time.perf_counter()
    docs = load_documents(kb_dir)
    if embeddings is None:
        embeddings = cached_embeddings(embed_model, settings.EMBED_CACHE_DIR)
    # Safe: our own pickles, verified against manifest sha256s just before (manifest_matches).
    store = FAISS.load_local(str(index_dir / "faiss"), embeddings, allow_dangerous_deserialization=True)
    with open(index_dir / "bm25.pkl", "rb") as f:
        saved = pickle.load(f)
    ids = [d.metadata["source_id"] for d in docs]
    if saved.get("ids") != ids:
        raise ValueError("bm25.pkl id order differs from KB")
    ms = (time.perf_counter() - t0) * 1000
    return KBIndex(docs, saved["bm25"], store, embed_model,
                   info={"source": "loaded", "ms": round(ms), "dir": str(index_dir)})


def load_or_build(index_dir: Path | None = None, kb_dir: Path | None = None,
                  embeddings: Embeddings | None = None, embed_model: str | None = None) -> KBIndex:
    """Load if the manifest matches, else rebuild. Falls back to BM25-only if embeddings fail."""
    index_dir = Path(index_dir or settings.INDEX_DIR)
    embed_model = embed_model or settings.EMBED_MODEL
    try:
        if manifest_matches(index_dir, kb_dir, embed_model):
            try:
                return load_index(index_dir, kb_dir, embeddings, embed_model)
            except EmbeddingsUnavailable:
                raise
            except Exception as e:  # corrupt / incompatible files -> rebuild
                log.warning("KB index load failed (%s); rebuilding", e)
        return build_index(index_dir, kb_dir, embeddings, embed_model)
    except EmbeddingsUnavailable as e:
        t0 = time.perf_counter()
        docs = load_documents(kb_dir)
        idx = KBIndex(docs, _build_bm25(docs), None, embed_model,
                      info={"source": "bm25-only", "ms": round((time.perf_counter() - t0) * 1000),
                            "error": str(e).splitlines()[0][:200]})
        log.warning("KB vector index unavailable, running BM25-only (degraded): %s", idx.info["error"])
        return idx


# --- process-wide index -----------------------------------------------------------------------
_INDEX: KBIndex | None = None
_LOCK = threading.Lock()


def get_index() -> KBIndex:
    global _INDEX
    if _INDEX is None:
        with _LOCK:
            if _INDEX is None:
                _INDEX = load_or_build()
    return _INDEX


def set_index(index: KBIndex | None) -> None:
    """For tests: replace (or clear) the process-wide index."""
    global _INDEX
    _INDEX = index


def warmup() -> KBIndex:
    """Load/build the index and log counts, embed model, timing and mode (called at startup)."""
    idx = get_index()
    counts = {s: sum(1 for d in idx.docs if d.metadata["scope"] == s) for s in ALL_SCOPES}
    t0 = time.perf_counter()
    idx.retrieve("internet paketi neçəyədir")
    first_ms = (time.perf_counter() - t0) * 1000
    log.info("KB ready: %d sections (core %d, policy %d, optional %d); embed model %s; vector %s; "
             "index %s in %d ms; first query %.0f ms; KB_MODE=%s",
             len(idx.docs), counts["core"], counts["policy"], counts["optional"], idx.embed_model,
             "on" if idx.vector_enabled else "OFF (BM25-only)", idx.info.get("source"),
             idx.info.get("ms", 0), first_ms, settings.KB_MODE)
    return idx


def retrieve(query: str, k: int = 8, scopes: Sequence[str] = ALL_SCOPES, history_hint: str = "",
             tariff_code: str | None = None, pinned: bool = True) -> list[Document]:
    """Hybrid search: vector top-20 + BM25 top-20 -> RRF -> top-k, + pinned + current tariff."""
    return get_index().retrieve(query, k=k, scopes=scopes, history_hint=history_hint,
                                tariff_code=tariff_code, pinned=pinned)
