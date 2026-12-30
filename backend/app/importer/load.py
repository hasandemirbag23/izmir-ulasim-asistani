"""GTFS dosyalarını PostgreSQL'e yükleme.

Veri önce "gtfs_new" şemasına kurulur, her şey bitince "gtfs" ile yer değiştirir.
Hepsi tek işlemdedir: aktarma sürerken uygulama eski veriyle çalışmaya devam eder,
yarıda kalırsa eski veri olduğu gibi durur.
"""

import hashlib
from collections.abc import Iterable
from itertools import count
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from .feeds import FEEDS, Feed, downloaded_on
from .gtfs import GtfsZip, parse_date, parse_time
from .stations import StopPoint, group_stops

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def fingerprint(data_dir: Path) -> str:
    """Veri dosyalarının, tablo tanımlarının ve aktarma kodunun ortak özeti.

    Yalnızca veriye bakılsaydı, şema değiştiğinde eski tablolar "güncel" sayılırdı.
    """
    digest = hashlib.sha256()
    code = [*SQL_DIR.glob("*.sql"), *Path(__file__).parent.glob("*.py")]
    for path in [*(feed.path(data_dir) for feed in FEEDS), *sorted(code)]:
        digest.update(path.read_bytes())
    return digest.hexdigest()


def loaded_fingerprint(conn: psycopg.Connection) -> str | None:
    """Yüklü verinin özeti; henüz aktarma yapılmadıysa None.

    Özet bir tabloda değil şemanın açıklamasında durur, böylece tablolar değişse de okunur.
    """
    row = conn.execute("SELECT obj_description(to_regnamespace('gtfs'), 'pg_namespace')").fetchone()
    return row[0]


def import_all(conn: psycopg.Connection, data_dir: Path) -> dict[str, int]:
    with conn.transaction():
        # Aynı anda iki aktarma çalışırsa ikincisi ilkinin bitmesini bekler.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('gtfs-import'))")
        conn.execute(_read_sql("functions.sql"))
        conn.execute("DROP SCHEMA IF EXISTS gtfs_new CASCADE")
        conn.execute("CREATE SCHEMA gtfs_new")
        conn.execute("SET LOCAL search_path TO gtfs_new, public")
        conn.execute("SET LOCAL maintenance_work_mem TO '256MB'")
        conn.execute(_read_sql("schema.sql"))

        loader = _Loader(conn)
        for feed in FEEDS:
            loader.load_feed(feed, data_dir)
        loader.load_stations()

        conn.execute(_read_sql("indexes.sql"))
        conn.execute("DROP SCHEMA IF EXISTS gtfs CASCADE")
        conn.execute("ALTER SCHEMA gtfs_new RENAME TO gtfs")
        conn.execute(
            sql.SQL("COMMENT ON SCHEMA gtfs IS {}").format(sql.Literal(fingerprint(data_dir)))
        )

    # Sorgu planlayıcısı doğru index'i seçebilsin diye istatistikler; VACUUM ise
    # INCLUDE'lu index'in tabloya hiç gitmeden okunabilmesi için gerekir.
    conn.autocommit = True
    for table in loader.counts:
        conn.execute(sql.SQL("VACUUM ANALYZE gtfs.{}").format(sql.Identifier(table)))
    return loader.counts


def _read_sql(name: str) -> str:
    return (SQL_DIR / name).read_text(encoding="utf-8")


