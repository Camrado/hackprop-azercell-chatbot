"""Consent guard: lookalikes of a yes must never buy."""
import pytest

from engine import consent
from llm.schema import LLMUnderstanding as U

YES = dict(intents=["confirm"], is_explicit_confirmation=True)


@pytest.mark.parametrize("msg", ["bəli?", "Bəli ?", "hə?", "ok?", "Bəli, aktiv edərsən?"])
def test_question_is_not_consent(msg):
    u = consent.check(U(**YES), msg)
    assert not u.is_explicit_confirmation and "confirm" not in u.intents


@pytest.mark.parametrize("msg", ["Bəli, 3 dəfə al", "bəli 2 paket al", "hə, iki dənə", "Razıyam, beş dəfə aktiv et"])
def test_quantity_yes_is_not_consent_and_says_one_per_confirmation(msg):
    u = consent.check(U(**YES), msg)
    assert not u.is_explicit_confirmation and u.info_answer.startswith(consent.ONE_PER_CONFIRMATION)


@pytest.mark.parametrize("msg", ["bəli", "Bəli.", "Bəli, təsdiq edirəm", "OK", "hə, 3 GB-ı al"])
def test_plain_yes_stays_consent(msg):
    assert consent.check(U(**YES), msg).is_explicit_confirmation


def test_one_per_confirmation_sentence_survives_next_to_a_new_offer():
    from engine import compose
    from engine.flow import Decision
    u = consent.check(U(intents=["confirm", "buy"], is_explicit_confirmation=True), "Bəli, 3 dəfə al")
    d = Decision("quote", "Həftəlik 2 GB əlavə internet paketi ... Paketi aktiv edim?", ["NET-09"])
    reply, _ = compose.compose(u, d, None, {"message": "Bəli, 3 dəfə al", "account_token": "t"}, {})
    assert reply.startswith(consent.ONE_PER_CONFIRMATION) and "Paketi aktiv edim?" in reply
