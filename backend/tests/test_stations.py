from app.importer.stations import StopPoint, group_stops


def stop(id, key, lat, lon=27.0):
    return StopPoint(id, key, key, lat, lon)


def ids(groups):
    return sorted([s.id for s in group] for group in groups)


def test_karsilikli_duraklar_birlesir():
    assert ids(group_stops([stop(1, "konak", 38.4000), stop(2, "konak", 38.4005)])) == [[1, 2]]


def test_uzaktaki_ayni_adli_durak_ayri_kalir():
    assert ids(group_stops([stop(1, "park", 38.40), stop(2, "park", 38.45)])) == [[1], [2]]


def test_yakin_ama_farkli_adli_durak_ayri_kalir():
    assert ids(group_stops([stop(1, "konak", 38.4), stop(2, "varyant", 38.4)])) == [[1], [2]]


def test_zincirleme_yakin_duraklar_birlesir():
    # 1-2 ve 2-3 arası ~220 m, 1-3 arası ~440 m
    stops = [stop(1, "gar", 38.400), stop(3, "gar", 38.404), stop(2, "gar", 38.402)]
    assert ids(group_stops(stops)) == [[1, 2, 3]]
