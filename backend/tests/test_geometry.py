from app.geometry import part_between


def test_cizginin_yalniz_yolculuk_bolumu_alinir():
    line = [(38.0 + i / 100, 27.0) for i in range(6)]
    part = part_between(line, (38.011, 27.0), (38.029, 27.0))
    assert part == [(38.011, 27.0), *line[1:4], (38.029, 27.0)]


def test_ayni_yerden_iki_kez_gecen_hatta_sira_korunur():
    line = [(38.0, 27.0), (38.1, 27.0), (38.2, 27.0), (38.1, 27.0), (38.0, 27.0)]
    assert part_between(line, (38.2, 27.0), (38.0, 27.0))[1:-1] == line[2:]
