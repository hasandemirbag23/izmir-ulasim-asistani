"""Uygulamanın bütün SQL sorguları. Web arayüzü de asistan da bu fonksiyonları kullanır."""

from datetime import date, datetime, timedelta

from .db import Database
from .geometry import part_between
from .models import (
    Departure,
    DirectRoute,
    FeedInfo,
    Leg,
    Place,
    Ride,
    RouteDetail,
    RouteDirection,
    RouteStop,
    RouteSummary,
    ServiceSpan,
    StationDetail,
    StationRoute,
    StationSummary,
    StopPoint,
    Transfer,
)
from .service_time import service_windows, to_datetime, wait_minutes
from .text import normalize

MAX_RIDE_MINUTES = 150  # aktarmalı yolculukta ilk kalkış aralığından sonra aranan süre
TRANSFER_WALK_METERS = 300

# f adlı istasyondan geçen hatların özeti.
_ROUTES_OF_F = """
CROSS JOIN LATERAL (
    SELECT coalesce(array_agg(DISTINCT r.route_type), '{}') AS route_types,
           coalesce(array_agg(DISTINCT r.label), '{}') AS routes
    FROM routes r
    WHERE r.id IN (
        SELECT t.route_id
        FROM stops p
        JOIN stop_times st ON st.stop_id = p.id
        JOIN trips t ON t.id = st.trip_id
        WHERE p.station_id = f.id
    )
) r
"""

# Sıralama: tam eşleşme, adın başı, adın içi, en son yazım benzerliği.
_SEARCH_STATIONS = """
WITH q AS (SELECT normalize_tr(%(text)s) AS text),
found AS (
    SELECT s.id, s.name, s.lat, s.lon,
           (s.search_name = q.text) AS exact,
           (s.search_name LIKE q.text || '%%') AS prefix,
           (s.search_name LIKE '%%' || q.text || '%%') AS contains,
           similarity(s.search_name, q.text) AS score,
           (SELECT count(*) FROM stops p WHERE p.station_id = s.id) AS stop_count
    FROM stations s, q
    WHERE q.text <> ''
      AND (s.search_name LIKE '%%' || q.text || '%%' OR s.search_name %% q.text)
    ORDER BY exact DESC, prefix DESC, contains DESC, score DESC, stop_count DESC, s.id
    LIMIT %(limit)s
)
SELECT f.id, f.name, f.lat, f.lon, r.route_types, r.routes
FROM found f
""" + _ROUTES_OF_F + """
ORDER BY f.exact DESC, f.prefix DESC, f.contains DESC, f.score DESC, f.stop_count DESC, f.id
"""

# Verilen biçimlerden listede önce gelen kazanır: yazıldığı gibi, sonra eksiz halleri.
_STATIONS_BY_NAME = """
WITH ranked AS (
    SELECT s.id, s.name, s.lat, s.lon, array_position(%(names)s::text[], s.search_name) AS rank
    FROM stations s
    WHERE s.search_name = ANY(%(names)s::text[])
),
found AS (SELECT * FROM ranked WHERE rank = (SELECT min(rank) FROM ranked))
SELECT f.id, f.name, f.lat, f.lon, r.route_types, r.routes
FROM found f
""" + _ROUTES_OF_F + """
ORDER BY cardinality(r.routes) DESC, f.id
"""

_EXISTING_STATION_NAMES = """
SELECT DISTINCT search_name FROM stations WHERE search_name = ANY(%(names)s::text[])
"""

_ROUTES_BY_LABEL = """
WITH ranked AS (
    SELECT r.id, r.label, r.long_name, r.route_type, r.color,
           array_position(%(names)s::text[], normalize_tr(r.label)) AS rank
    FROM routes r
    WHERE normalize_tr(r.label) = ANY(%(names)s::text[])
)
SELECT id, label, long_name, route_type, color FROM ranked
WHERE rank = (SELECT min(rank) FROM ranked)
ORDER BY id
"""

_ROUTES_BY_TYPE = """
SELECT id, label, long_name, route_type, color FROM routes
WHERE route_type = %(type)s ORDER BY id
"""

