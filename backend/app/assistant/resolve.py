"""Modelin sorudan çıkardığı durak ve hat adlarını veritabanındaki kayıtlarla eşleştirme."""

import re
from difflib import SequenceMatcher
from itertools import combinations
from math import cos, hypot, radians

from .. import queries
from ..db import TimedDatabase
from ..models import Place, RouteSummary, StationSummary
from ..text import name_variants, normalize

AREA_KM = 10
SUGGESTIONS = 6  # yazımı benzeyen adlardan en çok bu kadarı önerilir
MAX_OPTIONS = 30  # aynı adı taşıyan durakların hepsi gösterilir ("Çiftlik" 21 ayrı yerde var)

_STATION_WORDS = re.compile(r"\b(durak|durag|istasyon)\w*|^(binip|inip)\b|\barasi$")
_NOTHING = re.compile(r"(?!)")
_ROUTE_WORDS = re.compile(r"\b(hat|hatt|numara|nolu|otobus|sefer)(i|in|inin|li|u|un|unun|leri)?\b")


def name_as_asked(db: TimedDatabase, name: str, question: str) -> str:
    """Modelin eki yanlış yerden kestiği adı sorudan alır: "Bucadan" -> "Bucan" değil "buca".

    Veritabanında aynen bulunan ada dokunulmaz.
    """
    words, parts = normalize(question).split(), normalize(name).split()
    if queries.existing_station_names(db, name_variants(name, _STATION_WORDS)):
        return name
    asked = [
        next((w for w in words if w.startswith(p[: max(3, len(p) - 2)])), p) for p in parts
    ]
    variants = name_variants(" ".join(asked), _STATION_WORDS)
    if known := queries.existing_station_names(db, variants):
        return next(v for v in variants if v in known)
    return next((v for v in variants if queries.area_by_name(db, v)), name)


def complete_station_name(db: TimedDatabase, name: str, question: str) -> str:
    """Model adı yarım aldıysa sorudaki tam hale tamamlar: "Toki Evleri" -> "toki evleri son durak".

    Yalnızca soruda yan yana geçen sözcükler eklenir ve sonuç veritabanında aynen
    varsa kabul edilir; yani ad tahmin edilmez.
    """
    words, wanted = normalize(question).split(), normalize(name).split()
    starts = [
        i
        for i in range(len(words) - len(wanted) + 1)
        if all(w.startswith(p) for w, p in zip(words[i:], wanted, strict=False))
    ]
    longer: dict[str, int] = {}  # aranacak biçim -> kaç sözcükten geldiği
    for start in starts:
        end = start + len(wanted)
        for left in range(max(0, start - 3), start + 1):
            for right in range(end, min(len(words), end + 3) + 1):
                if right - left > len(wanted):
                    for variant in name_variants(" ".join(words[left:right]), _NOTHING):
                        longer.setdefault(variant, right - left)
    if not longer:
        return name
    known = queries.existing_station_names(db, list(longer))
    return max(known, key=lambda n: longer[n], default=name)


def station_in_question(db: TimedDatabase, question: str) -> str | None:
    """Soruda geçen, veritabanında aynen bulunan en uzun durak adı."""
    words = normalize(question).split()
    variants = {
        variant
        for start in range(len(words))
        for end in range(start + 1, min(len(words), start + 5) + 1)
        for variant in name_variants(" ".join(words[start:end]), _NOTHING)
        if len(variant) > 3
    }
    return max(queries.existing_station_names(db, list(variants)), key=len, default=None)


def split_two_stations(db: TimedDatabase, name: str) -> tuple[str, str] | None:
    """Model iki durağı tek ad sandıysa ayırır: "Seydiköy Heykel" -> (seydikoy, heykel)."""
    words = normalize(name).split()
    splits = [
        [name_variants(" ".join(part), _NOTHING) for part in (words[:i], words[i:])]
        for i in range(1, len(words))
    ]
    if not splits:
        return None
    known = set(queries.existing_station_names(db, [v for s in splits for p in s for v in p]))
    valid = []
    for split in splits:
        pair = [next((v for v in part if v in known), None) for part in split]
        if all(pair):
            valid.append(tuple(pair))
    return valid[0] if len(valid) == 1 else None


def route_in_question(db: TimedDatabase, question: str, station: str) -> RouteSummary | None:
    """Modelin atladığı hat numarası: süre olmayan, durak adına ait olmayan tek sayı."""
    without_durations = re.sub(r"\b\d+ ?(dk|dakika\w*|saat\w*)", " ", normalize(question))
    numbers = set(re.findall(r"\b\d{1,3}\b", without_durations)) - set(normalize(station).split())
    if len(numbers) != 1:
        return None
    routes = queries.routes_by_label(db, list(numbers))
    return routes[0] if len(routes) == 1 else None


def find_stations(db: TimedDatabase, name: str) -> list[StationSummary]:
    """Tek sonuç: bulundu. Birden çok: kullanıcıya sorulmalı. Boş: yok."""
    variants = name_variants(name, _STATION_WORDS)
    if exact := queries.stations_by_name(db, variants):
        return exact[:MAX_OPTIONS]
    wanted = variants[1] if len(variants) > 1 else name
    found = queries.search_stations(db, wanted, SUGGESTIONS)
    if len(found) == 1 and not _is_close(wanted, found[0].name):
        return []  # tek aday sorulmadan kabul edilir; uzak bir benzerlik bunun için yetmez
    return found


