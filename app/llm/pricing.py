"""List prices (USD per 1M tokens) for the admin panel's spend estimate."""
from __future__ import annotations

# model: (input, output, cache_read, cache_write)
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
}


def price_for(model: str | None) -> tuple[float, float, float, float] | None:
    if not model:
        return None
    if model in PRICES:
        return PRICES[model]
    for name, p in PRICES.items():  # dated ids such as claude-haiku-5-5-20261101
        if model.startswith(name):
            return p
    return None


def cost_usd(model: str | None, input_tokens: int, output_tokens: int,
             cache_read: int = 0, cache_write: int = 0) -> float | None:
    """None when the model is unknown. LangChain's input_tokens already include cached tokens,
    so uncached input = input - cache_read - cache_write."""
    p = price_for(model)
    if p is None:
        return None
    uncached = max(0, int(input_tokens) - int(cache_read) - int(cache_write))
    return (uncached * p[0] + int(output_tokens) * p[1] + int(cache_read) * p[2]
            + int(cache_write) * p[3]) / 1_000_000