_STATION_STOPS = "SELECT id, name, lat, lon FROM stops WHERE station_id = %(station)s ORDER BY id"

_STATION_ROUTES = """
SELECT r.id, r.label, r.long_name, r.route_type, r.color, x.direction, x.headsign
FROM (
    SELECT t.route_id, t.direction, mode() WITHIN GROUP (ORDER BY t.headsign) AS headsign
    FROM stops p
    JOIN stop_times st ON st.stop_id = p.id
    JOIN trips t ON t.id = st.trip_id
    WHERE p.station_id = %(station)s
    GROUP BY t.route_id, t.direction
) x
JOIN routes r ON r.id = x.route_id
ORDER BY r.route_type, length(r.label), r.label, x.direction
"""

# Aynı istasyonda iki kez duran sefer bir kez gösterilir (DISTINCT ON).
# EXISTS: seferin bundan sonra başka bir istasyona gitmediği, yani yolcu almadığı
# son durağı listeye girmez.
_DEPARTURES = """
WITH windows AS (
    SELECT * FROM unnest(%(days)s::date[], %(from_secs)s::int[], %(to_secs)s::int[])
        AS w(day, from_secs, to_secs)
),
found AS (
    SELECT DISTINCT ON (w.day, st.trip_id)
           w.day, st.departure_secs, st.departure_secs - w.from_secs AS wait_secs,
           t.route_id, t.headsign
    FROM windows w
    CROSS JOIN stops p
    JOIN stop_times st
      ON st.stop_id = p.id AND st.departure_secs BETWEEN w.from_secs AND w.to_secs
    JOIN trips t ON t.id = st.trip_id
    WHERE p.station_id = %(station)s
      AND t.service_id IN (SELECT active_services(w.day))
      AND (%(route)s::int IS NULL OR t.route_id = %(route)s)
      AND EXISTS (
          SELECT 1 FROM stop_times later JOIN stops lp ON lp.id = later.stop_id
          WHERE later.trip_id = st.trip_id AND later.stop_sequence > st.stop_sequence
            AND lp.station_id <> p.station_id
      )
    ORDER BY w.day, st.trip_id, st.departure_secs
)
SELECT f.day, f.departure_secs, f.wait_secs, f.route_id, f.headsign, r.label, r.route_type
FROM found f
JOIN routes r ON r.id = f.route_id
ORDER BY f.wait_secs, length(r.label), r.label, f.headsign
LIMIT %(limit)s
"""

_SEARCH_ROUTES = """
WITH q AS (SELECT normalize_tr(%(text)s) AS text)
SELECT r.id, r.label, r.long_name, r.route_type, r.color
FROM routes r, q
WHERE q.text <> ''
  AND (r.search_name LIKE '%%' || q.text || '%%' OR q.text <%% r.search_name)
ORDER BY (normalize_tr(r.label) = q.text) DESC,
         (r.search_name LIKE q.text || '%%') DESC,
         word_similarity(q.text, r.search_name) DESC,
         length(r.label), r.label
LIMIT %(limit)s
"""

_ROUTE = "SELECT id, label, long_name, route_type, color FROM routes WHERE id = %(route)s"

_ROUTE_SPANS = """
SELECT direction, mode() WITHIN GROUP (ORDER BY headsign) AS headsign,
       min(departure_secs) AS first_secs, max(departure_secs) AS last_secs,
       count(*) AS trip_count
FROM trips
WHERE route_id = %(route)s AND service_id IN (SELECT active_services(%(day)s))
GROUP BY direction
ORDER BY direction
"""

# Her yön için en çok sefer yapılan güzergâhtan bir örnek sefer seçilir.
_ROUTE_DIRECTIONS = """
SELECT DISTINCT ON (direction) direction, headsign, min(id) AS trip_id, shape_id
FROM trips
WHERE route_id = %(route)s
GROUP BY direction, headsign, shape_id, last_sequence
ORDER BY direction, count(*) DESC, trip_id
"""

_TRIP_STOPS = """
SELECT p.station_id, p.name, p.lat, p.lon
FROM stop_times st JOIN stops p ON p.id = st.stop_id
WHERE st.trip_id = %(trip)s
ORDER BY st.stop_sequence
"""

