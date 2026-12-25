"""Embedding model factory.

We wrap fastembed ourselves instead of using langchain_community's FastEmbedEmbeddings: in
langchain-community 0.4.2 its version check compares version strings as text, so fastembed
"0.10.0" < "0.2.0" and it refuses to start. The wrapper is a plain langchain_core Embeddings.
"""
from __future__ import annotations

import logging
from functools import lru_cache

from langchain_core.embeddings import Embeddings

from config import settings

log = logging.getLogger("kb.embeddings")


class EmbeddingsUnavailable(RuntimeError):
    """The embedding model could not be loaded (e.g. not downloaded and no network)."""


class FastEmbedLocal(Embeddings):
    """Local ONNX embeddings via fastembed. e5 models get their "query: " / "passage: " prefixes."""

    def __init__(self, model_name: str, cache_dir: str | None = None, threads: int | None = None):
        try:
            from fastembed import TextEmbedding
        except ImportError as e:  # pragma: no cover
            raise EmbeddingsUnavailable(f"fastembed not installed: {e}") from e
        self.model_name = model_name
        self._e5 = "e5" in model_name.lower()
        try:
            self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir, threads=threads)
        except Exception as e:  # download / load failure
            raise EmbeddingsUnavailable(f"cannot load embedding model {model_name}: {e}") from e

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if self._e5:
            texts = [f"passage: {t}" for t in texts]
        return [v.tolist() for v in self._model.embed(texts, batch_size=64)]

    def embed_query(self, text: str) -> list[float]:
        if self._e5:
            text = f"query: {text}"
        return next(iter(self._model.embed([text]))).tolist()


def make_embeddings(model: str | None = None, cache_dir: str | None = None) -> Embeddings:
    """EMBED_MODEL: a fastembed model name, or `openai:<model>` for provider embeddings."""
    model = model or settings.EMBED_MODEL
    if model.startswith("openai:"):
        try:
            from langchain_openai import OpenAIEmbeddings
        except ImportError as e:
            raise EmbeddingsUnavailable("langchain-openai not installed") from e
        if not settings.OPENAI_API_KEY:
            raise EmbeddingsUnavailable("OPENAI_API_KEY not set")
        return OpenAIEmbeddings(model=model.split(":", 1)[1], api_key=settings.OPENAI_API_KEY)
    return FastEmbedLocal(model, cache_dir=cache_dir or settings.EMBED_CACHE_DIR)


@lru_cache(maxsize=4)
def cached_embeddings(model: str, cache_dir: str) -> Embeddings:
    return make_embeddings(model, cache_dir)
