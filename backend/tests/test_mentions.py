"""Durak ve hat adlarının sorudan bulunması; veriler conftest.py'deki küçük GTFS'ten gelir."""

import pytest

from app.assistant.mentions import find_mentions
from app.db import TimedDatabase


@pytest.mark.parametrize(
    ("question", "rewritten"),
    [
        ("şehir garından ne kalkıyor", "Şehir Garı durağından ne kalkıyor"),
        ("Göl'den Fuar'a", "Göl'den Fuar durağına"),  # üç harfli ad modele bırakılır
        ("fuar kapıdayım", "Fuar Kapı durağında"),
        ("çarşıya nasıl giderim", "Çarşı durağına nasıl giderim"),
        ("Çarşı durağından hangi hatlar geçer", "Çarşı durağından hangi hatlar geçer"),
        ("fuar başladı mı", "fuar başladı mı"),  # tek ve eksiz söz ad sayılmaz
        ("10un son seferi", "10 hattının son seferi"),
        ("fuar köyüne", "Fuar Köyü durağına"),
        ("10 dakika içinde", "10 dakika içinde"),
    ],
)
def test_adlar_eklerinden_ayrilir(db, question, rewritten):
    assert find_mentions(TimedDatabase(db), question)[0] == rewritten


def test_cikilan_ve_gidilen_yer_ayirt_edilir(db):
    _, found = find_mentions(TimedDatabase(db), "çarşıya gideceğim, fuardan ne var")
    assert [(m.name, m.case) for m in found] == [("Çarşı", "to"), ("Fuar", "from")]


def test_mesaj_yalniz_adlardan_olusuyorsa(db):
    text, found = find_mentions(TimedDatabase(db), "çarşı fuar")
    assert [m.name for m in found] == ["Çarşı", "Fuar"]