# Hattın iki durak arasını en az durakla giden bir seferi.
_RIDE = """
SELECT t.id AS trip_id, t.shape_id, a.stop_sequence AS first, b.stop_sequence AS last,
       r.label, r.route_type
FROM stops pa
JOIN stop_times a ON a.stop_id = pa.id
JOIN stop_times b ON b.trip_id = a.trip_id AND b.stop_sequence > a.stop_sequence
JOIN stops pb ON pb.id = b.stop_id
JOIN trips t ON t.id = a.trip_id
JOIN routes r ON r.id = t.route_id
WHERE t.route_id = %(route)s AND pa.station_id = %(origin)s AND pb.station_id = %(destination)s
ORDER BY b.stop_sequence - a.stop_sequence, t.id
LIMIT 1
"""

_RIDE_STOPS = """
SELECT p.station_id, p.name, p.lat, p.lon
FROM stop_times st JOIN stops p ON p.id = st.stop_id
WHERE st.trip_id = %(trip)s AND st.stop_sequence BETWEEN %(first)s AND %(last)s
ORDER BY st.stop_sequence
"""

_SHAPE = "SELECT points FROM shapes WHERE id = %(shape)s"

_DIRECT_ROUTES = """
SELECT r.id AS route_id, r.label AS route, r.route_type, x.headsign, x.stop_count, x.minutes
FROM (
    SELECT t.route_id, t.direction,
           mode() WITHIN GROUP (ORDER BY t.headsign) AS headsign,
           min(b.stop_sequence - a.stop_sequence) AS stop_count,
           round(percentile_cont(0.5) WITHIN GROUP (
               ORDER BY b.arrival_secs - a.departure_secs) / 60)::int AS minutes
    FROM stops pa
    JOIN stop_times a ON a.stop_id = pa.id
    JOIN stop_times b ON b.trip_id = a.trip_id AND b.stop_sequence > a.stop_sequence
    JOIN stops pb ON pb.id = b.stop_id
    JOIN trips t ON t.id = a.trip_id
    WHERE pa.station_id = %(origin)s AND pb.station_id = %(destination)s
    GROUP BY t.route_id, t.direction
) x
JOIN routes r ON r.id = x.route_id
ORDER BY x.stop_count, length(r.label), r.label
"""

# "Narlıdere" hem tek bir durağın hem bir semtin adıdır. Semt, adı bu sözle başlayan ve
# birbirine yakın duraklardır: "Narlıdere İtfaiye", "Narlıdere Cami"...
_AREA_AROUND = """
SELECT s.id, s.name, s.lat, s.lon
FROM stations c
JOIN stations s ON s.search_name = c.search_name OR s.search_name LIKE c.search_name || ' %%'
WHERE c.id = %(station)s
"""

_AREA_BY_NAME = """
SELECT s.id, s.name, s.lat, s.lon FROM stations s
WHERE s.search_name = %(name)s OR s.search_name LIKE %(name)s || ' %%'
ORDER BY s.search_name, s.id
"""

_KNOWN_PLACES = """
SELECT v AS wanted, bool_or(s.search_name = v) AS exact, min(s.name) AS name
FROM unnest(%(names)s::text[]) v
JOIN stations s ON s.search_name = v OR s.search_name LIKE v || ' %%'
WHERE length(v) >= 4
GROUP BY v
"""

_KNOWN_ROUTES = """
SELECT normalize_tr(label) AS wanted, min(label) AS label
FROM routes WHERE normalize_tr(label) = ANY(%(names)s) GROUP BY 1
"""

_WITHIN_WALK = """
SELECT DISTINCT s.id, s.name, s.lat, s.lon
FROM stations c
JOIN stations s
  ON s.lat BETWEEN c.lat - 0.01 AND c.lat + 0.01 AND s.lon BETWEEN c.lon - 0.01 AND c.lon + 0.01
 AND sqrt(power((s.lat - c.lat) * 111300, 2)
          + power((s.lon - c.lon) * 111300 * cos(radians(c.lat)), 2)) <= %(meters)s
WHERE c.id = ANY(%(stations)s)
"""

