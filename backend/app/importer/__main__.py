"""Komut: python -m app.importer [--indir] [--zorla]"""

import argparse
import os
import time
from pathlib import Path

import psycopg

from .feeds import FEEDS, download
from .load import fingerprint, import_all, loaded_fingerprint


def main() -> None:
    parser = argparse.ArgumentParser(description="GTFS verisini PostgreSQL'e aktarır.")
    parser.add_argument("--indir", action="store_true", help="veriyi kaynağından yeniden indir")
    parser.add_argument("--zorla", action="store_true", help="veri değişmemiş olsa da aktar")
    args = parser.parse_args()

    data_dir = Path(os.environ.get("DATA_DIR", "../data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    for feed in FEEDS:
        if args.indir or not feed.path(data_dir).exists():
            print(f"İndiriliyor: {feed.name}")
            download(feed, data_dir)

    with psycopg.connect() as conn:  # bağlantı bilgileri PGHOST, PGUSER... değişkenlerinden
        if not args.zorla and loaded_fingerprint(conn) == fingerprint(data_dir):
            print("Veri güncel, aktarma atlandı. (Yine de aktarmak için: --zorla)")
            return
        conn.commit()

        started = time.perf_counter()
        print("Veri aktarılıyor, yaklaşık bir dakika sürebilir...")
        counts = import_all(conn, data_dir)
        for table, rows in counts.items():
            print(f"  {table:<20}{rows:>10,}".replace(",", "."))
        print(f"Tamamlandı: {time.perf_counter() - started:.1f} sn")


if __name__ == "__main__":
    main()
