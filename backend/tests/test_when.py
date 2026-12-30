from datetime import date

import pytest

from app.assistant.when import asked_day, asked_minutes, asks_other_time, day_name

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