class _Loader:
    def __init__(self, conn: psycopg.Connection):
        self._conn = conn
        self._ids = {t: count(1) for t in ("routes", "services", "shapes", "stops", "trips")}
        self._stops: list[tuple] = []
        self.counts: dict[str, int] = {}

    def load_feed(self, feed: Feed, data_dir: Path) -> None:
        gtfs = GtfsZip(feed.path(data_dir))
        timezone = next(gtfs.rows("agency.txt"))["agency_timezone"]
        self._copy(
            "feeds",
            ("id", "code", "name", "url", "timezone", "downloaded_on"),
            [(feed.id, feed.code, feed.name, feed.url, timezone, downloaded_on(feed, data_dir))],
        )
        routes = self._load_routes(feed, gtfs)
        services = self._load_services(feed, gtfs)
        shapes = self._load_shapes(gtfs)
        stops, stop_names = self._read_stops(feed, gtfs)
        self._load_trips(gtfs, routes, services, shapes, stops, stop_names)

    def load_stations(self) -> None:
        """Üç kaynağın durakları birlikte gruplanır; böylece otobüs ve metro durağı birleşebilir."""
        names = [name for _, _, _, name, _, _ in self._stops]
        keys = self._conn.execute(
            "SELECT normalize_tr(n) FROM unnest(%s::text[]) WITH ORDINALITY t(n, i) ORDER BY i",
            (names,),
        ).fetchall()
        points = [
            StopPoint(stop_id, name, key, lat, lon)
            for (stop_id, _, _, name, lat, lon), (key,) in zip(self._stops, keys, strict=True)
        ]
        groups = group_stops(points)
        station_of = {s.id: i for i, group in enumerate(groups, 1) for s in group}
        self._copy(
            "stations",
            ("id", "name", "lat", "lon"),
            (
                (i, g[0].name, sum(s.lat for s in g) / len(g), sum(s.lon for s in g) / len(g))
                for i, g in enumerate(groups, 1)
            ),
        )
        self._copy(
            "stops",
            ("id", "feed_id", "gtfs_id", "name", "lat", "lon", "station_id"),
            ((*stop, station_of[stop[0]]) for stop in self._stops),
        )

    def _load_routes(self, feed: Feed, gtfs: GtfsZip) -> dict[str, int]:
        ids: dict[str, int] = {}
        rows = []
        by_short_name: dict[str, int] = {}
        for r in gtfs.rows("routes.txt"):
            short, long = r["route_short_name"].strip(), r["route_long_name"].strip()
            if short in by_short_name:  # metro, M1'in iki yönünü ayrı hat olarak veriyor
                ids[r["route_id"]] = by_short_name[short]
                continue
            ids[r["route_id"]] = route_id = next(self._ids["routes"])
            if short:
                by_short_name[short] = route_id
            color = r.get("route_color") or None
            rows.append(
                (route_id, feed.id, r["route_id"], short or None, long, int(r["route_type"]), color)
            )
        self._copy(
            "routes",
            ("id", "feed_id", "gtfs_id", "short_name", "long_name", "route_type", "color"),
            rows,
        )
        return ids

    def _load_services(self, feed: Feed, gtfs: GtfsZip) -> dict[str, int]:
        ids: dict[str, int] = {}
        rows = []
        for r in gtfs.rows("calendar.txt"):
            ids[r["service_id"]] = service_id = next(self._ids["services"])
            days = [r[day] == "1" for day in WEEKDAYS]
            start, end = parse_date(r["start_date"]), parse_date(r["end_date"])
            rows.append((service_id, feed.id, r["service_id"], days, start, end))

        exceptions = []
        for r in gtfs.rows("calendar_dates.txt"):
            if r["service_id"] not in ids:  # yalnızca tek tek günlerle tanımlanmış servis
                ids[r["service_id"]] = service_id = next(self._ids["services"])
                rows.append((service_id, feed.id, r["service_id"], [False] * 7, None, None))
            exceptions.append(
                (ids[r["service_id"]], parse_date(r["date"]), r["exception_type"] == "1")
            )
        self._copy(
            "services", ("id", "feed_id", "gtfs_id", "weekdays", "start_date", "end_date"), rows
        )
        self._copy("service_exceptions", ("service_id", "date", "is_added"), exceptions)
        return ids

    def _load_shapes(self, gtfs: GtfsZip) -> dict[str, int]:
        points: dict[str, list[tuple[int, float, float]]] = {}
        for r in gtfs.rows("shapes.txt"):
            points.setdefault(r["shape_id"], []).append(
                (int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"]))
            )
        ids = {gtfs_id: next(self._ids["shapes"]) for gtfs_id in points}
        self._copy(
            "shapes",
            ("id", "points"),
            (
                (ids[gtfs_id], Jsonb([[round(lat, 6), round(lon, 6)] for _, lat, lon in sorted(p)]))
                for gtfs_id, p in points.items()
            ),
        )
        return ids

    def _read_stops(self, feed: Feed, gtfs: GtfsZip) -> tuple[dict[str, int], dict[int, str]]:
        ids: dict[str, int] = {}
        names: dict[int, str] = {}
        for r in gtfs.rows("stops.txt"):
            ids[r["stop_id"]] = stop_id = next(self._ids["stops"])
            names[stop_id] = name = r["stop_name"].strip()
            self._stops.append(
                (stop_id, feed.id, r["stop_id"], name, float(r["stop_lat"]), float(r["stop_lon"]))
            )
        return ids, names

    def _load_trips(self, gtfs, routes, services, shapes, stops, stop_names) -> None:
        trip_rows = {r["trip_id"]: r for r in gtfs.rows("trips.txt")}
        trips = {gtfs_id: next(self._ids["trips"]) for gtfs_id in trip_rows}
        # Seferin ilk ve son durağı stop_times akarken toplanır: (sıra, kalkış) ve (sıra, durak).
        first: dict[int, tuple[int, int]] = {}
        last: dict[int, tuple[int, int]] = {}

        def stop_time_rows():
            for r in gtfs.rows("stop_times.txt"):
                trip_id, stop_id = trips[r["trip_id"]], stops[r["stop_id"]]
                sequence = int(r["stop_sequence"])
                arrival, departure = parse_time(r["arrival_time"]), parse_time(r["departure_time"])
                if trip_id not in first or sequence < first[trip_id][0]:
                    first[trip_id] = (sequence, departure)
                if trip_id not in last or sequence > last[trip_id][0]:
                    last[trip_id] = (sequence, stop_id)
                yield trip_id, sequence, stop_id, arrival, departure

        self._copy(
            "stop_times",
            ("trip_id", "stop_sequence", "stop_id", "arrival_secs", "departure_secs"),
            stop_time_rows(),
        )
        self._copy(
            "trips",
            (
                "id", "route_id", "service_id", "shape_id", "direction", "headsign",
                "departure_secs", "last_sequence",
            ),
            (
                (
                    trip_id,
                    routes[r["route_id"]],
                    services[r["service_id"]],
                    shapes.get(r.get("shape_id", "")),
                    int(r.get("direction_id") or 0),
                    ((r.get("trip_headsign") or "").strip() or stop_names[last[trip_id][1]])
                    .removesuffix(" Son Durak"),
                    first[trip_id][1],
                    last[trip_id][0],
                )
                for gtfs_id, r in trip_rows.items()
                if (trip_id := trips[gtfs_id]) in last  # durağı olmayan sefer alınmaz
            ),
        )

    def _copy(self, table: str, columns: tuple[str, ...], rows: Iterable[tuple]) -> None:
        statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
            sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, columns))
        )
        written = 0
        with self._conn.cursor() as cur, cur.copy(statement) as copy:
            for row in rows:
                copy.write_row(row)
                written += 1
        self.counts[table] = self.counts.get(table, 0) + written
