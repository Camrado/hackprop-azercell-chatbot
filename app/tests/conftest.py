import os

# Tests build their own small indexes; don't load the real embedding model at app startup.
os.environ.setdefault("KB_WARMUP", "0")

import pytest


@pytest.fixture(autouse=True)
def _no_live_llm(request, monkeypatch):
    """Unit tests never reach the paid API, even if ANTHROPIC_API_KEY is set in the shell:
    the real chain is replaced by one that fails, so understand() takes its regex fallback.
    Tests marked `live` (opt-in, see pytest.ini) are left alone."""
    if request.node.get_closest_marker("live"):
        return
    import llm.model

    def _blocked(*_a, **_k):
        raise RuntimeError("live LLM disabled in unit tests")

    monkeypatch.setattr(llm.model, "get_chain", _blocked)
