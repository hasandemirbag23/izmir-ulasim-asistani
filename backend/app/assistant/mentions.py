"""Soruda geçen durak, semt ve hat adlarını model görmeden önce veritabanından bulma.

Küçük model Türkçe ekleri adın içinde bırakabiliyor ya da adı yarım alabiliyor ("bornova
metrodan", "bucadayım"). Burada soru, eki addan ayrılmış biçimde yeniden yazılır:
"Bornova Metro durağından". Hangi fonksiyonun çağrılacağına yine model karar verir.
"""

import re
from dataclasses import dataclass
from typing import Literal

from .. import queries
from ..db import TimedDatabase
from ..text import normalize

Case = Literal["from", "to", "at", "of", "plain"]
MAX_WORDS = 6

_SUFFIXES: list[tuple[Case, str]] = [
    ("from", r"n?[dt][ae]n"),
    ("at", r"n?[dt][ae](yim|yiz|ki)?"),
    ("of", r"n?[iu]n"),
    ("to", r"[yn]?[ae]"),
]
_STOP = {"from": "durağından", "at": "durağında", "of": "durağının", "to": "durağına",
         "plain": "durağı"}
_LINE = {"from": "hattından", "at": "hattında", "of": "hattının", "to": "hattına",
         "plain": "hattı"}
_STOP_WORD = re.compile(r"(durag|durak|istasyon|taraf)(i|u)?(?P<suffix>\w*)")

# Durak adı da olsa soruda çoğunlukla kendi anlamında kullanılan sözler.
_ORDINARY = frozenset(
    """metro tramvay otobus durak hat araba arac sabah aksam gece ogle oglen bugun yarin sefer
    merkez hastane okul cami camii pazar market park universite garaj ev koy yol liman sahil
    carsamba persembe cuma cumartesi pazartesi sali saat dakika tane nere bura ora sira
    izmir ilk son kac ucret bilet kart bayram tatil eski asagi yukari""".split()
)


@dataclass(frozen=True)
class Mention:
    name: str  # veritabanındaki yazılışıyla
    case: Case
    is_route: bool = False


def find_mentions(db: TimedDatabase, question: str) -> tuple[str, list[Mention]]:
    """Adları eklerinden ayrılmış soru ve bulunan adlar, sorudaki sırayla."""
    tokens = [(m.start(), m.end()) for m in re.finditer(r"[^\W_]+", question)]
    words = [normalize(question[start:end]) for start, end in tokens]
    spans = [
        (first, last, name, case)
        for first in range(len(words))
        for last in range(first, min(len(words), first + MAX_WORDS))
        for name, case in _readings(" ".join(words[first : last + 1]))
    ]
    texts = list({name for _, _, name, _ in spans})
    stations, areas = queries.known_places(db, texts)
    routes = queries.known_routes(db, texts)

    def meaning(name: str, case: Case, following: str) -> tuple[str, bool] | None:
        if name in routes and (case != "plain" or not name.isdigit()):
            return routes[name], True
        if name.isdigit() or name in _ORDINARY or len(name) < 4:
            return None
        if name in stations:
            return stations[name], False
        # Eksiz tek söz ("yeni") semt sayılmaz; "Yeni ..." diye başlayan çok durak var.
        certain = case != "plain" or only_names or _STOP_WORD.fullmatch(following)
        return (areas[name], False) if name in areas and certain else None

    # "konak bornova", "bostanlı": mesaj yalnızca adlardan oluşuyorsa ek aranmaz.
    only_names = len(words) <= 5 and all(
        any(
            first <= i <= last and case == "plain" and name not in _ORDINARY
            and (name in stations or name in areas)
            for first, last, name, case in spans
        )
        for i in range(len(words))
    )
    taken: set[int] = set()
    chosen = []
    # Uzun ad kısaya yeğlenir: "Bornova Metro", "Bornova"dan önce.
    for first, last, name, case in sorted(spans, key=lambda s: (s[0] - s[1], s[3] != "plain")):
        following = words[last + 1] if last + 1 < len(words) else ""
        found = meaning(name, case, following)
        if not found or taken & set(range(first, last + 1)):
            continue
        between = only_names or any(w.startswith("arasi") for w in words)  # "Tınaztepe Konak arası"
        if not found[1] and case == "plain" and first == last and not between and not re.match(
            r"durag|durak|istasyon|taraf|arasi", following
        ):
            continue  # "yağmur başladı", "Fırat Üniversitesi": tek ve eksiz söz ad olmayabilir
        if not found[1] and case == "plain" and (stop := _STOP_WORD.fullmatch(following)):
            last += 1  # "Konak durağından": ek "durak" sözündedir
            case = _case_of(stop["suffix"])
        taken |= set(range(first, last + 1))
        chosen.append((first, last, Mention(found[0], case, found[1])))
    chosen.sort(key=lambda c: c[0])
    text, position = "", 0
    for first, last, mention in chosen:
        ending = (_LINE if mention.is_route else _STOP)[mention.case]
        text += question[position : tokens[first][0]] + f"{mention.name} {ending}"
        position = tokens[last][1]
    return text + question[position:], [mention for _, _, mention in chosen]


def _readings(text: str) -> list[tuple[str, Case]]:
    """Sözün olası eksiz halleri: "konaga" -> (konaga, plain), (konag, to), (konak, to)."""
    found: list[tuple[str, Case]] = [(text, "plain")]
    for case, suffix in _SUFFIXES:
        # Kaynaştırma harfi adın kendi harfi de olabilir: "altaya" -> "alta" ve "altay"
        for cut in range(1, min(len(text), 9)):
            if not re.fullmatch(rf" ?{suffix}", text[-cut:]):
                continue
            bare = text[:-cut].strip()
            found.append((bare, case))
            if bare.endswith("g"):
                found.append((bare[:-1] + "k", case))
    return found


def _case_of(suffix: str) -> Case:
    return next((c for c, pattern in _SUFFIXES if re.fullmatch(pattern, suffix)), "plain")
