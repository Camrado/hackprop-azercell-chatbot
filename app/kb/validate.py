"""Valid / graded KB codes and citation validation."""
from __future__ import annotations

from collections.abc import Iterable

from kb.loader import default_documents

MAX_CODES = 6

VALID_CODES: frozenset[str] = frozenset(d.metadata["source_id"] for d in default_documents())
GRADED_CODES: frozenset[str] = frozenset(
    d.metadata["source_id"] for d in default_documents() if d.metadata["scope"] in ("core", "policy")
)


def validate_codes(codes: Iterable[object] | None, allowed: Iterable[str] | None = None,
                   max_n: int = MAX_CODES) -> list[str]:
    """Keep valid codes in order, deduped, at most max_n.

    If `allowed` (the codes that were in the prompt) is given, codes the model was not shown are
    dropped too, so a hallucinated but well-formed code can't reach source_ids.
    """
    allowed_set = None if allowed is None else set(allowed)
    out: list[str] = []
    for c in codes or ():
        if not isinstance(c, str):
            continue
        c = c.strip().upper()
        if c in VALID_CODES and c not in out and (allowed_set is None or c in allowed_set):
            out.append(c)
            if len(out) >= max_n:
                break
    return out
