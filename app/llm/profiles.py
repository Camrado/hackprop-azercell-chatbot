"""LLM profiles: one env variable (LLM_PROFILE=fast|smart) picks the model and its API settings.

fast  = Claude Haiku 5.5  (development + testing, ~$0.001 per turn)
smart = Claude Sonnet 5.5 (slower, more capable, ~$0.01-0.016 per turn)

LLM_MODEL / LLM_PROVIDER in the environment are optional overrides (empty = use the profile).
Never set temperature/top_p/top_k: both models return HTTP 400 for non-default sampling values.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

PROFILES: dict[str, dict[str, Any]] = {
    # cheap + fastest: all dev/testing (~$0.001 per turn)
    "fast":  {"provider": "anthropic", "model": "claude-haiku-5-5",
              "effort": "low", "thinking": {"type": "disabled"}},
    # smartest Azerbaijani: demo day (~$0.01-0.016 per turn)
    # Sonnet 5.5 rejects {"type": "disabled"} with 400; "between_tools" (no other field) = no thinking.
    "smart": {"provider": "anthropic", "model": "claude-sonnet-5-5",
              "effort": "low", "thinking": {"type": "between_tools"}},
}


class UnknownProfileError(ValueError):
    pass


@dataclass(frozen=True)
class ResolvedProfile:
    name: str
    provider: str
    model: str
    effort: str | None
    thinking: dict = field(default_factory=dict)
    overridden: bool = False   # LLM_MODEL / LLM_PROVIDER replaced the profile's value

    def describe(self) -> str:
        extra = " (LLM_MODEL override)" if self.overridden else ""
        return f"profile={self.name} provider={self.provider} model={self.model}{extra}"


def resolve_profile(name: str | None = None, model_override: str | None = None,
                    provider_override: str | None = None) -> ResolvedProfile:
    """Pick a profile row; LLM_MODEL/LLM_PROVIDER (if non-empty) win over the row's values.

    Arguments default to the current settings. Raises UnknownProfileError for an unknown name.
    """
    from config import settings

    name = (name if name is not None else settings.LLM_PROFILE).strip().lower() or "fast"
    if name not in PROFILES:
        raise UnknownProfileError(
            f"Unknown LLM_PROFILE={name!r}; use one of: {', '.join(PROFILES)} "
            "(fast = Claude Haiku 5.5 for testing, smart = Claude Sonnet 5.5 for the demo)")
    row = PROFILES[name]
    model_override = (settings.LLM_MODEL if model_override is None else model_override).strip()
    provider_override = (settings.LLM_PROVIDER if provider_override is None
                         else provider_override).strip().lower()
    provider = provider_override or row["provider"]
    model = model_override or row["model"]
    overridden = bool(model_override and model_override != row["model"]) or \
        bool(provider_override and provider_override != row["provider"])
    # thinking/effort values are Claude-specific; drop them for another provider
    is_anthropic = provider == "anthropic"
    return ResolvedProfile(name=name, provider=provider, model=model,
                           effort=row.get("effort") if is_anthropic else None,
                           thinking=dict(row.get("thinking") or {}) if is_anthropic else {},
                           overridden=overridden)
