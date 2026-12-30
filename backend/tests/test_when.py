from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.assistant.when import (
    asked_day,
    asked_minutes,
    asked_start,
    asks_other_time,
    day_name,
    without_clock,
)

TODAY = date(2026, 12, 30)  # çarşamba


@pytest.mark.parametrize(
    ("question", "minutes"),
    [
        ("Konak'tan 15 dakika içinde", 15),
        ("Konak'tan 15dk içinde", 15),
        ("önümüzdeki on beş dakikada", 15),
        ("yarım saat içinde", 30),
        ("çeyrek saatte", 15),
        ("24 saat içinde", 1440),
        ("bir buçuk saat içinde", 90),
        ("1,5 saat içinde", 90),
        ("1 saat 20 dakika içinde", 80),
        ("iki saatte ne kalkar", 120),
        ("8 saat kaçta gelecek", None),
        ("54 saat 9'da geçer mi", None),
        ("302 saat başı mı geliyor", None),
        ("kaç dakika sonra gelir", None),
    ],
)
def test_sure_sorudan_okunur(question, minutes):
    assert asked_minutes(question) == minutes


@pytest.mark.parametrize(
    ("question", "day"),
    [
        ("72 yarın kaçta başlıyor", date(2026, 12, 31)),
        ("72 pazar günü kaçta başlıyor", date(2027, 1, 3)),
        ("72'nin cumartesi son seferi", date(2027, 1, 2)),
        ("72 çarşamba günü kaçta", TODAY),
        ("72 hafta sonu kaçta", date(2027, 1, 2)),
        ("72 1 Ocak'ta kaçta başlıyor", date(2027, 1, 1)),
        ("72 30 Şubat'ta kaçta", None),
        ("72 kaçta başlıyor", None),
    ],
)
def test_gun_sorudan_okunur(question, day):
    assert asked_day(question, TODAY) == day


@pytest.mark.parametrize(
    ("question", "other"),
    [
        ("Yarın sabah Üçyol'dan ne kalkıyor", True),
        ("Üçyol'dan saat 18:30'da ne geçer", True),
        ("Üçyol'dan akşam 7'de ne var", True),
        ("Üçyol'dan pazar günü ne geçer", True),
        ("Pazar Yeri durağından ne geçer", False),
        ("Çırpı Pazar durağından ne geçer", False),
        ("Üçyol'dan 10 dakikada ne geçer", False),
        ("Üçyol'a 54 saat kaçta gelir", False),
    ],
)
def test_simdiden_baslamayan_zaman(question, other):
    assert asks_other_time(question, TODAY) is other


def test_gun_adi_acik_yazilir():
    assert day_name(TODAY, TODAY) == "bugün"
    assert day_name(date(2027, 1, 3), TODAY) == "3 Ocak pazar günü"


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("yarın sabah 8de konaktan ne kalkıyor", "2026-12-31 08:00"),
        ("yarın 08:30'da ne var", "2026-12-31 08:30"),
        ("saat 18:30'da ne geçer", "2026-12-30 18:30"),
        ("akşam 7 buçukta otobüs var mı", "2026-12-30 19:30"),
        ("saat 5te ne kalkıyor", "2026-12-30 17:00"),
        ("saat 9da ne kalkıyor", "2026-12-30 21:00"),
        ("cuma akşam ne var", "2027-01-01 18:00"),
        ("gece 1de otobüs var mı", "2026-12-31 01:00"),
        ("yarın 72 kaçta", None),
        ("20 dakika içinde ne var", None),
        ("yarın ne var", None),
    ],
)
def test_sorulan_saat(question, expected):
    now = datetime(2026, 12, 30, 14, 0, tzinfo=ZoneInfo("Europe/Istanbul"))
    start = asked_start(question, now)
    assert (start and f"{start:%Y-%m-%d %H:%M}") == expected


@pytest.mark.parametrize(
    ("question", "left"),
    [
        ("yarın sabah 8de konaktan ne kalkıyor", "yarın konaktan ne kalkıyor"),
        ("saat 18:30da üçyoldan ne geçer", "üçyoldan ne geçer"),
        ("akşam 6'da 72 var mı", "72 var mı"),
        ("72 konaktan ne zaman kalkar", "72 konaktan ne zaman kalkar"),
        ("sabah 72 ilk kaçta", "sabah 72 ilk kaçta"),
    ],
)
def test_saat_hat_numarasi_sanilmaz(question, left):
    now = datetime(2026, 12, 30, 14, 0, tzinfo=ZoneInfo("Europe/Istanbul"))
    assert " ".join(without_clock(question, now).split()) == left


@pytest.mark.parametrize(
    ("hour", "question", "expected"),
    [
        (14, "gece otobüs var mı", "30 22:00"),
        (14, "sabah ne kalkıyor", "31 07:00"),
        (19, "akşam ne var", "30 19:00"),
        (14, "yarın ne var", None),
    ],
)
def test_gunun_bolumu_saat_sayilir(hour, question, expected):
    now = datetime(2026, 12, 30, hour, 0, tzinfo=ZoneInfo("Europe/Istanbul"))
    start = asked_start(question, now)
    assert (start and f"{start:%d %H:%M}") == expected
    assert asks_other_time(question, now.date())
