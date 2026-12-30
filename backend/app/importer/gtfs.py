"""GTFS zip dosyasını okuma ve değer dönüştürme."""

import csv
import io
import zipfile
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path


class GtfsZip:
    def __init__(self, path: Path):
        self._zip = zipfile.ZipFile(path)
        # ESHOT dosyaları bir alt klasörde, diğerleri kökte; ada göre bulunur.
        self._members = {Path(name).name: name for name in self._zip.namelist()}

    def rows(self, filename: str) -> Iterator[dict[str, str]]:
        """Dosyayı satır satır okur; seçmeli dosya yoksa boş döner."""
        member = self._members.get(filename)
        if member is None:
            return
        with self._zip.open(member) as raw:
            yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))


def parse_time(value: str) -> int:
    """GTFS saatini servis gününün başından itibaren saniyeye çevirir (25:10:00 -> 90600)."""
    hours, minutes, seconds = (int(part) for part in value.strip().split(":"))
    if hours < 0 or not (0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError(f"Geçersiz GTFS saati: {value!r}")
    return hours * 3600 + minutes * 60 + seconds


def parse_date(value: str) -> date:
    return datetime.strptime(value.strip(), "%Y%m%d").date()
