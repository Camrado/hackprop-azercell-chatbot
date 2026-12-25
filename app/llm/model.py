"""Chat model factory + structured-output runnable.

    get_llm(profile)          -> LangChain chat model for a resolved profile (no temperature!)
    get_structured(profile)   -> llm.with_structured_output(LLMUnderstanding, method="json_schema",
                                                            include_raw=True)
    get_chain()               -> LCEL runnable, built once and cached; adds .with_fallbacks([...])
                                 when LLM_FALLBACK_PROFILE is set
"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable

from config import settings
from llm.profiles import ResolvedProfile, resolve_profile
from llm.schema import LLMUnderstanding

log = logging.getLogger("hackprop.llm")


def get_llm(profile: ResolvedProfile | None = None, timeout_s: float | None = None) -> BaseChatModel:
    p = profile or resolve_profile()
    timeout = settings.LLM_TIMEOUT_S if timeout_s is None else timeout_s
    if p.provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        kwargs: dict[str, Any] = dict(model=p.model, max_tokens=settings.LLM_MAX_TOKENS,
                                      timeout=timeout, max_retries=0)
        if p.thinking:
            kwargs["thinking"] = dict(p.thinking)
        if p.effort:
            kwargs["effort"] = p.effort
        if settings.ANTHROPIC_API_KEY:
            kwargs["api_key"] = settings.ANTHROPIC_API_KEY
        return ChatAnthropic(**kwargs)
    # any other LangChain provider (needs its integration package installed, e.g. langchain-openai)
    from langchain.chat_models import init_chat_model

    kwargs = dict(max_tokens=settings.LLM_MAX_TOKENS, timeout=timeout, max_retries=0)
    if p.provider == "openai" and settings.OPENAI_API_KEY:
        kwargs["api_key"] = settings.OPENAI_API_KEY
    return init_chat_model(p.model, model_provider=p.provider, **kwargs)


def get_structured(profile: ResolvedProfile | None = None, timeout_s: float | None = None) -> Runnable:
    """Returns {"raw": AIMessage, "parsed": LLMUnderstanding | None, "parsing_error": ...}."""
    return get_llm(profile, timeout_s).with_structured_output(
        LLMUnderstanding, method="json_schema", include_raw=True)


def _fallback_profile(main: ResolvedProfile) -> ResolvedProfile | None:
    name = settings.LLM_FALLBACK_PROFILE
    if not name or name == main.name:
        return None
    # the fallback is the plain profile row (LLM_MODEL override applies to the main profile only)
    return resolve_profile(name, model_override="", provider_override="")


def build_chain(profile: ResolvedProfile | None = None) -> Runnable:
    """messages -> structured result. With a fallback profile, the main call gets ~60% of the
    timeout so the fallback still fits inside LLM_TIMEOUT_S."""
    main = profile or resolve_profile()
    fb = _fallback_profile(main) if profile is None else None
    if fb is None:
        return get_structured(main)
    first = get_structured(main, timeout_s=settings.LLM_TIMEOUT_S * 0.6)
    second = get_structured(fb, timeout_s=settings.LLM_TIMEOUT_S * 0.4)
    return first.with_fallbacks([second])


@lru_cache(maxsize=4)
def _chain_for(profile_name: str | None) -> Runnable:
    return build_chain(resolve_profile(profile_name) if profile_name else None)


def get_chain(profile_name: str | None = None) -> Runnable:
    """Cached chain for the live profile (or a named one, e.g. scripts/llm_check.py --profile)."""
    return _chain_for(profile_name)


def reset_chain_cache() -> None:
    _chain_for.cache_clear()


def describe_live() -> dict[str, Any]:
    """For /health and the startup log: profile + resolved model id (never the key)."""
    p = resolve_profile()
    info: dict[str, Any] = {"llm_profile": p.name, "llm_provider": p.provider, "llm_model": p.model}
    if p.overridden:
        info["llm_model_override"] = True
    fb = _fallback_profile(p)
    if fb:
        info["llm_fallback"] = fb.model
    info["llm_key_set"] = bool(settings.ANTHROPIC_API_KEY if p.provider == "anthropic"
                               else settings.OPENAI_API_KEY)
    return info
