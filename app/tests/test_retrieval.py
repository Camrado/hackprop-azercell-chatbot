"""Retrieval quality + latency on our Azerbaijani query set, with the real embedding model.

Uses data/index (built if missing). If the embedding model can't be loaded (not downloaded and
no network), the index runs BM25-only: the vector test is skipped and the hybrid assertion then
measures the degraded mode. Run with `pytest -s tests/test_retrieval.py` to see the recall table.
"""
import statistics
import time

import pytest

from kb import index as kbi
from retrieval_queries import QUERIES

K = 8


@pytest.fixture(scope="module")
def idx():
    return kbi.load_or_build()


def recall(index, method: str, k: int = K) -> tuple[float, list[str]]:
    hit = total = 0
    misses = []
    for q, groups in QUERIES:
        top = [d.metadata["source_id"] for d in index.retrieve(q, k=k, pinned=False, method=method)]
        for g in groups:
            total += 1
            if any(c in top for c in g):
                hit += 1
            else:
                misses.append(f"{q!r} -> {'/'.join(g)} (got {top})")
    return hit / total, misses


def test_query_set_size():
    assert len(QUERIES) >= 25


def test_hybrid_recall_at_8(idx):
    methods = ["hybrid", "bm25"] + (["vector"] if idx.vector_enabled else [])
    results = {m: recall(idx, m) for m in methods}
    print(f"\nrecall@{K} over {len(QUERIES)} queries (pinned excluded), embed model {idx.embed_model}"
          f"{'' if idx.vector_enabled else ' [UNAVAILABLE: BM25-only]'}:")
    for m, (r, _) in results.items():
        print(f"  {m:<7} {r:.1%}")
    r, misses = results["hybrid"]
    for line in misses:
        print("  miss:", line)
    assert r >= 0.90, misses


def test_vector_index_available(idx):
    if not idx.vector_enabled:
        pytest.skip(f"embedding model unavailable: {idx.info.get('error')}")
    assert idx.info["source"] in ("built", "loaded")


def test_retrieve_latency_p95(idx):
    idx.retrieve("salam")  # warm
    times = []
    for _ in range(3):
        for q, _g in QUERIES:
            t0 = time.perf_counter()
            idx.retrieve(q, history_hint="həftəlik 2 GB", tariff_code="DM-05")
            times.append((time.perf_counter() - t0) * 1000)
    p95 = statistics.quantiles(times, n=20)[18]
    print(f"\nretrieve() p50 {statistics.median(times):.1f} ms, p95 {p95:.1f} ms "
          f"({'hybrid' if idx.vector_enabled else 'BM25-only'})")
    assert p95 < 150
