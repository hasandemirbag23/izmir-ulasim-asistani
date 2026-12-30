import pytest

from app.assistant.limits import asked_kinds


@pytest.mark.parametrize(
    ("question", "kinds"),
    [
        ("metro ya da otobüs yok mu", ["metro", "otobus"]),
        ("izmirde metro var mı", ["metro"]),
        ("oradan tramvay geçiyor mu?", ["tramvay"]),
        ("Abi nakit geçiyor mu otobüste?", []),
        ("Bu saatte merkeze giden otobüs var mı?", []),
        ("Son otobüsü kaçırdım mı, başka bir alternatif var mı?", []),
    ],
)
def test_arac_turu_sorusu(question, kinds):
    assert asked_kinds(question) == kinds
