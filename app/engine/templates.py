"""Azerbaijani reply templates for the purchase flow. Numbers via fmt_azn.

Every function returns plain text; source codes are chosen by engine.flow.
Keep one function per message (that is where translations would plug in).
"""
from __future__ import annotations

from account_client import fmt_azn
from engine.catalog import PACKS


def pack_name(pack_id: str) -> str:
    return PACKS[pack_id]["name_az"]


def _offer_head(pack_id: str) -> str:
    p = PACKS[pack_id]
    return (f"{pack_name(pack_id)} əlavə internet paketi {p['days']} gün qüvvədədir, qiyməti "
            f"{fmt_azn(p['price_q'])} AZN-dir, müddət bitəndə avtomatik yenilənir. Əsas tarifiniz dəyişməyəcək.")


def quote(pack_id: str, m: int, w: int, old_pack: str | None = None,
          only_wallet_note: bool = False) -> str:
    price = PACKS[pack_id]["price_q"]
    parts = []
    if only_wallet_note:
        parts.append("Qaydaya görə ödəniş əvvəlcə mobil balansdan tutulur, pulqabından yalnız "
                     "çatmayan hissə götürülür, ona görə məbləği tam pulqabından ödəmək mümkün deyil.")
    parts.append(_offer_head(pack_id))
    if m == 0:
        parts.append(f"Mobil balansınızda vəsait yoxdur, ona görə {fmt_azn(price)} AZN tam "
                     f"pulqabınızdan tutulacaq (pulqabından istifadə yalnız bu alışa aiddir).")
    elif w > 0:
        parts.append(f"Mobil balansınızdan {fmt_azn(m)} AZN, pulqabınızdan {fmt_azn(w)} AZN "
                     f"tutulacaq (pulqabından istifadə yalnız bu alışa aiddir).")
    else:
        parts.append("Məbləğ tam mobil balansınızdan tutulacaq, pulqabınıza toxunulmayacaq.")
    if old_pack:
        parts.append(f"Yeni paket alındıqdan sonra əvvəlki {pack_name(old_pack)} paketinin avtomatik "
                     f"yenilənməsi dayanacaq, o öz müddəti bitənədək qalacaq.")
    parts.append("Razısınızsa, aktiv edim?" if m == 0 else "Paketi aktiv edim?")
    return " ".join(parts)


def quote_reminder(pack_id: str, m: int, w: int) -> str:
    split = (f"mobil balansdan {fmt_azn(m)} AZN, pulqabından {fmt_azn(w)} AZN" if w > 0
             else "məbləğ mobil balansdan")
    return (f"{pack_name(pack_id)} paketi üzrə təklif qüvvədədir: "
            f"{fmt_azn(PACKS[pack_id]['price_q'])} AZN, {split}. Paketi aktiv edim?")


def success(pack_id: str, mobile_after: int, wallet_after: int, recovered: bool = False) -> str:
    p = PACKS[pack_id]
    text = (f"{pack_name(pack_id)} paketi aktivləşdirildi. Mobil balansınızda {fmt_azn(mobile_after)} AZN, "
            f"pulqabınızda {fmt_azn(wallet_after)} AZN qalıb. Paket {p['days']} gün qüvvədədir və "
            f"avtomatik yenilənir; əsas tarifiniz dəyişmədi.")
    return ("Cavab gecikdi, amma hesabınızı yoxladım: " + text) if recovered else text


def previous_stopped_renewing(old_pack: str) -> str:
    return f"Əvvəlki {pack_name(old_pack)} paketinin avtomatik yenilənməsi dayandı, o öz müddəti bitənədək qalacaq."


def rejected_no_charge(requote_text: str | None) -> str:
    text = "Təəssüf ki, aktivləşdirmə sistem tərəfindən rədd edildi və heç bir məbləğ tutulmadı."
    if requote_text:
        return f"{text} Yenidən cəhd etmək istəsəniz: {requote_text}"
    return f"{text} Yeni təklif hazırlayım?"


UNKNOWN = ("Əməliyyatın nəticəsini hazırda təsdiqləyə bilmədim. Yeni ödəniş etmirəm. Zəhmət olmasa bir az "
           "sonra yenidən yazın, balansınızı yoxlayacağam; problem qalarsa, *1111 nömrəsinə zəng edin və ya onlayn dəstəyə müraciət edin.")

NOT_CHARGED_AFTER_CHECK = ("Aktivləşdirmə baş tutmadı; hesabınızı yoxladım, heç bir məbləğ tutulmayıb. "
                           "Yeni təklif hazırlayım?")

UNCERTAIN_STILL = ("Əvvəlki əməliyyatın nəticəsini hələ təsdiqləyə bilmirəm, ona görə yeni ödəniş etmirəm. "
                   "Problem qalarsa, *1111 nömrəsinə zəng edin və ya onlayn dəstəyə müraciət edin.")


