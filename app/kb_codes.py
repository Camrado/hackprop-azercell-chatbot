"""Valid KB section codes (kept for chat_api; the source of truth is kb.validate.VALID_CODES)."""
from __future__ import annotations

from kb.validate import VALID_CODES


def valid_codes() -> frozenset[str]:
    return VALID_CODES