# Durağın kendisinde ve yürüme mesafesinde, her durakta her araç türünden kaç hat var?
_KINDS_NEARBY = """
WITH nearby AS (
    SELECT s.id, s.name,
           sqrt(power((s.lat - c.lat) * 111300, 2)
                + power((s.lon - c.lon) * 111300 * cos(radians(c.lat)), 2)) AS meters
    FROM stations c
    JOIN stations s ON s.lat BETWEEN c.lat - 0.01 AND c.lat + 0.01
                   AND s.lon BETWEEN c.lon - 0.01 AND c.lon + 0.01
    WHERE c.id = %(station)s
)
SELECT n.name, round(n.meters)::int AS meters, r.route_type, count(DISTINCT r.id) AS routes
FROM nearby n
JOIN stops p ON p.station_id = n.id
JOIN stop_times st ON st.stop_id = p.id
JOIN trips t ON t.id = st.trip_id
JOIN routes r ON r.id = t.route_id
WHERE n.meters <= %(meters)s
GROUP BY n.id, n.name, n.meters, r.route_type
ORDER BY n.meters
"""

# Hangi durak çiftleri arasında aktarmasız hat var?
_CONNECTED_STATIONS = """
SELECT DISTINCT pa.station_id AS origin, pb.station_id AS destination
FROM stops pa
JOIN stop_times a ON a.stop_id = pa.id
JOIN stop_times b ON b.trip_id = a.trip_id AND b.stop_sequence > a.stop_sequence
JOIN stops pb ON pb.id = b.stop_id
WHERE pa.station_id = ANY(%(origins)s) AND pb.station_id = ANY(%(destinations)s)
"""

# İki semtin durakları arasında, her hat için en az duraklı yolculuk.
_DIRECT_ROUTES_BETWEEN = """
WITH found AS (
    SELECT DISTINCT ON (t.route_id)
           t.route_id, t.headsign, b.stop_sequence - a.stop_sequence AS stop_count,
           sa.name AS origin, sb.name AS destination,
           sa.id AS origin_id, sb.id AS destination_id,
           round(percentile_cont(0.5) WITHIN GROUP (
               ORDER BY b.arrival_secs - a.departure_secs) / 60)::int AS minutes
    FROM stops pa
    JOIN stations sa ON sa.id = pa.station_id
    JOIN stop_times a ON a.stop_id = pa.id
    JOIN stop_times b ON b.trip_id = a.trip_id AND b.stop_sequence > a.stop_sequence
    JOIN stops pb ON pb.id = b.stop_id
    JOIN stations sb ON sb.id = pb.station_id
    JOIN trips t ON t.id = a.trip_id
    WHERE pa.station_id = ANY(%(origins)s) AND pb.station_id = ANY(%(destinations)s)
      AND pa.station_id <> pb.station_id
    GROUP BY t.route_id, t.headsign, stop_count, sa.id, sb.id
    ORDER BY t.route_id, stop_count, sa.id, sb.id, t.headsign
)
SELECT f.route_id, r.label AS route, r.route_type, f.headsign, f.stop_count,
       f.origin, f.destination, f.origin_id, f.destination_id, f.minutes
FROM found f
JOIN routes r ON r.id = f.route_id
ORDER BY f.stop_count, length(r.label), r.label
"""

