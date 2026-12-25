"""Build the KB retrieval index into data/index/ (FAISS + BM25 pickle + manifest).

Usage (from app/): python scripts/build_index.py [--force] [--check]
  --force  rebuild even if the manifest matches the current KB and EMBED_MODEL
  --check  only report whether the saved index is current (exit 1 if not)
Run in the Docker build step so the embedding model and index are baked into the image.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings  # noqa: E402
from kb.index import build_index, load_or_build, manifest_matches  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    current = manifest_matches(settings.INDEX_DIR)
    if a.check:
        print(f"index {'current' if current else 'missing or stale'}: {settings.INDEX_DIR}")
        return 0 if current else 1
    t0 = time.perf_counter()
    idx = build_index() if a.force else load_or_build()
    if not idx.vector_enabled:
        print(f"ERROR: embedding model {settings.EMBED_MODEL} unavailable: {idx.info.get('error')}")
        return 1
    print(f"index {idx.info['source']} in {(time.perf_counter() - t0) * 1000:.0f} ms: "
          f"{len(idx.docs)} sections, embed model {idx.embed_model}, dir {settings.INDEX_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
