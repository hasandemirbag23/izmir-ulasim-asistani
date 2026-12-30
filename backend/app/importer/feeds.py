"""Kullanılan GTFS kaynakları ve indirilmeleri."""

import json
import os
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class Feed:
    id: int
    code: str
    name: str
    url: str

    def path(self, data_dir: Path) -> Path:
        return data_dir / f"{self.code}.zip"


# Başka bir şehrin GTFS dosyası bu listeye eklenerek denenebilir. Sınırlar: durak saatleri
# boş bırakılmış ya da frequencies.txt ile tanımlanmış seferler desteklenmez.
FEEDS = [
    Feed(1, "eshot", "ESHOT Otobüs", "https://www.eshot.gov.tr/gtfs/bus-eshot-gtfs.zip"),
    Feed(2, "metro", "İzmir Metro", "https://www.izmirmetro.com.tr/gtfs/rail-metro-gtfs.zip"),
    Feed(3, "tramvay", "İzmir Tramvay", "https://www.tramizmir.com/gtfs/rail-tramizmir-gtfs.zip"),
]


def download(feed: Feed, data_dir: Path) -> None:
    """Dosyayı indirir. Bozuk ya da yarım inen dosya eldeki sağlam dosyanın yerini almaz."""
    target = feed.path(data_dir)
    partial = target.with_suffix(".indiriliyor")
    request = urllib.request.Request(feed.url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:
            while chunk := response.read(1 << 20):
                out.write(chunk)
        if not zipfile.is_zipfile(partial):
            raise ValueError(f"{feed.url} geçerli bir zip dosyası döndürmedi")
        os.replace(partial, target)
        dates = _download_dates(data_dir) | {feed.code: date.today().isoformat()}
        _dates_path(data_dir).write_text(json.dumps(dates, indent=2) + "\n", encoding="utf-8")
    finally:
        partial.unlink(missing_ok=True)


def downloaded_on(feed: Feed, data_dir: Path) -> date | None:
    """Dosyanın kendi tarihi repo klonlanınca değiştiği için ayrı bir dosyadan okunur."""
    value = _download_dates(data_dir).get(feed.code)
    return date.fromisoformat(value) if value else None


def _dates_path(data_dir: Path) -> Path:
    return data_dir / "kaynaklar.json"


def _download_dates(data_dir: Path) -> dict[str, str]:
    path = _dates_path(data_dir)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