# Tek aktarmayla en erken varış. Saatler sorulan ana göre saniyedir (departs = 0: şimdi); böylece
# dünün, bugünün ve yarının servisleri aynı eksende karşılaştırılır.
# leg1: binilecek duraklardan ulaşılan her durağa en erken varış.
# leg2: inilecek duraklara giden seferler ve bunlara binilebilecek duraklar.
_TRANSFERS = """
WITH running AS MATERIALIZED (
    SELECT d.base, active_services(d.day) AS service_id
    FROM unnest(%(days)s::date[], %(bases)s::int[]) AS d(day, base)
),
leg1 AS MATERIALIZED (
    SELECT DISTINCT ON (px.station_id)
           px.station_id, t.id AS trip_id, t.route_id, pa.station_id AS origin_id,
           a.departure_secs - s.base AS departs, x.arrival_secs - s.base AS arrives
    FROM running s
    CROSS JOIN stops pa
    JOIN stop_times a ON a.stop_id = pa.id
     AND a.departure_secs BETWEEN s.base AND s.base + %(wait)s
    JOIN trips t ON t.id = a.trip_id AND t.service_id = s.service_id
    JOIN stop_times x ON x.trip_id = t.id AND x.stop_sequence > a.stop_sequence
    JOIN stops px ON px.id = x.stop_id
    WHERE pa.station_id = ANY(%(origins)s)
    ORDER BY px.station_id, arrives, departs DESC
),
leg2 AS MATERIALIZED (
    SELECT t.id AS trip_id, t.route_id, py.station_id, pb.station_id AS destination_id,
           y.departure_secs - s.base AS departs, b.arrival_secs - s.base AS arrives
    FROM running s
    CROSS JOIN stops pb
    JOIN stop_times b ON b.stop_id = pb.id
     AND b.departure_secs BETWEEN s.base AND s.base + %(wait)s + %(ride)s
    JOIN trips t ON t.id = b.trip_id AND t.service_id = s.service_id
    JOIN stop_times y ON y.trip_id = t.id AND y.stop_sequence < b.stop_sequence
    JOIN stops py ON py.id = y.stop_id
    WHERE pb.station_id = ANY(%(destinations)s)
),
-- Ayrı adımlar: planlayıcı aksi halde bütün durak çiftlerinin uzaklığını hesaplıyor (2 sn).
reached AS MATERIALIZED (
    SELECT id, name, lat, lon FROM stations WHERE id IN (SELECT station_id FROM leg1)
),
boarding AS MATERIALIZED (
    SELECT id, name, lat, lon FROM stations WHERE id IN (SELECT station_id FROM leg2)
),
walks AS MATERIALIZED (
    SELECT * FROM (
        SELECT c.id AS off_id, c.name AS off_name, n.id AS on_id, n.name AS on_name,
               sqrt(power((n.lat - c.lat) * 111300, 2)
                    + power((n.lon - c.lon) * 111300 * cos(radians(c.lat)), 2)) AS meters
        FROM reached c
        JOIN boarding n ON n.lat BETWEEN c.lat - 0.005 AND c.lat + 0.005
                       AND n.lon BETWEEN c.lon - 0.005 AND c.lon + 0.005
    ) near WHERE meters <= %(walk)s
),
found AS (
    SELECT DISTINCT ON (l1.route_id, l2.route_id)
           l1.route_id AS route1, l1.origin_id, l1.departs AS departs1, l1.arrives AS arrives1,
           w.off_id, w.off_name, w.on_id, w.on_name, round(w.meters)::int AS walk_meters,
           l2.route_id AS route2, l2.destination_id, l2.departs AS departs2,
           l2.arrives AS arrives2
    FROM leg1 l1
    JOIN walks w ON w.off_id = l1.station_id
    JOIN leg2 l2 ON l2.station_id = w.on_id AND l2.route_id <> l1.route_id
     -- 2 dakika pay ve saniyede 1 metre yürüyüş
     AND l2.departs >= l1.arrives + 120 + w.meters
    ORDER BY l1.route_id, l2.route_id, l2.arrives, l1.departs DESC, w.meters
)
SELECT f.*, r1.label AS label1, r1.route_type AS type1, r2.label AS label2,
       r2.route_type AS type2, o.name AS origin, d.name AS destination
FROM found f
JOIN routes r1 ON r1.id = f.route1
JOIN routes r2 ON r2.id = f.route2
JOIN stations o ON o.id = f.origin_id
JOIN stations d ON d.id = f.destination_id
ORDER BY f.arrives2, f.departs1 DESC, f.walk_meters
LIMIT 3
"""

# Yazım hatası düzeltmesi için durak adlarında geçen, uzunluğu yakın sözcükler.
_SIMILAR_WORDS = """
SELECT DISTINCT w AS word, w LIKE %(word)s || '%%' AS known
FROM stations, unnest(string_to_array(search_name, ' ')) w
WHERE w LIKE %(word)s || '%%'
   OR (left(w, 1) = left(%(word)s, 1) AND abs(length(w) - length(%(word)s)) <= 1)
"""

