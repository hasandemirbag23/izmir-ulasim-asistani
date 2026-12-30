import pytest

from app.assistant.verify import Facts, Record, UnsupportedText, verified_stream

DEPARTURES = Facts(
    text="Durak: Konak\nSüre: önümüzdeki 10 dakika\nToplam sefer: 5\n"
    "10 | Üçkuyular yönü | 13:01 | 1 dakika sonra\n72 | İşçievleri yönü | 13:04 | 4 dakika sonra",
    fallback="yedek",
    records=[
        Record("13:01", ("10", "Üçkuyular")), Record("1 dakika", ("10", "Üçkuyular")),
        Record("13:04", ("72", "İşçievleri")), Record("4 dakika", ("72", "İşçievleri")),
        Record("10 dakika"),
    ],
)
SPANS = Facts(
    text="Hat: 72\nGün: bugün\nKonak yönü | ilk 06:05 | son 23:12\n"
    "İşçievleri yönü | ilk 05:40 | son 00:10 (ertesi gün)",
    fallback="yedek",
    records=[
        Record("06:05", ("Konak", "ilk")), Record("23:12", ("Konak", "son")),
        Record("05:40", ("İşçievleri", "ilk")), Record("00:10", ("İşçievleri", "son")),
    ],
)


def stream(facts, text):
    """Metni modelin yaptığı gibi küçük parçalara bölerek verir."""
    return "".join(verified_stream(facts, (text[i : i + 3] for i in range(0, len(text), 3))))


@pytest.mark.parametrize(
    ("facts", "text"),
    [
        (DEPARTURES, "Konak durağından önümüzdeki 10 dakikada 5 sefer var. 10 numaralı hat "
                     "Üçkuyular yönüne saat 13:01, yani 1 dakika sonra. Ardından 72 numaralı hat "
                     "İşçievleri yönüne 13:04'te, 4 dakika sonra."),
        (SPANS, "72 hattında bugün Konak yönüne ilk sefer 06:05, son sefer 23:12. "
                "İşçievleri yönüne ilk sefer 05:40, son sefer ertesi gün 00:10."),
    ],
)
def test_dogru_cumle_aynen_gecer(facts, text):
    assert stream(facts, text) == text


@pytest.mark.parametrize(
    ("facts", "text"),
    [
        (DEPARTURES, "10 numaralı hat Üçkuyular yönüne saat 13:07"),  # olmayan saat
        (DEPARTURES, "Ardından 99 numaralı hat geliyor"),  # olmayan hat
        (DEPARTURES, "10 numaralı hat Üçkuyular yönüne saat 13:04"),  # başka hattın saati
        (DEPARTURES, "72 numaralı hat İşçievleri yönüne 1 dakika sonra"),  # başka hattın süresi
        (DEPARTURES, "10 numaralı hat Bornova yönüne saat 13:01"),  # olmayan yön
        (SPANS, "Konak yönüne ilk sefer 23:12"),  # ilk ile son karışmış
        (SPANS, "Konak yönüne ilk sefer 05:40"),  # yönler karışmış
        (DEPARTURES, "10 numaralı hat ertesi gün 13:01"),  # veride olmayan gün bilgisi
        (DEPARTURES, ""),
    ],
)
def test_veride_olmayan_bilgi_yakalanir(facts, text):
    with pytest.raises(UnsupportedText):
        stream(facts, text)


def test_yanlis_bilgi_ekrana_hic_cikmaz():
    shown = []
    with pytest.raises(UnsupportedText):
        for piece in verified_stream(DEPARTURES, iter(["Hat 10 saat ", "13", ":59 ", "kalkar "])):
            shown.append(piece)
    assert "13" not in "".join(shown)