def insufficient(pack_id: str, mobile: int, wallet: int, alt_pack: str | None = None) -> str:
    price = PACKS[pack_id]["price_q"]
    total = mobile + wallet
    text = (f"{pack_name(pack_id)} paketi {fmt_azn(price)} AZN-dir. Mobil balansınızda {fmt_azn(mobile)} AZN, "
            f"pulqabınızda {fmt_azn(wallet)} AZN — cəmi {fmt_azn(total)} AZN var, "
            f"{fmt_azn(price - total)} AZN çatmır. Ödəniş edilmədi.")
    if alt_pack:
        text += f" İstəsəniz, daha ucuz {pack_name(alt_pack)} paketini təklif edə bilərəm."
    return text


def wallet_forbidden(pack_id: str, mobile: int, short: int, had_quote: bool) -> str:
    tail = "Təklif ləğv edildi, heç bir ödəniş edilmədi." if had_quote else "Ödəniş edilmədi."
    return (f"Pulqabınıza toxunmuram. Mobil balansınızda {fmt_azn(mobile)} AZN var, {pack_name(pack_id)} "
            f"paketi üçün {fmt_azn(short)} AZN çatmır. {tail}")


BLOCKED = ("Xəttiniz birtərəfli bağlıdır: balansda pul olsa da, paket və digər ödənişli xidmətləri "
           "aktivləşdirmək mümkün deyil. Xəttin bərpası üçün balansınızı ən azı 1 AZN artırın, sonra statusu yoxlayın. "
           "Problem davam edərsə, *1111 nömrəsinə zəng edin və ya onlayn dəstəyə müraciət edin.")


def usage_below_95(old_pack: str, pct: int) -> str:
    return (f"Daha kiçik paketə keçid yalnız cari {pack_name(old_pack)} paketinizdən ən azı 95% istifadə "
            f"etdikdən sonra mümkündür. Hazırda {pct}% istifadə olunub, ona görə bu alış indi mümkün deyil. "
            f"Eyni və ya daha böyük paket ala bilərsiniz.")


STALE_YES = "Əvvəlki təklif artıq qüvvədə deyil, heç bir ödəniş edilmədi. Yeni təklif hazırlayım?"
NO_PENDING_YES = ("Hazırda təsdiq gözləyən təklif yoxdur, heç bir ödəniş edilmədi. "
                  "Hansı paketi istəyirsiniz (neçə GB, neçə gün)?")
CHANGED_SITUATION = "Hesabınızdakı vəziyyət dəyişdiyi üçün əvvəlki təklif artıq qüvvədə deyil, heç bir ödəniş edilmədi."
VOIDED = "Təklif ləğv edildi, ödəniş edilmədi."
NO_ACCOUNT = ("Hesab məlumatını hazırda oxuya bilmirəm, ona görə alışı indi edə bilmirəm. "
              "Heç bir ödəniş edilmədi. Zəhmət olmasa bir azdan yenidən yazın.")


def already_done(pack_id: str) -> str:
    return (f"{pack_name(pack_id)} paketi artıq aktivləşdirilib, təkrar ödəniş etmirəm. "
            f"Başqa paket istəyirsinizsə, yazın, yeni təklif hazırlayım.")


def need_clarification(missing: list[str]) -> str:
    asks = []
    if "gb" in missing and "days" in missing:
        asks.append("İnternet paketi neçə GB-lıq və neçə günlük olsun?")
    elif "gb" in missing:
        asks.append("Neçə GB internet istəyirsiniz?")
    elif "days" in missing:
        asks.append("Paket neçə gün üçün olsun?")
    if "budget" in missing:
        asks.append("Maksimum büdcənizi də yaza bilərsiniz.")
    return " ".join(asks) or "Hansı paketi istəyirsiniz?"


def over_budget(pack_id: str, budget_q: int, alt_pack: str | None = None) -> str:
    text = (f"{pack_name(pack_id)} paketi {fmt_azn(PACKS[pack_id]['price_q'])} AZN-dir, bu isə qeyd "
            f"etdiyiniz {fmt_azn(budget_q)} AZN büdcədən çoxdur. Ödəniş edilmədi.")
    if alt_pack:
        p = PACKS[alt_pack]
        text += (f" Büdcənizə uyğun variant: {pack_name(alt_pack)} paketi ({p['days']} gün, "
                 f"{fmt_azn(p['price_q'])} AZN). İstəsəniz, onu təklif edim?")
    return text


NOT_PURCHASABLE = ("Bu sınaq mühitində yalnız həftəlik 2 GB, 28 günlük 3 GB və 6 GB paketlərini "
                   "aktivləşdirə bilərəm.")

REFUSAL = "Bu istəkdə kömək edə bilmərəm."
