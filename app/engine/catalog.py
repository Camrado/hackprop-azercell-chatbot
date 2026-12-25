"""Purchasable add-on internet packs (HP-02). All auto-renew. Prices in qəpik."""
from __future__ import annotations

PACKS = {
    "NET-09": {"gb": 2, "days": 7, "price_q": 400, "name_az": "Həftəlik 2 GB"},
    "NET-01": {"gb": 3, "days": 28, "price_q": 900, "name_az": "3 GB"},
    "NET-02": {"gb": 6, "days": 28, "price_q": 1200, "name_az": "6 GB"},
}


def is_purchasable(pack_id: str) -> bool:
    return pack_id in PACKS