# Araç türüne göre hat ve istasyon sayısı; türü boş satır genel toplamdır. Durağın türü oradan
# geçen herhangi bir seferden okunur: bütün seferleri taramak yarım saniyeden uzun sürüyor,
# bu veride ise aynı durağı (stop_id) paylaşan iki tür yok.
_TOTALS = """
WITH stop_types AS (
    SELECT p.station_id, one.route_type
    FROM stops p
    CROSS JOIN LATERAL (
        SELECT r.route_type
        FROM stop_times st
        JOIN trips t ON t.id = st.trip_id
        JOIN routes r ON r.id = t.route_id
        WHERE st.stop_id = p.id
        LIMIT 1
    ) one
)
SELECT r.route_type, count(*) AS routes,
       (SELECT count(DISTINCT s.station_id) FROM stop_types s
        WHERE s.route_type = r.route_type) AS stations
FROM routes r GROUP BY r.route_type
UNION ALL
SELECT NULL, (SELECT count(*) FROM routes), (SELECT count(*) FROM stations)
"""

_FEEDS = """
SELECT f.name, f.url, f.downloaded_on,
       least(min(s.start_date), min(e.date)) AS valid_from,
       greatest(max(s.end_date), max(e.date)) AS valid_until
FROM feeds f
JOIN services s ON s.feed_id = f.id
LEFT JOIN service_exceptions e ON e.service_id = s.id
GROUP BY f.id
ORDER BY f.id
"""


def search_stations(db: Database, text: str, limit: int = 10) -> list[StationSummary]:
    rows = db.fetch("durak_ara", _SEARCH_STATIONS, {"text": text, "limit": limit})
    return [StationSummary(**row) for row in rows]


def stations_by_name(db: Database, names: list[str]) -> list[StationSummary]:
    rows = db.fetch("durak_ada_gore", _STATIONS_BY_NAME, {"names": names})
    return [StationSummary(**row) for row in rows]


def existing_station_names(db: Database, names: list[str]) -> list[str]:
    rows = db.fetch("durak_adi_var_mi", _EXISTING_STATION_NAMES, {"names": names})
    return [row["search_name"] for row in rows]


def routes_by_label(db: Database, names: list[str]) -> list[RouteSummary]:
    rows = db.fetch("hat_ada_gore", _ROUTES_BY_LABEL, {"names": names})
    return [RouteSummary(**row) for row in rows]


def routes_by_type(db: Database, route_type: int) -> list[RouteSummary]:
    rows = db.fetch("hat_ture_gore", _ROUTES_BY_TYPE, {"type": route_type})
    return [RouteSummary(**row) for row in rows]


def get_station(db: Database, station_id: int) -> StationDetail | None:
    stops = db.fetch("istasyon_duraklari", _STATION_STOPS, {"station": station_id})
    if not stops:
        return None
    return StationDetail(
        id=station_id,
        name=stops[0]["name"],
        lat=sum(s["lat"] for s in stops) / len(stops),
        lon=sum(s["lon"] for s in stops) / len(stops),
        stops=[StopPoint(**s) for s in stops],
        routes=station_routes(db, station_id),
    )


def station_routes(db: Database, station_id: int) -> list[StationRoute]:
    rows = db.fetch("duraktan_gecen_hatlar", _STATION_ROUTES, {"station": station_id})
    return [StationRoute(**row) for row in rows]


def upcoming_departures(
    db: Database,
    station_id: int,
    now: datetime,
    minutes: int,
    route_id: int | None = None,
    limit: int = 50,
) -> list[Departure]:
    windows = service_windows(now, minutes)
    rows = db.fetch(
        "yaklasan_seferler",
        _DEPARTURES,
        {
            "station": station_id,
            "route": route_id,
            "days": [w.day for w in windows],
            "from_secs": [w.from_secs for w in windows],
            "to_secs": [w.to_secs for w in windows],
            "limit": limit,
        },
    )
    return [
        Departure(
            route_id=row["route_id"],
            route=row["label"],
            route_type=row["route_type"],
            headsign=row["headsign"],
            departs_at=(departs_at := to_datetime(row["day"], row["departure_secs"])),
            wait_minutes=wait_minutes(now, departs_at),
        )
        for row in rows
    ]


