"""Modelin yazdığı cümleyi, kullanıcıya gösterilmeden önce sorgu sonucuyla karşılaştırma.

Model yalnızca kendisine verilen bilgiyi aktarmalıdır. Metin sözcük sözcük denetlenir;
veride olmayan bir sayı, saat ya da özel ad görülür görülmez akış kesilir ve cümlenin
yerine veriden üretilen yedek cümle konur.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from ..text import fix_suffixes, normalize


class UnsupportedText(Exception):
    """Model, sorgu sonucunda bulunmayan bir bilgi yazdı."""


@dataclass(frozen=True)
class Record:
    """Bir değerin hangi hat, yön ya da "ilk/son" sözüyle birlikte doğru olduğu."""

    value: str
    anchors: tuple[str, ...] = ()


@dataclass(frozen=True)
class Facts:
    text: str
    fallback: str
    records: list[Record] = field(default_factory=list)
    required: tuple[str, ...] = ()  # cümlede geçmesi şart olan adlar


_VALUE = re.compile(r"\d{1,2}[:.]\d{2}|\d+(?= dakika)|\d+(?= durak)|\d+")

# Cümle başında büyük harfle yazılabilecek, bilgi taşımayan sözcükler.
_COMMON_WORDS = set(
    """evet ilk ilki ikinci icinde ardindan sonra
    sonraki son bugun yarin bu buradan duraktan toplam otobus metro
    tramvay tren vapur onumuzdeki ayrica ise gece hat hatlar hatti diger digeri diger en kisa
    kisasi kalan geri ayni sirada siradaki her iki tum ve ile saat yani hemen daha baska
    aktarmasiz binis inis durak durag once toplam""".split()
)


class Checker:
    def __init__(self, facts: Facts) -> None:
        self._records = facts.records
        self._text = facts.text.lower()
        self._numbers = set(re.findall(r"\d+", facts.text))
        self._times = set(re.findall(r"\d{2}:\d{2}", facts.text))
        self._words = set(normalize(facts.text).split())

    def check(self, text: str) -> None:
        """Metnin tamamını denetler; desteklenmeyen bilgi varsa UnsupportedText fırlatır."""
        for match in _VALUE.finditer(text):
            self._check_value(match, text)
        # Gün bilgisi yalnızca veride varsa söylenebilir.
        for claim in ("ertesi", "yarın", "gece yarısı"):
            if claim in text.lower() and claim not in self._text:
                raise UnsupportedText(claim)
        # "Aktarmasız hat yok", "bir aktarmayla": sonuç bunu söylemiyorsa yanlış bilgidir.
        for claim in (r"\byok\b", r"\baktarma(?!s[ıi]z)"):
            if re.search(claim, text.lower()) and not re.search(claim, self._text):
                raise UnsupportedText(claim)
        # "Son sefer" iddiası da: iki seferlik listenin ikincisi günün son seferi değildir.
        if re.search(r"\bson sefer", text.lower()) and not re.search(r"\bson\b", self._text):
            raise UnsupportedText("son sefer")
        for match in re.finditer(r"[^\W\d_]+", text):
            word = match.group()
            if word[0].isupper():
                self._check_name(word)

    def _check_value(self, match: re.Match[str], text: str) -> None:
        value = match.group().replace(".", ":")
        if ":" in value:
            if value not in self._times:
                raise UnsupportedText(value)
        elif value not in self._numbers:
            raise UnsupportedText(value)
        unit = re.match(r" (dakika|durak)", text[match.end() :])
        if ":" in value or unit:
            self._check_anchors(value + (unit.group() if unit else ""), text[: match.start()])

    def _check_anchors(self, value: str, before: str) -> None:
        """Değer doğru satıra mı ait? Kendisinden önce son anılan hat ve yöne bakılır."""
        candidates = [r for r in self._records if r.value == value]
        if not candidates:
            return  # bu cevap tipinde değer bir satıra bağlı değil (ör. toplam sayılar)
        said = f" {normalize(before)} "
        for level in range(max(len(r.anchors) for r in self._records)):
            names = {r.anchors[level] for r in self._records if len(r.anchors) > level}
            found = [
                (position + len(normalize(name)), len(name), name)
                for name in names
                if (position := said.rfind(f" {normalize(name)} ")) >= 0
            ]
            if not found:
                continue
            _, _, latest = max(found)
            candidates = [
                r for r in candidates if len(r.anchors) <= level or r.anchors[level] == latest
            ]
            if not candidates:
                raise UnsupportedText(f"{value} ({latest})")

    def _check_name(self, word: str) -> None:
        plain = normalize(word)
        if len(plain) < 3 or plain in _COMMON_WORDS or plain in self._words:
            return
        if any(len(known) >= 4 and plain.startswith(known[:-1]) for known in self._words):
            return  # kesme işaretsiz ek almış ad
        raise UnsupportedText(word)


def verified_stream(facts: Facts, pieces: Iterable[str]) -> Iterator[str]:
    """Denetimden geçen metni verir. Sözcük tamamlanmadan ne denetlenir ne gösterilir."""
    checker = Checker(facts)
    text, released = "", 0
    for piece in pieces:
        text += piece
        # Son iki sözcük bekletilir: "4" sayısının "dakika" mı "durak" mı olduğu
        # bir sonraki sözcükle anlaşılır.
        words = [m.start() for m in re.finditer(r"\S+", text)]
        safe = words[-2] if len(words) >= 2 else 0
        if safe > released:
            checker.check(text[: words[-1]])
            yield fix_suffixes(text[released:safe])
            released = safe
    checker.check(text)
    said = normalize(text)
    for name in facts.required:  # son harf ekle değişebilir: "Alsancak" -> "Alsancağa"
        if normalize(name)[:-1] not in said:
            raise UnsupportedText(f"eksik: {name}")
    if not text.strip():
        raise UnsupportedText("boş cevap")
    yield fix_suffixes(text[released:].rstrip())
