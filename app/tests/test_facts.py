"""Deterministic fixes for two model traps: 20–24,99 AZN top-up validity and tariff-vs-add-on comparison."""
import pytest

from engine import compose, facts
from engine.flow import Decision
from llm.schema import LLMUnderstanding as U


@pytest.mark.parametrize("msg,amount", [("22 manat yükləsəm, xəttim neçə gün aktiv qalar?", "22"),
                                        ("20 AZN artırsam neçə gün gedər?", "20"), ("24,50 manat yükləsəm müddət nə qədər olar?", "24,50")])
def test_topup_gap_detected(msg, amount):
    assert facts.topup_gap_amount(msg) == amount


@pytest.mark.parametrize("msg", ["5 manat yükləsəm neçə gün olar?", "25 manat yükləsəm neçə gün?",
                                 "22 manata 3 GB paket var?", "Balansımda 22 manat var"])
def test_topup_gap_not_triggered(msg):
    assert facts.topup_gap_amount(msg) is None


def test_invented_days_are_removed_and_reply_is_honest():
    u = U(intents=["info"], info_answer=("22 AZN yükləmə üçün kartın müddəti 25 gün nəzərdə tutulub, lakin 20–24,99 AZN "
                                         "aralığı üçün müddət mənbədə dəqiq göstərilməyib. Balansı tətbiqdə yoxlaya bilərsiniz."),
          info_source_ids=["PAY-02"])
    msg = "22 manat yükləsəm, xəttim neçə gün aktiv qalar?"
    reply, codes = compose.compose(u, Decision("info"), None, {"message": msg, "account_token": "t"}, {})
    assert "25 gün" not in reply and "göstərilmir" in reply and "Operator" in reply
    assert "Balansı tətbiqdə yoxlaya bilərsiniz." in reply  # unrelated correct sentence kept
    assert codes[:2] == ["PAY-02", "SUP-01"]


def test_tariffs_are_parsed_from_the_kb():
    t = facts.digimax_tariffs()
    assert t[3.0] == ("DM-03", "DigiMax 3 GB", 14, 800) and t[25.0][0] == "DM-06"


def test_cheapest_question_gets_the_same_volume_tariff_comparison():
    u = U(intents=["price_info"], gb=3, info_answer="3 GB 28 günlük əlavə paket 9 AZN-dir və avtomatik yenilənir.",
          info_source_ids=["NET-01"])
    msg = "Tarifimi dəyişmədən 28 günə 3 GB lazımdır, ən ucuz variant hansıdır?"
    reply, codes = compose.compose(u, Decision("info"), None, {"message": msg, "account_token": "t"}, {})
    assert "DigiMax 3 GB tarifi 14 gün üçün 8,00 AZN" in reply and "tarifinizi dəyişir" in reply
    assert {"NET-01", "DM-03", "GEN-01"} <= set(codes)


@pytest.mark.parametrize("msg,info", [
    ("6 GB paket neçəyədir?", "6 GB paket 12 AZN-dir, 28 gün, avtomatik yenilənir."),            # no comparison cue
    ("3 GB ilə DigiMax 3 GB fərqi?", "DigiMax 3 GB tarifi 8 AZN, 14 gün; 3 GB paket 9 AZN, 28 gün."),  # already compared
    ("Ən ucuz 2 GB paket hansıdır?", "Həftəlik 2 GB paket 4 AZN-dir, 7 gün, avtomatik yenilənir."),  # no 2 GB tariff
])
def test_no_comparison_when_not_relevant(msg, info):
    u = U(intents=["price_info"], info_answer=info, info_source_ids=["NET-02"])
    reply, _ = compose.compose(u, Decision("info"), None, {"message": msg, "account_token": "t"}, {})
    assert reply.count("DigiMax") == info.count("DigiMax")


def test_comparison_added_even_if_the_model_named_other_tariffs():
    u = U(intents=["price_info"], gb=3, info_source_ids=["NET-01", "DM-04"],
          info_answer="3 GB paket 9 AZN-dir. DigiMax 5 GB tarifi 12 AZN-dir, tarifi dəyişir.")
    msg = "Tarifimi dəyişmədən 28 günə 3 GB lazımdır, ən ucuzu hansıdır?"
    reply, codes = compose.compose(u, Decision("info"), None, {"message": msg, "account_token": "t"}, {})
    assert "DigiMax 3 GB tarifi 14 gün üçün 8,00 AZN" in reply and "DM-03" in codes


def test_other_digimax_sentence_is_dropped_and_pack_sentence_kept():
    """A live reply called the 12 AZN DigiMax 5 GB "cheaper" than the 9 AZN pack."""
    u = U(intents=["price_info"], gb=3, info_source_ids=["NET-01", "DM-04", "DM-03", "GEN-01"],
          info_answer=("Tarifinizi dəyişmədən 28 gün üçün 3 GB internet almaq ən ucuz 9 AZN-ə 3 GB 28 günlük "
                       "əlavə paketdir, bu paket avtomatik yenilənir. Ondan ucuz, lakin 28 gün müddətli 3 GB üçün "
                       "alternativ olaraq DigiMax 5 GB tarifi 12 AZN-dir, lakin bu tarifə keçid tələb edir."))
    msg = "Tarif dəyişmədən 28 günlük ən azı 3 GB lazımdır, ən ucuz yol hansıdır?"
    reply, codes = compose.compose(u, Decision("info"), None, {"message": msg, "account_token": "t"}, {})
    assert "DigiMax 5 GB" not in reply and "Ondan ucuz" not in reply
    assert "9 AZN" in reply and "avtomatik yenilənir" in reply
    assert "DigiMax 3 GB tarifi 14 gün üçün 8,00 AZN" in reply
    assert "DM-04" not in codes and {"NET-01", "DM-03"} <= set(codes)


def test_digimax_sentence_that_also_names_the_pack_is_kept():
    text, codes = facts.drop_other_tariffs("3 GB paket 9 AZN-dir, DigiMax 5 GB isə 12 AZN.", ["NET-01", "DM-04"], keep="DM-03")
    assert text == "3 GB paket 9 AZN-dir, DigiMax 5 GB isə 12 AZN." and codes == ["NET-01", "DM-04"]
