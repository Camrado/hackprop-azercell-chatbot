"""Compare retrieval settings on tests/retrieval_queries.py (recall@k, pinned sections excluded).

Usage (from app/): python scripts/eval_retrieval.py [--k 8]
Prints BM25-only, vector-only, and hybrid for a grid of KB_VECTOR_WEIGHT x KB_BM25_FLOOR,
with the misses of the current .env setting. Pick the best row and set it in .env.

Compare embedding models (each is downloaded once and indexed into data/index-eval/<model>):
  python scripts/eval_retrieval.py --models intfloat/multilingual-e5-large,google/embeddinggemma-300m
Then set the winner as EMBED_MODEL in .env and run scripts/build_index.py.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "tests"))

from config import settings  # noqa: E402
from kb.embeddings import EmbeddingsUnavailable, make_embeddings  # noqa: E402
from kb.index import load_or_build  # noqa: E402
from retrieval_queries import QUERIES  # noqa: E402


def recall(idx, k, **kw):
    hit = total = 0
    misses = []
    for q, groups in QUERIES:
        top = [d.metadata["source_id"] for d in idx.retrieve(q, k=k, pinned=False, **kw)]
        for g in groups:
            total += 1
            if any(c in top for c in g):
                hit += 1
            else:
                misses.append(f"{q!r} -> {'/'.join(g)}")
    return hit / total, misses


def compare_models(models: list[str], k: int) -> int:
    weights = [0.25, 0.5, 1.0]
    print(f"recall@{k} over {len(QUERIES)} queries; hybrid columns use KB_BM25_FLOOR={settings.KB_BM25_FLOOR}")
    print(f"{'model':<58}{'vector':>8}" + "".join(f"{'w=' + str(w):>8}" for w in weights)
          + f"{'build s':>9}{'query ms':>10}")
    bm25_done = False
    for m in models:
        t0 = time.perf_counter()
        try:
            emb = make_embeddings(m)
            idx = load_or_build(APP / "data" / "index-eval" / m.replace("/", "__").replace(":", "_"),
                                embeddings=emb, embed_model=m)
        except EmbeddingsUnavailable as e:
            print(f"{m:<58} unavailable: {e}")
            continue
        build_s = time.perf_counter() - t0
        if not bm25_done:
            print(f"{'(bm25 only)':<58}{recall(idx, k, method='bm25')[0]:>8.1%}")
            bm25_done = True
        emb.embed_query("salam")
        times = []
        for q, _ in QUERIES:
            t1 = time.perf_counter()
            emb.embed_query(q)
            times.append((time.perf_counter() - t1) * 1000)
        row = [recall(idx, k, vector_weight=w)[0] for w in weights]
        print(f"{m:<58}{recall(idx, k, method='vector')[0]:>8.1%}" + "".join(f"{r:>8.1%}" for r in row)
              + f"{build_s:>9.0f}{statistics.quantiles(times, n=20)[18]:>10.0f}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--models", help="comma-separated EMBED_MODEL values to compare")
    a = ap.parse_args()
    if a.models:
        return compare_models([m.strip() for m in a.models.split(",") if m.strip()], a.k)
    idx = load_or_build()
    print(f"embed model {idx.embed_model}, vector {'on' if idx.vector_enabled else 'OFF'}, "
          f"{len(QUERIES)} queries, recall@{a.k}\n")
    print(f"bm25 only    {recall(idx, a.k, method='bm25')[0]:.1%}")
    if idx.vector_enabled:
        print(f"vector only  {recall(idx, a.k, method='vector')[0]:.1%}")
    print("\nhybrid: rows = KB_VECTOR_WEIGHT, columns = KB_BM25_FLOOR")
    floors = [0, 2, 3, 4, 5, 6]
    print("weight " + "".join(f"{f:>8}" for f in floors))
    for w in [0.0, 0.25, 0.5, 0.75, 1.0]:
        row = [recall(idx, a.k, vector_weight=w, bm25_floor=f)[0] for f in floors]
        print(f"{w:<6} " + "".join(f"{r:>8.1%}" for r in row))
    r, misses = recall(idx, a.k)
    print(f"\ncurrent setting (weight {settings.KB_VECTOR_WEIGHT}, floor {settings.KB_BM25_FLOOR}): {r:.1%}")
    for m in misses:
        print("  miss:", m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
