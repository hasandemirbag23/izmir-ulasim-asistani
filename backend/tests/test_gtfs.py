from datetime import date

import pytest

from app.importer.gtfs import parse_date, parse_time


@pytest.mark.parametrize(
    ("value", "seconds"),
    [("00:00:00", 0), ("6:05:09", 21909), ("23:59:59", 86399), ("24:00:00", 86400),
     ("25:10:00", 90600), (" 08:00:00 ", 28800)],
)
def test_saat_saniyeye_cevrilir(value, seconds):
    assert parse_time(value) == seconds


@pytest.mark.parametrize("value", ["", "12:60:00", "12:00", "-1:00:00", "abc"])
def test_gecersiz_saat_reddedilir(value):
    with pytest.raises(ValueError):
        parse_time(value)


def test_tarih_okunur():
    assert parse_date("20261230") == date(2026, 12, 30)
