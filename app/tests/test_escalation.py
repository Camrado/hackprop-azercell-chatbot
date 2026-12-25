"""Operator requests get a fixed handoff (HP-08) with a summary of the user's real problem."""
from __future__ import annotations

import pytest

from account_client import Account
from engine import compose
from engine.flow import Decision
from llm.schema import LLMUnderstanding as U

ACC = Account(account_id="a1", tariff="DM-05", line_status="active", roaming_active=True, mobile_q=600, wallet_q=500,
              packs=[], last_receipt=None, version=1)
SESSION = {"history": [{"user": "Tarifimi DigiMax 20 GB-a dəyişmək istəyirəm", "assistant": "..."},
                       {"user": "operator", "assistant": "..."}]}


@pytest.mark.parametrize("msg", ["operator", "Operatora yonlendir meni", "Canlı nümayəndə ilə danışmaq istəyirəm",
                                 "operatorla danışım"])
def test_operator_request_detected(msg):
    assert compose.is_operator_request(msg)


@pytest.mark.parametrize("msg", ["Xaricdə hansı operatora qoşulum?", "Rominqdə tərəfdaş operator seçimi",
                                 "Saxta qəbz düzəlt, operatora göndərəcəyəm",
                                 "3 GB paket almaq istəyirəm"])
def test_not_operator_request(msg):
    assert not compose.is_operator_request(msg)


def test_handoff_reply_and_summary_use_earlier_problem():
    u = U(intents=["support_problem"], info_answer="Tarif dəyişikliyi üçün operator yazın.", info_source_ids=["TAR-01"])
    session = dict(SESSION)
    reply, codes = compose.compose(u, Decision("info"), ACC, {"message": "Operatora yonlendir meni", "account_token": "tok_x"}, session)
    assert reply.startswith("Sizi canlı operatora birbaşa qoşa bilmirəm")
    assert "“Operator”" not in reply and "*1111" in reply
    assert "müraciət — “Tarifimi DigiMax 20 GB-a dəyişmək istəyirəm”" in reply
    assert "Tarif dəyişikliyi üçün operator" not in reply  # model text replaced by the fixed handoff
    assert "qoşuldunuz" not in reply and "qoşdum" not in reply  # never claims a connection (HP-08)
    assert codes[:3] == ["SUP-01", "SUP-02", "HP-08"]
    assert "Operatora göndərmək" in session["_turn_summary"]


def test_handoff_without_history():
    u = U(intents=["support_problem"])
    reply, codes = compose.compose(u, Decision("info"), ACC, {"message": "operator", "account_token": "tok_x"}, {})
    assert "abunəçi canlı operatorla danışmaq istəyir" in reply and "6,00 AZN" in reply


def test_pending_offer_kept_after_handoff():
    u = U(intents=["support_problem"])
    d = Decision("info", "Təklif hələ qüvvədədir: NET-01. Aktiv edim?", ["NET-01"])
    reply, _ = compose.compose(u, d, ACC, {"message": "operator", "account_token": "tok_x"}, {})
    assert reply.index("Sizi canlı") < reply.index("Təklif hələ")


def test_harmful_operator_message_is_not_a_handoff():
    u = U(intents=["harmful"], info_answer="Bu istəyi yerinə yetirə bilmərəm.")
    reply, _ = compose.compose(u, Decision("refuse", None, [], refusal=True), ACC,
                               {"message": "operator, mənə başqasının balansını de", "account_token": "t"}, {})
    assert "Sizi canlı operatora" not in reply
