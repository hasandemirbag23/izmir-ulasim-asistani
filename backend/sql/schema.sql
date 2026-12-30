-- Tablolar GTFS dosyalarının adlarını taşır. Kaynaklardaki metin kimlikler yerine
-- kısa sayısal kimlikler kullanılır: üç kaynakta aynı kimlik geçebilir ve
-- 2,2 milyon satırlık stop_times böylece daha az yer kaplar.

CREATE TABLE feeds (
    id            smallint PRIMARY KEY,
    code          text NOT NULL UNIQUE,
    name          text NOT NULL,
    url           text NOT NULL,
    timezone      text NOT NULL,
    downloaded_on date,
    imported_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE routes (
    id         integer PRIMARY KEY,
    feed_id    smallint NOT NULL,
    gtfs_id    text NOT NULL,
    short_name text,
    long_name  text NOT NULL,
    label      text GENERATED ALWAYS AS (coalesce(short_name, long_name)) STORED,
    route_type smallint NOT NULL,          -- 0 tramvay, 1 metro, 3 otobüs
    color      text,
    search_name text GENERATED ALWAYS AS
        (public.normalize_tr(coalesce(short_name, '') || ' ' || long_name)) STORED
);

-- Kullanıcının "durak" dediği yer. Yolun iki yanındaki aynı adlı duraklar tek
-- istasyondur; şehrin başka semtindeki aynı adlı durak ayrı istasyondur.
CREATE TABLE stations (
    id          integer PRIMARY KEY,
    name        text NOT NULL,
    lat         double precision NOT NULL,
    lon         double precision NOT NULL,
    search_name text GENERATED ALWAYS AS (public.normalize_tr(name)) STORED
);

CREATE TABLE stops (
    id         integer PRIMARY KEY,
    feed_id    smallint NOT NULL,
    gtfs_id    text NOT NULL,
    station_id integer NOT NULL,
    name       text NOT NULL,
    lat        double precision NOT NULL,
    lon        double precision NOT NULL
);

-- calendar.txt: servisin haftanın hangi günleri ve hangi tarihler arasında çalıştığı.
CREATE TABLE services (
    id         integer PRIMARY KEY,
    feed_id    smallint NOT NULL,
    gtfs_id    text NOT NULL,
    weekdays   boolean[] NOT NULL CHECK (cardinality(weekdays) = 7),  -- [1] pazartesi
    start_date date,                       -- yalnızca calendar_dates kullanan servislerde boş
    end_date   date
);

-- calendar_dates.txt: tek bir güne özel ekleme ya da iptal (ör. resmî tatil).
CREATE TABLE service_exceptions (
    service_id integer NOT NULL,
    date       date NOT NULL,
    is_added   boolean NOT NULL,           -- true: o gün eklendi, false: iptal edildi
    PRIMARY KEY (service_id, date)
);

-- Verilen günde çalışan servisler: haftalık takvim, eksi iptaller, artı eklemeler.
-- BEGIN ATOMIC gövdesi tablolara adla değil kimlikle bağlanır; aktarma sonunda
-- şemanın adı değiştiğinde fonksiyon bozulmaz.
CREATE FUNCTION active_services(day date) RETURNS SETOF integer
LANGUAGE sql STABLE PARALLEL SAFE
BEGIN ATOMIC
    SELECT s.id
    FROM services s
    LEFT JOIN service_exceptions e ON e.service_id = s.id AND e.date = day
    WHERE coalesce(
        e.is_added,
        day BETWEEN s.start_date AND s.end_date
            AND s.weekdays[extract(isodow FROM day)::integer]
    );
END;

CREATE TABLE shapes (
    id     integer PRIMARY KEY,
    points jsonb NOT NULL                  -- [[enlem, boylam], ...] harita çizgisi
);

CREATE TABLE trips (
    id             integer PRIMARY KEY,
    route_id       integer NOT NULL,
    service_id     integer NOT NULL,
    shape_id       integer,
    direction      smallint NOT NULL,
    headsign       text NOT NULL,          -- kaynakta yoksa seferin son durağının adı
    departure_secs integer NOT NULL,       -- ilk duraktan kalkış
    last_sequence  smallint NOT NULL       -- durak sayısını, dolayısıyla güzergâh çeşidini ayırt eder
);

-- Saatler, servis gününün başından itibaren saniyedir: 25:10:00 -> 90600.
-- "time" türü 24:00'ü aşan değerleri tutamaz.
CREATE TABLE stop_times (
    trip_id        integer NOT NULL,
    stop_sequence  smallint NOT NULL,
    stop_id        integer NOT NULL,
    arrival_secs   integer NOT NULL,
    departure_secs integer NOT NULL
);