def search_routes(db: Database, text: str, limit: int = 10) -> list[RouteSummary]:
    rows = db.fetch("hat_ara", _SEARCH_ROUTES, {"text": text, "limit": limit})
    return [RouteSummary(**row) for row in rows]


def route_summary(db: Database, route_id: int) -> RouteSummary | None:
    rows = db.fetch("hat", _ROUTE, {"route": route_id})
    return RouteSummary(**rows[0]) if rows else None


def route_spans(db: Database, route_id: int, day: date) -> list[ServiceSpan]:
    """Hattın verilen gündeki ilk ve son seferi. Son sefer ertesi güne sarkabilir."""
    rows = db.fetch("hat_ilk_son_sefer", _ROUTE_SPANS, {"route": route_id, "day": day})
    return [
        ServiceSpan(
            direction=row["direction"],
            headsign=row["headsign"],
            first=to_datetime(day, row["first_secs"]),
            last=to_datetime(day, row["last_secs"]),
            trip_count=row["trip_count"],
        )
        for row in rows
    ]


def get_route(db: Database, route_id: int, day: date) -> RouteDetail | None:
    route = route_summary(db, route_id)
    if route is None:
        return None
    spans = {span.direction: span for span in route_spans(db, route_id, day)}
    directions = []
    for row in db.fetch("hat_yonleri", _ROUTE_DIRECTIONS, {"route": route_id}):
        stops = db.fetch("sefer_duraklari", _TRIP_STOPS, {"trip": row["trip_id"]})
        shape = db.fetch("hat_cizgisi", _SHAPE, {"shape": row["shape_id"]})
        directions.append(
            RouteDirection(
                direction=row["direction"],
                headsign=row["headsign"],
                stops=[RouteStop(**stop) for stop in stops],
                shape=shape[0]["points"] if shape else None,
                today=spans.get(row["direction"]),
            )
        )
    return RouteDetail(**route.model_dump(), day=day, directions=directions)


def ride(db: Database, route_id: int, origin_id: int, destination_id: int) -> Ride | None:
    """Yolculuğun durakları ve çizgisi. Çizgisi yayımlanmamış hatta duraklar birleştirilir."""
    found = db.fetch(
        "yolculuk", _RIDE,
        {"route": route_id, "origin": origin_id, "destination": destination_id},
    )
    if not found:
        return None
    trip = found[0]
    stops = [
        RouteStop(**row)
        for row in db.fetch(
            "yolculuk_duraklari", _RIDE_STOPS,
            {"trip": trip["trip_id"], "first": trip["first"], "last": trip["last"]},
        )
    ]
    ends = [(stops[0].lat, stops[0].lon), (stops[-1].lat, stops[-1].lon)]
    shape = db.fetch("hat_cizgisi", _SHAPE, {"shape": trip["shape_id"]})
    line = part_between(shape[0]["points"], *ends) if shape else [(s.lat, s.lon) for s in stops]
    return Ride(route=trip["label"], route_type=trip["route_type"], stops=stops, line=line)


def direct_routes(db: Database, origin_id: int, destination_id: int) -> list[DirectRoute]:
    rows = db.fetch(
        "aktarmasiz_hatlar", _DIRECT_ROUTES, {"origin": origin_id, "destination": destination_id}
    )
    return [DirectRoute(**row) for row in rows]


def area_around(db: Database, station_id: int) -> list[Place]:
    rows = db.fetch("semt_duraklari", _AREA_AROUND, {"station": station_id})
    return [Place(**row) for row in rows]


def area_by_name(db: Database, name: str) -> list[Place]:
    return [Place(**row) for row in db.fetch("semt_ada_gore", _AREA_BY_NAME, {"name": name})]


