import pytest

from app.text import ground_name, has_dative, is_reversed, normalize, one_letter_off


@pytest.mark.parametrize(
    "value", ["ATATÜRK", "Evka - 3", "ÇİĞLİ IŞIK ığdır", "Hâkim Evleri", "A.A.S.S.M. (Kara)", "  "]
)
def test_python_ve_sql_ayni_sadelestirir(db, value):
    row = db.fetch("test", "SELECT normalize_tr(%(v)s) AS v", {"v": value})[0]
    assert normalize(value) == row["v"]


@pytest.mark.parametrize(
    ("name", "question", "expected"),
    [
        ("Üçyol", "ucyoldan ne geçiyor", "Üçyol"),
        ("Göztepe", "evka 3 ten göztepeye", "Göztepe"),
        ("Cevidet Gucluer", "cevdet gucluer ilkokulu", "cevdet gucluer"),
        ("Threeyol", "Üçyol'dan ne geçiyor", None),
        ("Otogar", "birazdan ne var", None),
        ("72", "744 kaçta", None),
        ("", "Konak", None),
    ],
)
def test_ad_soruya_dayandirilir(name, question, expected):
    assert ground_name(name, question) == expected


@pytest.mark.parametrize(
    ("origin", "destination", "question", "expected"),
    [
        ("Rektörlük", "Saray", "Rektörlük'ten Saray'a direkt var mı", False),
        ("Saray", "Rektörlük", "saraya rektorlukten tek otobüs", True),
        ("Hastanesi", "Merkeziden", "hastanesiye merkeziden gidilir mi", True),
        ("Konak", "Meydan", "Konak Meydan arası tek vasıta", False),
        ("Konak", "Lozan Meydan", "Konak'tan Lozan Meydan'a", False),
        ("Konak", "Bornova", "Konak durağından Bornova durağına", False),
    ],
)
def test_ters_yon(origin, destination, question, expected):
    assert is_reversed(origin, destination, question) is expected


@pytest.mark.parametrize(
    ("name", "question", "expected"),
    [
        ("universite", "Üniversiteye giden araba hangisi?", True),
        ("hastane", "hastaneye nasıl giderim", True),
        ("otogar", "Otogar'a ne gider", True),
        ("universite", "üniversite durağından ne geçer", False),
        ("urla", "Urla'dan ne kalkar", False),
    ],
)
def test_yonelme_eki(name, question, expected):
    assert has_dative(name, question) is expected


@pytest.mark.parametrize(
    ("a", "b", "close"),
    [
        ("bornva", "bornova", True),
        ("borova", "bornova", True),
        ("bornoav", "bornova", True),
        ("bornava", "bornova", True),
        ("bornova", "bornova", False),
        ("borna", "bornova", False),
    ],
)
def test_tek_harf_farki(a, b, close):
    assert one_letter_off(a, b) is close
