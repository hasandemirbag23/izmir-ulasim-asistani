"""Aynı adlı ve birbirine yakın durakları tek istasyonda toplama."""

import math
from collections import defaultdict
from dataclasses import dataclass

MAX_DISTANCE_M = 300


@dataclass(frozen=True)
class StopPoint:
    id: int
    name: str
    key: str  # normalize_tr() çıktısı
    lat: float
    lon: float


def distance_m(a: StopPoint, b: StopPoint) -> float:
    """Kısa mesafede yeterli olan düzlem yaklaşımı."""
    dy = (a.lat - b.lat) * 111_320
    dx = (a.lon - b.lon) * 111_320 * math.cos(math.radians((a.lat + b.lat) / 2))
    return math.hypot(dx, dy)


def group_stops(stops: list[StopPoint]) -> list[list[StopPoint]]:
    """Adı aynı olup gruptaki en az bir durağa 300 metreden yakın durakları birleştirir."""
    by_name: dict[str, list[StopPoint]] = defaultdict(list)
    for stop in stops:
        by_name[stop.key].append(stop)

    groups: list[list[StopPoint]] = []
    for same_name in by_name.values():
        remaining = same_name[:]
        while remaining:
            group = [remaining.pop()]
            for member in group:  # grup büyüdükçe yeni üyelerin komşularına da bakılır
                near = [s for s in remaining if distance_m(member, s) <= MAX_DISTANCE_M]
                group.extend(near)
                remaining = [s for s in remaining if s not in near]
            groups.append(sorted(group, key=lambda s: s.id))
    return groups
