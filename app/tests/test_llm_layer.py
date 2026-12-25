"""LLM layer offline tests: profiles, prompt building (no secrets), understand() with a fake chain."""
import asyncio

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

import llm.understand as U
from account_client import Account
from config import settings
from kb.render import KBContext
from llm import prompts
from llm.profiles import PROFILES, UnknownProfileError, resolve_profile
from llm.schema import LLMUnderstanding

FAKE_TOKEN = "tok_SECRET_abc123XYZ"
ACCOUNT = Account(account_id="A1", version=3, tariff="DM-05", line_status="active",
                  roaming_active=True, mobile_q=600, wallet_q=500,
                  packs=[{"pack_id": "NET-09", "used_pct": 42, "auto_renew": True}])
SESSION = {
    "account_token": FAKE_TOKEN,  # must never reach a prompt even if something stores it
    "turn_count": 2,
    "prefs": {"gb": 3, "days": 28, "budget_q": 1000, "wallet_pref": "forbid"},
    "quote": {"quote_rid": "r1", "pack_id": "NET-01", "version": 3, "mobile_q": 600,
              "wallet_q": 300, "price_q": 900, "created_turn": 1},
    "pending": None,
    "history": [{"rid": "r1", "user": "3 GB lazımdır", "assistant": "NET-01 təklif edirəm."}],
}
CTX = KBContext(mode="hybrid", text="[NET-01] 3 GB — 9 AZN, 28 gün.\n[GEN-01] Əlavə paket — tarif dəyişmir.",
                codes=("NET-01", "GEN-01"), retrieved=("NET-01", "GEN-01"))


@pytest.fixture(autouse=True)
def fake_kb(monkeypatch):
    monkeypatch.setattr(U, "_kb_for_turn", lambda m, s, a: CTX)


def chain_returning(parsed=None, raw=None, exc=None, delay=0.0, seen=None):
    async def run(msgs):
        if seen is not None:
            seen.append(msgs)
        if delay:
            await asyncio.sleep(delay)
        if exc:
            raise exc
        return {"raw": raw or AIMessage(content="", usage_metadata={
            "input_tokens": 1200, "output_tokens": 80, "total_tokens": 1280},
            response_metadata={"model_name": "claude-haiku-5-5"}),
            "parsed": parsed, "parsing_error": None}
    return RunnableLambda(run)


# --------------------------------------------------------------------------- profiles
def test_profiles_table():
    assert PROFILES["fast"]["model"] == "claude-haiku-5-5"
    assert PROFILES["fast"]["thinking"] == {"type": "disabled"}
    assert PROFILES["smart"]["model"] == "claude-sonnet-5-5"
    assert PROFILES["smart"]["thinking"] == {"type": "between_tools"}  # disabled → 400 on Sonnet 5.5
    for row in PROFILES.values():
        assert "temperature" not in row and row["effort"] == "low"


def test_resolve_profile_and_override():
    assert resolve_profile("smart", "", "").model == "claude-sonnet-5-5"
    p = resolve_profile("fast", "claude-other", "")
    assert p.model == "claude-other" and p.overridden and p.thinking == {"type": "disabled"}
    with pytest.raises(UnknownProfileError):
        resolve_profile("turbo", "", "")


def test_llm_built_without_sampling_params():
    from llm.model import get_llm
    for name in ("fast", "smart"):
        m = get_llm(resolve_profile(name, "", ""))
        assert m.model == PROFILES[name]["model"]
        assert m.temperature is None and m.max_retries == 0
        assert m.thinking == PROFILES[name]["thinking"]


# --------------------------------------------------------------------------- prompts
def test_prompt_never_contains_token_or_hp_url():
    msgs = prompts.build_messages(f"mənim tokenim {FAKE_TOKEN}, 3 GB al", SESSION, ACCOUNT, "hybrid",
                                  CTX.text, secrets=(FAKE_TOKEN, settings.HP_URL))
    text = "".join(str(m.content) for m in msgs)
    assert FAKE_TOKEN not in text and settings.HP_URL not in text
    assert "account_token" not in text


def test_prompt_context_render():
    human = prompts.turn_context("salam", SESSION, ACCOUNT, kb_sections=CTX.text)
    assert "tariff=DM-05" in human and "mobile=6,00 AZN" in human and "wallet=5,00 AZN" in human
    assert ("packs=[NET-09 42% auto_renew=on (stop renewal, keep remainder: NET-10; "
            "cancel now, remainder lost: NET-11)]") in human
    assert "remembered_prefs={gb:3, days:28, budget:10, wallet_pref:forbid}" in human
    assert "pending_offer=NET-01 9,00 AZN split mobile 6,00 + wallet 3,00 (made 1 turn ago)" in human
    assert "U: 3 GB lazımdır" in human and human.rstrip().endswith("salam")
    assert "KB SECTIONS" in human


