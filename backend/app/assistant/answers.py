"""Sorgu sonucunu modele verilecek bilgi metnine ve yedek cümleye çevirme."""

from collections import defaultdict
from datetime import date, datetime

from ..models import Departure, DirectRoute, RouteDirection, ServiceSpan, StationRoute
from ..text import normalize
from .verify import Facts, Record

ROUTE_KINDS = {0: "Tramvay", 1: "Metro", 2: "Tren", 3: "Otobüs", 4: "Vapur"}
MENTIONED = 2  # cümlede en çok bu kadar sefer ya da hat geçer, tamamı kartta listelenir


def clock(moment: datetime) -> str:
    return f"{moment:%H:%M}"


def wait(minutes: int) -> str:
    return f"{minutes} dakika sonra" if minutes > 0 else "şimdi"


def duration(minutes: int) -> str:
    """60'ın katları saat olarak yazılır: "1440 dakika" yerine "24 saat"."""
    return f"{minutes} dakika" if minutes % 60 or minutes == 60 else f"{minutes // 60} saat"


def route_name(label: str) -> str:
    return f"{label} numaralı hat" if label.isdigit() else label


def totals(counts: dict[int | None, tuple[int, int]], what: str, kind: str | None) -> str:
    """Verideki toplam hat ya da durak sayısı; tür söylendiyse yalnızca o tür."""
    def number(count: int) -> str:
        return f"{count:,}".replace(",", ".")

    index = 0 if what == "hat" else 1
    names = {normalize(name): code for code, name in ROUTE_KINDS.items()}
    if what == "arac":
        routes = number(counts.get(names[kind], (0, 0))[0])
        shown = kind.replace("otobus", "otobüs")
        return f"Araç sayısı tarife verisinde yok. Veride {routes} {shown} hattı var."
    if kind:
        count = counts.get(names[kind], (0, 0))[index]
        return f"Veride {number(count)} {kind.replace('otobus', 'otobüs')} " + (
            "hattı var." if what == "hat" else "durağı var."
        )
    parts = ", ".join(
        f"{ROUTE_KINDS.get(code, 'Diğer').lower()} {number(values[index])}"
        for code, values in sorted(counts.items(), key=lambda item: -item[1][index])
        if code is not None
    )
    text = f"Veride toplam {number(counts[None][index])} {what} var ({parts})."
    if what == "durak":
        text += " Yolun iki yanındaki aynı adlı duraklar tek durak sayılmıştır."
    return text


def _departure_lines(departures: list[Departure]) -> tuple[str, str, list[Record]]:
    shown = departures[:MENTIONED]
    lines = "\n".join(
        f"{d.route} | {d.headsign} yönü | {clock(d.departs_at)} | {wait(d.wait_minutes)}"
        for d in shown
    )
    sentence = "; ".join(
        f"{route_name(d.route)}, {d.headsign} yönü, saat {clock(d.departs_at)} "
        f"({wait(d.wait_minutes)})"
        for d in shown
    )
    records = [
        Record(value, (d.route, d.headsign))
        for d in shown
        for value in (clock(d.departs_at), f"{d.wait_minutes} dakika")
    ]
    return lines, sentence, records


def departures_in_window(station: str, minutes: int, departures: list[Departure]) -> Facts:
    lines, sentence, records = _departure_lines(departures)
    return Facts(
        text=f"Durak: {station}\nSüre: önümüzdeki {duration(minutes)}\n"
        f"Toplam sefer: {len(departures)}\n{lines}",
        fallback=f"{station} durağından önümüzdeki {duration(minutes)} içinde "
        f"{len(departures)} sefer var. "
        f"İlk seferler: {sentence}.",
        records=[*records, Record(duration(minutes))],
    )


def departures_at(station: str, day: str, start: datetime, minutes: int,
                  departures: list[Departure]) -> Facts:
    """İleri bir saatteki seferler: "kaç dakika sonra" yerine yalnızca saat yazılır."""
    shown = departures[:MENTIONED]
    when = f"{day} saat {clock(start)} sonrası {duration(minutes)}"
    lines = "\n".join(f"{d.route} | {d.headsign} yönü | {clock(d.departs_at)}" for d in shown)
    sentence = "; ".join(
        f"{route_name(d.route)}, {d.headsign} yönü, saat {clock(d.departs_at)}" for d in shown
    )
    return Facts(
        text=f"Durak: {station}\nZaman: {when}\nToplam sefer: {len(departures)}\n{lines}",
        fallback=f"{station} durağından {day} saat {clock(start)} sonrasındaki "
        f"{duration(minutes)} içinde {len(departures)} sefer var. İlk seferler: {sentence}.",
        records=[Record(clock(d.departs_at), (d.route, d.headsign)) for d in shown]
        + [Record(clock(start))],
        required=(station, day),
    )


def next_departures(station: str, departures: list[Departure]) -> Facts:
    lines, sentence, records = _departure_lines(departures)
    return Facts(
        text=f"Durak: {station}\nSonraki seferler\n{lines}",
        fallback=f"{station} durağından sonraki seferler: {sentence}.",
        records=records,
    )


