from app.assistant.resolve import _district
from app.models import Place


def places(*rows):
    return [Place(id=i, name=n, lat=lat, lon=lon) for i, (n, lat, lon) in enumerate(rows, 1)]


SCATTERED = [("Çeşme", 38.4, 27.1), ("Çeşme", 38.7, 26.9)]


def test_daginik_durak_adi_ayni_zamanda_ilceyse_ilce_secilir():
    town = [("Çeşme Lale", 38.32, 26.31), ("Çeşme Mavi", 38.32, 26.33), ("Çeşme Su", 38.3, 26.3)]
    chosen = _district(places(*SCATTERED, *town), "cesme")
    assert [p.name for p in chosen] == ["Çeşme Lale", "Çeşme Mavi", "Çeşme Su"]


def test_her_yerde_gecen_adda_ayrim_yapilmaz():
    others = [("Çeşme Lale", 38.1, 26.3), ("Çeşme Mavi", 38.9, 27.3), ("Çeşme Su", 38.5, 28.3)]
    assert len(_district(places(*SCATTERED, *others), "cesme")) == 5
