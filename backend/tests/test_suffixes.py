import pytest

from app.text import fix_suffixes


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("Konak İskele'dan Bornova'a", "Konak İskele'den Bornova'ya"),
        ("Gaziemir'dan Otogar'a", "Gaziemir'den Otogar'a"),
        ("Konak'dan Üçkuyular'e", "Konak'tan Üçkuyular'a"),
        ("Alt Geçidi'ne", "Alt Geçidi'ne"),
        ("Ege Üniversitesi'ndan", "Ege Üniversitesi'nden"),
        ("Mustafa Kemal'e", "Mustafa Kemal'e"),
        ("AVM'ye", "AVM'ye"),
        ("saat 18:00'de 72'ye", "saat 18:00'de 72'ye"),
    ],
)
def test_ek_ada_uydurulur(written, expected):
    assert fix_suffixes(written) == expected