def find_area(db: TimedDatabase, name: str) -> tuple[str, list[Place]] | None:
    """Ad bir semt mi: "Buca" ya da "Buca ..." diye başlayan duraklar.

    Semt adları kodda yazılı değildir, durak adlarından çıkar.
    """
    for variant in name_variants(name, _STATION_WORDS):
        if places := queries.area_by_name(db, variant):
            words = places[0].name.split()
            lengths = range(1, len(words) + 1)
            proper = (" ".join(words[:n]) for n in lengths)
            title = next((p for p in proper if normalize(p) == variant), variant)
            return title, _district(places, variant)
    return None


def _district(places: list[Place], name: str) -> list[Place]:
    """Hem dağınık durakların hem bir ilçenin adı olan sözde ilçeyi seçer.

    "Çeşme" adlı 14 durak ayrı yerlerdedir ama "Çeşme Terminal", "Çeşme Lale"... bir aradadır;
    kastedilen orasıdır. "Cumhuriyet ..." durakları da dağınık olduğu için ayrım yapılamaz.
    """
    exact = [p for p in places if normalize(p.name) == name]
    longer = [p for p in places if normalize(p.name) != name]
    if len(longer) <= len(exact) or not has_far_namesakes(exact):
        return places
    middle = _middle(longer)
    if sum(_distance_km(p, middle) <= AREA_KM for p in longer) < 0.7 * len(longer):
        return places
    return [p for p in places if _distance_km(p, middle) <= AREA_KM]


def _middle(places: list[Place]) -> Place:
    lat = sorted(p.lat for p in places)[len(places) // 2]
    lon = sorted(p.lon for p in places)[len(places) // 2]
    return Place(id=0, name="", lat=lat, lon=lon)


def area_around(db: TimedDatabase, station_id: int) -> list[Place]:
    """Durağın kendisi ve adı onunla başlayan yakın duraklar."""
    places = queries.area_around(db, station_id)
    center = next(p for p in places if p.id == station_id)
    return [p for p in places if _distance_km(p, center) <= AREA_KM]


def has_far_namesakes(places: list[Place]) -> bool:
    """Aynı adı taşıyan uzak duraklar var mı? "Cumhuriyet" adı ayrı ilçelerde geçer."""
    return any(
        normalize(a.name) == normalize(b.name) and _distance_km(a, b) > AREA_KM
        for a, b in combinations(places, 2)
    )


def _distance_km(a: Place, b: Place) -> float:
    return hypot((a.lat - b.lat) * 111.3, (a.lon - b.lon) * 111.3 * cos(radians(a.lat)))


def origin_and_destination(db: TimedDatabase, question: str) -> tuple[str, str] | None:
    """"Balçova'dan Üçyol'a" kalıbı: -den ekli ad, ardından -e ekli ad; ikisi de veride olmalı."""
    words = normalize(question).split()

    def named(end: int, first: int, suffix: str) -> str | None:
        """words[end] ile biten, eki atılınca bir durağın ya da semtin adı olan en uzun söz."""
        for start in range(max(first, end - 4), end + 1):
            text = " ".join(words[start : end + 1])
            bare = re.sub(rf" ?{suffix}$", "", text)
            if bare == text or len(bare) < 3:
                continue
            for name in (bare, bare[:-1] + "k" if bare.endswith("g") else bare):
                if queries.area_by_name(db, name):
                    return name
        return None

    for i in range(len(words)):
        if origin := named(i, 0, "n?[dt][ae]n"):
            for j in range(i + 1, len(words)):
                if destination := named(j, i + 1, "[yn]?[ae]"):
                    return origin, destination
    return None


def is_station(db: TimedDatabase, name: str) -> bool:
    """Bu ada gerçekten yakın bir durak var mı? Uzak benzerler öneri olabilir ama sayılmaz."""
    wanted = name_variants(name, _STATION_WORDS)
    return any(_is_close(w, s.name) for s in find_stations(db, name) for w in wanted if w)


def _is_close(wanted: str, name: str) -> bool:
    wanted, name = normalize(wanted), normalize(name)
    return wanted in name or SequenceMatcher(None, wanted, name).ratio() >= 0.8


def find_routes(db: TimedDatabase, name: str) -> list[RouteSummary]:
    variants = name_variants(name, _ROUTE_WORDS)
    if exact := queries.routes_by_label(db, variants):
        return exact
    for kind, route_type in (("metro", 1), ("tramvay", 0)):
        # Model eki yanlış yerden kesebiliyor: "metronun" -> "metron"
        if any(v.startswith(kind) and len(v) <= len(kind) + 3 for v in variants):
            return queries.routes_by_type(db, route_type)
    if any(c.isdigit() for c in name):  # olmayan bir hat numarası benzeriyle değiştirilmez
        return []
    for variant in variants:
        found = queries.search_routes(db, variant, SUGGESTIONS)
        if matching := [r for r in found if variant in normalize(f"{r.label} {r.long_name}")]:
            return matching
    return []


def split_route_from_station(db: TimedDatabase, name: str) -> tuple[RouteSummary, str] | None:
    """Model hat numarasını durak adına katmışsa ayırır: "72 Konak" -> (72, Konak)."""
    first, _, rest = name.strip().partition(" ")
    if not rest or not any(c.isdigit() for c in first):
        return None
    if queries.stations_by_name(db, [normalize(name)]):  # "19 Mayıs" gibi gerçek bir durak
        return None
    routes = queries.routes_by_label(db, [normalize(first)])
    return (routes[0], rest) if len(routes) == 1 else None
