import pytest

from app.text import ground_name, normalize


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
