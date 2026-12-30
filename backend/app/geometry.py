"""Harita çizgisiyle ilgili hesaplar."""

import math

Point = tuple[float, float]


def part_between(line: list[Point], start: Point, end: Point) -> list[Point]:
    """Hat çizgisinin start'a en yakın noktasından, ondan sonra end'e en yakın noktasına kadarı.

    Hat aynı yerden iki kez geçebildiği için iki uç ayrı ayrı değil, sırası bozulmadan ve
    toplam uzaklık en az olacak biçimde birlikte seçilir.
    """
    narrowing = math.cos(math.radians(start[0]))  # boylam dereceleri kutba doğru daralır

    def apart(a: Point, b: Point) -> float:
        return math.hypot(a[0] - b[0], (a[1] - b[1]) * narrowing)

    nearest, best = 0, (math.inf, 0, 0)
    for index, point in enumerate(line):
        if apart(point, start) < apart(line[nearest], start):
            nearest = index
        total = apart(line[nearest], start) + apart(point, end)
        if total < best[0]:
            best = (total, nearest, index)
    _, first, last = best
    return [start, *map(tuple, line[first : last + 1]), end]
