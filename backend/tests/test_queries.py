from datetime import date, datetime

import pytest

from app import queries
from app.service_time import ISTANBUL


def at(*args):
    return datetime(*args, tzinfo=ISTANBUL)


@pytest.fixture
def konak(db):
    return next(s.id for s in queries.search_stations(db, "konak") if s.lat < 38.5)


def departures(db, station, now, minutes):
    found = queries.upcoming_departures(db, station, now, minutes)
    return [(d.route, f"{d.departs_at:%d.%m %H:%M}", d.wait_minutes) for d in found]


def test_yaklasan_sefer(db, konak):
    assert departures(db, konak, at(2026, 12, 30, 7, 55), 10) == [("10", "30.12 08:00", 5)]


def test_aralik_disindaki_sefer_gelmez(db, konak):
    assert departures(db, konak, at(2026, 12, 30, 7, 55), 4) == []
    assert departures(db, konak, at(2026, 12, 30, 8, 1), 10) == []


def test_gece_yarisindan_sonra_dunun_seferi_gelir(db, konak):
    assert departures(db, konak, at(2026, 12, 31, 1, 0), 15) == [("10", "31.12 01:10", 10)]


def test_gece_yarisini_gecen_aralikta_yarinin_seferi_gelir(db, konak):
    assert departures(db, konak, at(2026, 12, 29, 23, 55), 15) == [("10", "30.12 00:05", 10)]


def test_hafta_sonu_hafta_ici_seferi_yok(db, konak):
    assert departures(db, konak, at(2026, 12, 26, 7, 55), 10) == []


def test_resmi_tatilde_iptal_ve_ek_sefer(db, konak):
    # 1 Ocak cuma: hafta içi servisi iptal, yalnızca o güne özel servis çalışır.
    assert departures(db, konak, at(2027, 1, 1, 7, 55), 180) == [("20", "01.01 10:00", 125)]


def test_tatil_gecesi_onceki_gunun_seferi_surer(db, konak):
    # Perşembe servisi tatile sarkar; tatilin kendi gece seferi ise cumartesiye sarkmaz.
    assert departures(db, konak, at(2027, 1, 1, 1, 0), 15) == [("10", "01.01 01:10", 10)]
    assert departures(db, konak, at(2027, 1, 2, 1, 0), 15) == []


def test_son_duraktaki_sefer_kalkis_sayilmaz(db, konak):
    # a-donus Konak'ta biter; c-ring Konak'ın iki durağından geçip orada biter.
    assert departures(db, konak, at(2026, 12, 30, 9, 5), 10) == []
    assert departures(db, konak, at(2026, 12, 30, 14, 5), 10) == []


def test_gecerlilik_tarihi_disinda_sefer_yok(db, konak):
    assert departures(db, konak, at(2027, 2, 3, 7, 55), 10) == []


@pytest.mark.parametrize("text", ["carsi", "ÇARŞI", "çarşı", "Carşı", "  çarşı! "])
def test_arama_turkce_karakterden_bagimsiz(db, text):
    assert [s.name for s in queries.search_stations(db, text)] == ["Çarşı"]


def test_arama_yazim_hatasini_tolere_eder(db):
    assert queries.search_stations(db, "sehr gari")[0].name == "Şehir Garı"


@pytest.mark.parametrize("text", ["", "%", "_", "'; DROP TABLE stops; --"])
def test_arama_ozel_karakterlerle_bozulmaz(db, text):
    assert queries.search_stations(db, text) == []


def test_ayni_adli_uzak_durak_ayri_istasyondur(db):
    stations = queries.search_stations(db, "konak")
    assert [(s.name, s.routes) for s in stations] == [
        ("Konak", ["10", "20", "30"]),
        ("Konak", ["20"]),
    ]


def test_duraktan_gecen_hatlar(db, konak):
    found = queries.station_routes(db, konak)
    assert [(r.label, r.direction) for r in found] == [("10", 0), ("10", 1), ("20", 0), ("30", 0)]


def test_hattin_ilk_ve_son_seferi(db):
    route = queries.search_routes(db, "10")[0]
    spans = queries.route_spans(db, route.id, date(2026, 12, 30))
    assert [(s.headsign, s.first, s.last, s.trip_count) for s in spans] == [
        ("Şehir Garı", at(2026, 12, 30, 0, 5), at(2026, 12, 31, 1, 10), 3),
        ("KONAK", at(2026, 12, 30, 9, 0), at(2026, 12, 30, 9, 0), 1),
    ]
    assert queries.route_spans(db, route.id, date(2027, 1, 1)) == []


def test_metronun_iki_yonu_tek_hattir(db):
    routes = [r for r in queries.search_routes(db, "m1") if r.label == "M1"]
    assert len(routes) == 1
    detail = queries.get_route(db, routes[0].id, date(2026, 12, 30))
    assert [[s.name for s in d.stops] for d in detail.directions] == [
        ["Çarşı", "Şehir Garı"],
        ["Şehir Garı", "Çarşı"],
    ]


def test_aktarmasiz_hat_yonu_dikkate_alir(db, konak):
    far_konak = next(s.id for s in queries.search_stations(db, "konak") if s.lat > 38.5)
    gar = queries.search_stations(db, "şehir garı")[0].id
    assert [(r.route, r.stop_count) for r in queries.direct_routes(db, konak, gar)] == [("10", 2)]
    assert [r.route for r in queries.direct_routes(db, konak, far_konak)] == ["20"]
    assert queries.direct_routes(db, far_konak, konak) == []


def test_tek_aktarmayla_en_erken_varis(db):
    ids = [queries.search_stations(db, name)[0].id for name in ("çarşı", "adalar")]
    now = at(2026, 12, 30, 7, 55)
    [found] = queries.transfers(db, [ids[0]], [ids[1]], now, 60)
    # 08:10'da inen yolcu 67 metre yürüyüp 08:11 aracına yetişemez, 08:20'ye biner.
    assert (found.first.route, found.first.destination) == ("10", "Şehir Garı")
    assert (found.second.route, found.second.origin) == ("50", "Rıhtım")
    assert [f"{m:%H:%M}" for m in (
        found.first.departs_at, found.second.departs_at, found.second.arrives_at
    )] == ["08:05", "08:20", "08:35"]
    assert 60 <= found.walk_meters <= 70
    assert queries.transfers(db, [ids[1]], [ids[0]], now, 60) == []


def test_aktarmasiz_hattin_suresi(db):
    ids = [queries.search_stations(db, name)[0].id for name in ("çarşı", "şehir garı")]
    minutes = {r.route: r.minutes for r in queries.direct_routes(db, *ids)}
    assert minutes == {"10": 5, "M1": 3}


def test_olmayan_kayitlar(db):
    assert queries.get_station(db, 999999) is None
    assert queries.get_route(db, 999999, date(2026, 12, 30)) is None
