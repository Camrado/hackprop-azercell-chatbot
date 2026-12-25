"""Check which LLM is live and that the real chain works: one short Azerbaijani message.

    python scripts/llm_check.py                 # the profile in app/.env (LLM_PROFILE)
    python scripts/llm_check.py --profile smart # another profile, without editing .env

Prints profile/model, latency, token usage and the parsed Understanding. Never prints the key.
Cost: one call (~$0.0005 on fast/Haiku 5.5, ~$0.01 on smart/Sonnet 5.5).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("KB_WARMUP", "0")

DEFAULT_MSG = "6 GB internet neçəyədir və neçə gün keçərlidir?"


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", choices=None, help="fast | smart (default: LLM_PROFILE from .env)")
    ap.add_argument("--message", default=DEFAULT_MSG)
    a = ap.parse_args()

    from config import settings
    from llm.profiles import UnknownProfileError, resolve_profile
    from llm.understand import understand_with_meta

    try:
        p = resolve_profile(a.profile) if a.profile else resolve_profile()
    except UnknownProfileError as e:
        print(f"ERROR: {e}")
        return 2
    key = settings.ANTHROPIC_API_KEY if p.provider == "anthropic" else settings.OPENAI_API_KEY
    print(f"{p.describe()}  key_set={bool(key)}  kb_mode={settings.KB_MODE}")
    if not key:
        print("ERROR: no API key in app/.env (ANTHROPIC_API_KEY)")
        return 2
    u, meta = await understand_with_meta(a.message, {}, None, profile=a.profile)
    print(f"source={meta.source} model={meta.model} latency={meta.latency_ms:.0f} ms usage={meta.usage}")
    if meta.error:
        print(f"error={meta.error}")
    print(f"intents={u.intents} gb={u.gb} days={u.days} codes={u.info_source_ids}")
    print(f"info_answer={u.info_answer}")
    ok = meta.source == "llm" and (meta.model or "").startswith(p.model)
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