def station_routes(station: str, routes: list[StationRoute]) -> Facts:
    by_kind: dict[str, list[str]] = defaultdict(list)
    for route in routes:
        labels = by_kind[ROUTE_KINDS.get(route.route_type, "Diğer")]
        if route.label not in labels:
            labels.append(route.label)
    total = sum(len(labels) for labels in by_kind.values())
    if total == 1:
        [(kind, [label])] = by_kind.items()
        return Facts(
            text=f"Durak: {station}\nGeçen tek hat: {label} ({kind.lower()})",
            fallback=f"{station} durağından yalnızca {label} geçiyor.",
            records=[],
        )
    lines = [f"{kind}: {', '.join(labels)}" for kind, labels in by_kind.items()]
    return Facts(
        text=f"Durak: {station}\nToplam hat: {total}\n" + "\n".join(lines),
        fallback=f"{station} durağından toplam {total} hat geçiyor. " + ". ".join(lines) + ".",
        records=[],
    )


def route_spans(route: str, day_name: str, day: date, spans: list[ServiceSpan]) -> Facts:
    def written(moment: datetime) -> str:
        return clock(moment) + (" (ertesi gün)" if moment.date() > day else "")

    if len(spans) == 2 and len({(s.first, s.last) for s in spans}) == 1:
        first, last = written(spans[0].first), written(spans[0].last)
        return Facts(
            text=f"Hat: {route}\nGün: {day_name}\nHer iki yön | ilk {first} | son {last}",
            fallback=f"{route} hattında {day_name} her iki yönde de ilk sefer saat {first}, "
            f"son sefer saat {last}.",
            records=[
                Record(clock(spans[0].first), ("ilk",)),
                Record(clock(spans[0].last), ("son",)),
            ],
        )

    lines = "\n".join(
        f"{s.headsign} yönü | ilk {written(s.first)} | son {written(s.last)}" for s in spans
    )
    sentence = "; ".join(
        f"{s.headsign} yönü ilk {written(s.first)}, son {written(s.last)}" for s in spans
    )
    return Facts(
        text=f"Hat: {route}\nGün: {day_name}\n{lines}",
        fallback=f"{route} hattının {day_name} ilk ve son seferleri: {sentence}.",
        records=[
            Record(clock(moment), (s.headsign, which))
            for s in spans
            for which, moment in (("ilk", s.first), ("son", s.last))
        ],
    )


def direct_routes(origin: str, destination: str, routes: list[DirectRoute]) -> Facts:
    shown = routes[:MENTIONED]
    lines = "\n".join(f"{r.route} | {r.headsign} yönü | {r.stop_count} durak" for r in shown)
    sentence = "; ".join(
        f"{route_name(r.route)}, {r.headsign} yönü, {r.stop_count} durak" for r in shown
    )
    return Facts(
        text=f"Biniş: {origin}\nİniş: {destination}\n"
        f"Toplam aktarmasız hat: {len(routes)}\n{lines}",
        fallback=f"Evet, {origin} durağından {destination} durağına aktarmasız giden "
        f"{len(routes)} hat var: {sentence}.",
        records=[Record(f"{r.stop_count} durak", (r.route, r.headsign)) for r in shown],
    )


def routes_between_areas(origin: str, destination: str, routes: list[DirectRoute]) -> Facts:
    """Semtler arası hatlar: her hattın biniş ve iniş durağı farklı olabilir, satırda yazılır."""
    best = routes[0]
    return Facts(
        text=f"Biniş semti: {origin}\nİniş semti: {destination}\n"
        f"Toplam aktarmasız hat: {len(routes)}\nEn az duraklı: {best.route} | "
        f"{best.origin} durağından {best.destination} durağına | {best.stop_count} durak",
        fallback=f"{origin} ile {destination} çevresindeki duraklar arasında aktarmasız "
        f"{len(routes)} hat var. En az duraklı olanı {route_name(best.route)}: {best.origin} "
        f"durağından {best.destination} durağına {best.stop_count} durak.",
        records=[Record(f"{best.stop_count} durak", (best.route,))],
        required=(origin, destination, best.origin, best.destination),
    )


def itinerary(route: str, directions: list[RouteDirection]) -> Facts:
    def between(direction: RouteDirection) -> list[str]:
        """Uzun güzergâhtan eşit aralıkla seçilen birkaç durak; tamamı kartta listelenir."""
        inner = direction.stops[1:-1]
        step = max(1, len(inner) // 4)
        return list(dict.fromkeys(s.name for s in inner[step // 2 :: step]))[:4]

    lines = "\n".join(
        f"{d.headsign} yönü | {len(d.stops)} durak | ilk durak {d.stops[0].name} | "
        f"son durak {d.stops[-1].name} | arada {', '.join(between(d))}"
        for d in directions
    )
    sentence = " ".join(
        f"{d.headsign} yönünde {len(d.stops)} durak var, {d.stops[0].name} durağından başlayıp "
        f"{d.stops[-1].name} durağında bitiyor."
        for d in directions
    )
    return Facts(
        text=f"Hat: {route}\nGüzergâh\n{lines}",
        fallback=f"{route} hattı: {sentence}",
        records=[Record(f"{len(d.stops)} durak", (d.headsign,)) for d in directions],
    )
