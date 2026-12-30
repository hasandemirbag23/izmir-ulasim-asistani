"""Tek aktarmalı en erken varışı ham GTFS dosyalarından hesaplayıp uygulamayla karşılaştırır.

Uygulamanın SQL sorgusunu kullanmaz: seferleri zip dosyalarından okur, bütün olasılıkları dener.
Çalıştırma: uv run python -m evals.transfers ../data [soru sayısı] [rastgele başlangıç]
"""

import csv
import io
import math
import random
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from app import queries
from app.db import Database
from app.service_time import ISTANBUL

NOW = datetime(2026, 12, 30, 15, 0, tzinfo=ISTANBUL)
WAIT = 3600
AREAS = ["balcova", "karsiyaka", "cigli", "buca", "gaziemir", "bornova", "narlidere", "urla",
         "menemen", "torbali", "uckuyular", "otogar", "bostanli", "konak", "evka 3"]


def seconds(text: str) -> int:
    hours, minutes, secs = map(int, text.split(":"))
    return hours * 3600 + minutes * 60 + secs


def read_trips(data_dir: Path, station_at: dict) -> dict:
    """(dosya, sefer) -> (hat, [(varış, kalkış, istasyonlar), ...]); yalnızca NOW günü."""
    trips = {}
    day, weekday = f"{NOW:%Y%m%d}", f"{NOW:%A}".lower()
    for path in sorted(data_dir.glob("*.zip")):
        with zipfile.ZipFile(path) as archive:
            names = {name.split("/")[-1]: name for name in archive.namelist()}

            def rows(name, archive=archive, names=names):
                return csv.DictReader(io.TextIOWrapper(archive.open(names[name]), "utf-8-sig"))

            running = {
                r["service_id"] for r in rows("calendar.txt")
                if r[weekday].strip() == "1" and r["start_date"] <= day <= r["end_date"]
            }
            labels = {
                r["route_id"]: r["route_short_name"] or r["route_long_name"]
                for r in rows("routes.txt")
            }
            stations = {
                r["stop_id"]: station_at[place(r["stop_lat"], r["stop_lon"])]
                for r in rows("stops.txt")
            }
            for r in rows("trips.txt"):
                if r["service_id"] in running:
                    trips[path, r["trip_id"]] = ((path, labels[r["route_id"]]), [])
            for r in rows("stop_times.txt"):
                if (path, r["trip_id"]) in trips:
                    trips[path, r["trip_id"]][1].append((
                        int(r["stop_sequence"]), seconds(r["arrival_time"]),
                        seconds(r["departure_time"]), stations[r["stop_id"]],
                    ))
    for _, calls in trips.values():
        calls.sort(key=lambda call: call[0])
    return trips


def place(lat, lon) -> tuple[float, float]:
    return round(float(lat), 5), round(float(lon), 5)


def earliest_arrival(trips, walks, origins: set[int], destinations: set[int]) -> int | None:
    now = NOW.hour * 3600 + NOW.minute * 60
    reached = defaultdict(list)  # istasyon -> [(varış, hat)]
    for route, calls in trips.values():
        for index, (_, _, departs, stations) in enumerate(calls):
            if stations & origins and now <= departs <= now + WAIT:
                for _, arrives, _, later in calls[index + 1:]:
                    for station in later:
                        reached[station].append((arrives, route))
    best = None
    until = now + WAIT + queries.MAX_RIDE_MINUTES * 60
    for route, calls in trips.values():
        for index, (_, arrives, departs, stations) in enumerate(calls):
            if not stations & destinations or not now <= departs <= until:
                continue
            if best is not None and arrives >= best:
                continue
            if any(
                first != route and leaves >= got_off + 120 + meters
                for _, _, leaves, boarding in calls[:index]
                for station in boarding
                for other, meters in walks[station]
                for got_off, first in reached.get(other, ())
            ):
                best = arrives
    return best


def walkable(stations: dict[int, dict]) -> dict[int, list[tuple[int, float]]]:
    cells = defaultdict(list)
    for key, s in stations.items():
        cells[int(s["lat"] * 200), int(s["lon"] * 200)].append(key)
    found = defaultdict(list)
    for key, s in stations.items():
        row, column = int(s["lat"] * 200), int(s["lon"] * 200)
        around = [(row + x, column + y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
        for other in (o for cell in around for o in cells[cell]):
            t = stations[other]
            meters = math.hypot(
                (s["lat"] - t["lat"]) * 111300,
                (s["lon"] - t["lon"]) * 111300 * math.cos(math.radians(s["lat"])),
            )
            if meters <= queries.TRANSFER_WALK_METERS:
                found[key].append((other, meters))
    return found


def main() -> None:
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    chooser = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 7)
    db = Database()
    db.open()
    station_at = defaultdict(set)
    for r in db.fetch("duraklar", "SELECT station_id, lat, lon FROM stops"):
        station_at[place(r["lat"], r["lon"])].add(r["station_id"])
    stations = {r["id"]: r for r in db.fetch("istasyonlar", "SELECT id, lat, lon FROM stations")}
    trips, walks = read_trips(Path(sys.argv[1]), station_at), walkable(stations)
    same = 0
    for _ in range(count):
        names = chooser.sample(AREAS, 2)
        ids = [[p.id for p in queries.area_by_name(db, name)] for name in names]
        found = queries.transfers(db, *ids, NOW, WAIT // 60)
        raw = earliest_arrival(trips, walks, *map(set, ids))
        expected = raw and NOW.replace(hour=0) + timedelta(seconds=raw)
        answered = found[0].second.arrives_at if found else None
        same += answered == expected
        print(" > ".join(names), answered and f"{answered:%H:%M:%S}",
              "" if answered == expected else f"FARKLI: {expected}")
    db.close()
    print(f"{same}/{count} aynı")


if __name__ == "__main__":
    main()