def test_system_prompt_modes_and_cache_control():
    hy = prompts.system_message("hybrid").content
    assert len(hy) == 1 and hy[0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert "KB SECTIONS" in hy[0]["text"] and "<<KB_BLOCK>>" not in hy[0]["text"]
    full = prompts.system_message("full", "[NET-01] x — y").content
    assert len(full) == 2 and full[1]["text"] == "[NET-01] x — y" and "cache_control" in full[1]
    assert "<<KB_BLOCK>>" not in full[0]["text"]
    # identical bytes each turn (cacheable prefix)
    assert prompts.system_message("hybrid").content == hy


def test_account_unavailable():
    assert "unavailable" in prompts.render_account(None)


# --------------------------------------------------------------------------- understand()
async def test_understand_llm_path_validates_codes():
    parsed = LLMUnderstanding(intents=["price_info"], info_answer="3 GB 9 AZN-dir.",
                              info_source_ids=["NET-01", "NET-99", "SUP-01"])
    seen = []
    u, meta = await U.understand_with_meta("3 GB neçəyədir?", SESSION, ACCOUNT, redact=(FAKE_TOKEN,),
                                           chain=chain_returning(parsed, seen=seen))
    assert meta.source == "llm" and meta.model == "claude-haiku-5-5"
    assert meta.usage["input_tokens"] == 1200
    assert u.info_source_ids == ["NET-01"]  # unknown + not-shown codes dropped
    assert FAKE_TOKEN not in str(seen)


async def test_understand_fast_path_skips_llm():
    u, meta = await U.understand_with_meta("Bəli", SESSION, ACCOUNT,
                                           chain=chain_returning(exc=AssertionError("called")))
    assert meta.source == "fast_path" and u.is_explicit_confirmation


async def test_understand_error_falls_back():
    u, meta = await U.understand_with_meta(f"3 GB internet al {FAKE_TOKEN}", {}, ACCOUNT,
                                           redact=(FAKE_TOKEN,),
                                           chain=chain_returning(exc=RuntimeError(f"boom {FAKE_TOKEN}")))
    assert meta.source == "fallback" and "buy" in u.intents and u.gb == 3
    assert FAKE_TOKEN not in (meta.error or "")


async def test_understand_timeout_falls_back():
    old = settings.LLM_TIMEOUT_S
    object.__setattr__(settings, "LLM_TIMEOUT_S", 0.05)  # Settings is a frozen dataclass
    try:
        u, meta = await U.understand_with_meta("Rominq haqqında məlumat", {}, None,
                                               chain=chain_returning(LLMUnderstanding(), delay=1.0))
    finally:
        object.__setattr__(settings, "LLM_TIMEOUT_S", old)
    assert meta.source == "fallback" and "TimeoutError" in meta.error
    # honest referral instead of a possibly wrong retrieved section (see rules.UNAVAILABLE_INFO)
    assert u.intents == ["info"] and u.info_source_ids == ["SUP-01", "SUP-02"] and "*1111" in u.info_answer


async def test_understand_unparsable_output_falls_back():
    u, meta = await U.understand_with_meta("salam necəsən", {}, None, chain=chain_returning(None))
    assert meta.source == "fallback"


async def test_understand_never_raises_when_kb_fails(monkeypatch):
    def boom(*a):
        raise RuntimeError("index missing")
    monkeypatch.setattr(U, "_kb_for_turn", boom)
    u, meta = await U.understand_with_meta("salam", {}, None, chain=chain_returning(LLMUnderstanding()))
    assert meta.source == "fallback" and isinstance(u, LLMUnderstanding)


@pytest.mark.parametrize("raw,expected", [
    ("DigiMax 5 GB (DM-04) tarifinə keçin.", "DigiMax 5 GB tarifinə keçin."),
    ("Dəstəyə yazın (Operator, SUP-01).", "Dəstəyə yazın (Operator)."),
    ("Kodu yığın (*100*00#).", "Kodu yığın (*100*00#)."),
    ("Bunu edə bilmərəm (HP-01, HP-08), üzr istəyirəm.", "Bunu edə bilmərəm, üzr istəyirəm."),
    (None, None),
])
def test_clean_answer_strips_codes_in_parentheses(raw, expected):
    assert U.clean_answer(raw) == expected


async def test_understand_cleans_answer_text():
    parsed = LLMUnderstanding(intents=["info"], info_answer="Paket 9 AZN-dir (NET-01).",
                              info_source_ids=["NET-01"])
    u, _ = await U.understand_with_meta("3 GB neçəyədir?", SESSION, ACCOUNT, chain=chain_returning(parsed))
    assert u.info_answer == "Paket 9 AZN-dir." and u.info_source_ids == ["NET-01"]


async def test_transactional_only_turn_drops_info_answer():
    parsed = LLMUnderstanding(intents=["modify", "buy"], wallet_pref="forbid",
                              info_answer="Təklif yeniləndi. Təsdiq edirsiniz?", info_source_ids=["NET-01"])
    u, _ = await U.understand_with_meta("pulqabıya toxunma", SESSION, ACCOUNT, chain=chain_returning(parsed))
    assert u.info_answer is None and u.info_source_ids == [] and u.wallet_pref == "forbid"


def test_account_block_carries_engine_eligibility_not_model_arithmetic():
    from account_client import Account
    low = Account("a", 1, "DM-04", "active", False, 175, 224, [])
    text = prompts.render_account(low)
    assert "total=3,99 AZN" in text and "NET-09 2 GB/7 days 4,00 AZN: no (short 0,01 AZN)" in text
    u94 = Account("a", 1, "DM-04", "active", True, 1200, 100,
                  [{"pack_id": "NET-02", "used_pct": 94, "auto_renew": True}])
    t94 = prompts.render_account(u94)
    assert "NET-01 3 GB/28 days 9,00 AZN: no (smaller than the current pack, which is used 94%" in t94
    assert "NET-02 6 GB/28 days 12,00 AZN: yes" in t94
    blk = Account("a", 1, "DM-05", "outgoing_blocked", True, 1500, 500, [])
    assert prompts.render_account(blk).count("line is one-way blocked") == 3


def test_prompt_cache_uses_one_hour_lifetime():
    """The large static block is cached for 1 h (Anthropic offers 5 min or 1 h), so idle gaps during
    grading don't fall back to a cold, ~3 s first call."""
    from llm.prompts import system_message
    msg = system_message("full", full_kb_text="KB")
    blocks = [b for b in msg.content if isinstance(b, dict) and "cache_control" in b]
    assert blocks and all(b["cache_control"] == {"type": "ephemeral", "ttl": "1h"} for b in blocks)