def known_places(db: Database, names: list[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Adlardan hangileri bir durağın tam adı, hangileri yalnızca başı ("Buca ...")."""
    exact, starts = {}, {}
    for row in db.fetch("gecen_duraklar", _KNOWN_PLACES, {"names": names}):
        words = row["name"].split()
        shown = next(
            (
                part for n in range(1, len(words) + 1)
                if normalize(part := " ".join(words[:n])) == row["wanted"]
            ),
            row["wanted"],
        )
        (exact if row["exact"] else starts)[row["wanted"]] = shown
    return exact, starts


def known_routes(db: Database, names: list[str]) -> dict[str, str]:
    rows = db.fetch("gecen_hatlar", _KNOWN_ROUTES, {"names": names})
    return {row["wanted"]: row["label"] for row in rows}


def within_walk(db: Database, station_ids: list[int], meters: int) -> list[Place]:
    """Verilen durakların kendileri ve yürüme mesafesindeki duraklar."""
    params = {"stations": station_ids, "meters": meters}
    return [Place(**row) for row in db.fetch("yurume_mesafesi", _WITHIN_WALK, params)]


def kinds_nearby(db: Database, station_id: int, meters: int) -> list[dict]:
    """name, meters, route_type, routes; en yakından uzağa. Durağın kendisi 0 metredir."""
    return db.fetch("yakindaki_turler", _KINDS_NEARBY, {"station": station_id, "meters": meters})


def connected_stations(
    db: Database, origin_ids: list[int], destination_ids: list[int]
) -> list[tuple[int, int]]:
    rows = db.fetch(
        "bagli_duraklar",
        _CONNECTED_STATIONS,
        {"origins": origin_ids, "destinations": destination_ids},
    )
    return [(row["origin"], row["destination"]) for row in rows]


def direct_routes_between(
    db: Database, origin_ids: list[int], destination_ids: list[int]
) -> list[DirectRoute]:
    rows = db.fetch(
        "semtler_arasi_hatlar",
        _DIRECT_ROUTES_BETWEEN,
        {"origins": origin_ids, "destinations": destination_ids},
    )
    return [DirectRoute(**row) for row in rows]


def transfers(
    db: Database, origin_ids: list[int], destination_ids: list[int], now: datetime, wait: int
) -> list[Transfer]:
    """now'dan sonraki wait dakika içinde yola çıkan, tek aktarmalı en erken varışlar."""
    windows = service_windows(now, wait + MAX_RIDE_MINUTES)
    rows = db.fetch(
        "aktarmali_yollar",
        _TRANSFERS,
        {
            "origins": origin_ids,
            "destinations": destination_ids,
            "days": [w.day for w in windows],
            "bases": [w.from_secs for w in windows],
            "wait": wait * 60,
            "ride": MAX_RIDE_MINUTES * 60,
            "walk": TRANSFER_WALK_METERS,
        },
    )

    def at(secs: int) -> datetime:
        return now + timedelta(seconds=secs)

    return [
        Transfer(
            first=Leg(
                route_id=row["route1"], route=row["label1"], route_type=row["type1"],
                origin_id=row["origin_id"], origin=row["origin"],
                destination_id=row["off_id"], destination=row["off_name"],
                departs_at=at(row["departs1"]), arrives_at=at(row["arrives1"]),
            ),
            second=Leg(
                route_id=row["route2"], route=row["label2"], route_type=row["type2"],
                origin_id=row["on_id"], origin=row["on_name"],
                destination_id=row["destination_id"], destination=row["destination"],
                departs_at=at(row["departs2"]), arrives_at=at(row["arrives2"]),
            ),
            walk_meters=row["walk_meters"],
        )
        for row in rows
    ]


def similar_words(db: Database, word: str) -> tuple[bool, list[str]]:
    """Sözcük bir durak adında geçiyor mu, geçmiyorsa ona uzunluğu yakın olanlar."""
    rows = db.fetch("benzer_sozcukler", _SIMILAR_WORDS, {"word": word})
    return any(row["known"] for row in rows), [row["word"] for row in rows]


def totals(db: Database) -> dict[int | None, tuple[int, int]]:
    """Araç türü -> (hat sayısı, istasyon sayısı); None anahtarı bütün veridir."""
    rows = db.fetch("toplamlar", _TOTALS)
    return {row["route_type"]: (row["routes"], row["stations"]) for row in rows}


def feeds(db: Database) -> list[FeedInfo]:
    return [FeedInfo(**row) for row in db.fetch("veri_kaynaklari", _FEEDS)]
