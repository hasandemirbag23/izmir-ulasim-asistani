from datetime import date, datetime

from app.service_time import ISTANBUL, service_windows, to_datetime


def at(*args):
    return datetime(*args, tzinfo=ISTANBUL)


def test_24_saati_asan_sefer_ertesi_gune_gecer():
    assert to_datetime(date(2026, 12, 30), 90600) == at(2026, 12, 31, 1, 10)


def test_gunduz_dun_ve_bugun_aranir():
    windows = service_windows(at(2026, 12, 30, 13, 0), 10)
    assert [(w.day.day, w.from_secs, w.to_secs) for w in windows] == [
        (29, 37 * 3600, 37 * 3600 + 600),
        (30, 13 * 3600, 13 * 3600 + 600),
    ]


def test_gece_yarisini_gecen_aralikta_yarin_da_aranir():
    windows = service_windows(at(2026, 12, 31, 23, 55), 10)
    assert [w.day for w in windows][-1] == date(2027, 1, 1)
    assert (windows[-1].from_secs, windows[-1].to_secs) == (-300, 300)


def test_farkli_saat_dilimindeki_an_istanbula_cevrilir():
    from datetime import UTC

    utc = datetime(2026, 12, 30, 22, 0, tzinfo=UTC)  # İstanbul'da 31 Aralık 01:00
    assert service_windows(utc, 5) == service_windows(at(2026, 12, 31, 1, 0), 5)
