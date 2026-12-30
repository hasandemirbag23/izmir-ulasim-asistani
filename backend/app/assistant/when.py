"""Soruda söylenen süre ve gün. Model bunları yanlış çevirebildiği ("24 saat" -> 24 dakika)
ya da hiç bildirmediği için ("pazar günü") doğrudan sorudan okunur.
"""

import re
from datetime import date, datetime, timedelta

from ..text import normalize

MONTHS = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül",
          "ekim", "kasım", "aralık")
WEEKDAYS = ("pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar")

_UNITS = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8,
          "dokuz": 9}
_TENS = {"on": 10, "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50}
_NUMBER = rf"(?:\d+|(?:{'|'.join(_TENS)})(?: (?:{'|'.join(_UNITS)}))?|{'|'.join(_UNITS)})"
_MINUTES = re.compile(rf"\b({_NUMBER}) ?(?:dk|dakika|dakka)")
# "8 saat kaçta gelir" ve "54 saat 9'da" sorularındaki sayı süre değil, hat numarasıdır.
_HOURS = re.compile(
    rf"\b({_NUMBER})( bucuk)? ?saat\w*\b(?! kac)(?! \d+\b(?! ?(?:dk|dakika|dakka)))"
)
_CLOCK = re.compile(r"\b([01]?\d|2[0-3])[:.][0-5]\d\b")
_CLOCK_WORDS = re.compile(r"\b(saat|sabah|aksam|gece) \d{1,2}\b(?! ?(dk|dakika|dakka))")
_DATE = re.compile(
    rf"\b(\d{{1,2}}) ({'|'.join(map(normalize, MONTHS))}) ?([dt][ae]|gunu|tarihinde)\b"
)


def asked_minutes(question: str) -> int | None:
    """"15 dk", "yarım saat", "bir buçuk saat", "1 saat 20 dakika"; süre söylenmediyse None."""
    text = normalize(re.sub(r"(\d)[.,]5(?= ?saat)", r"\1 buçuk", question))
    total = 0
    if hours := _HOURS.search(text):
        count = _to_number(hours[1])
        if count <= 24:
            total = count * 60 + (30 if hours[2] else 0)
    if re.search(r"\byarim saat", text):
        total += 30
    elif re.search(r"\bceyrek", text):
        total += 15
    if minutes := _MINUTES.search(text):
        total += _to_number(minutes[1])
    return total or None


def asked_day(question: str, today: date, about_route: bool = True) -> date | None:
    """Soruda adı geçen gün; söylenmediyse None. Hafta günü, bugün dahil ilk gelen gündür.

    about_route: soru bir hat hakkındaysa "pazar" tek başına gündür. Durak sorusunda
    "Pazar Yeri" gibi bir ad olabileceği için "pazar günü" denmesi beklenir.
    """
    text = normalize(question)
    if re.search(r"\byarin(ki)?\b", text):
        return today + timedelta(days=1)
    if re.search(r"\bobur gun", text):
        return today + timedelta(days=2)
    if found := _DATE.search(text):
        month = [normalize(m) for m in MONTHS].index(found[2]) + 1
        return _next_date(today, int(found[1]), month)
    if re.search(r"\bhafta sonu", text):
        return _next_weekday(today, 5)
    for index, name in enumerate(map(normalize, WEEKDAYS)):
        ending = r"\b(?! yeri)" if name != "pazar" or about_route else r" gun"
        if re.search(rf"\b{name}(si|yi|ya|leri|lari)?{ending}", text):
            return _next_weekday(today, index)
    return None


_AT = r"(?:['’]? ?[dt][ae]n?)?\b"
_HOUR = r"(?:[01]?\d|2[0-3])"
_SAID_CLOCK = re.compile(
    rf"\b(?:(?:sabah|akşam|aksam|gece|öğlen?|oglen?|öğleden sonra) ?)?(?:saat ?)?"
    rf"{_HOUR}[:.][0-5]\d{_AT}"
    rf"|\b(?:saat|sabah|akşam|aksam|gece|öğlen?|oglen?|öğleden sonra) ?(?:saat )?{_HOUR}"
    rf"(?: buçuk\w*)?{_AT}(?! ?(?:dk|dakika|dakka|saat|numara|ilk|son|kaç))"
    rf"|\b{_HOUR}['’]? ?[dt][ae]\b",
    re.IGNORECASE,
)


def without_clock(question: str, now: datetime) -> str:
    """Saat sözü çıkarılmış soru: "sabah 8'de" içindeki 8, hat numarası sanılmasın."""
    return _SAID_CLOCK.sub(" ", question).strip() if asked_start(question, now) else question


_PARTS = {"sabah": 7, "ogle": 12, "oglen": 12, "aksam": 18, "gece": 22}
_STARTING_CLOCK = re.compile(
    r"\b(?:(?P<part>sabah|oglen|ogle|ogleden sonra|aksam|gece) )?(?:saat )?"
    r"(?P<hour>[01]?\d|2[0-3])(?: (?P<minute>[0-5]\d))?(?P<half> bucuk\w*)?"
    r" ?(?P<end>de|da|te|ta|den|dan|ten|tan)?\b"
)


def asked_start(question: str, now: datetime) -> datetime | None:
    """Sorulan başlangıç anı: "yarın sabah 8'de", "saat 18:30'da", "cuma akşam".

    "Yarın" gibi yalnız gün söylendiyse None döner; hangi saat olduğu sorulmalıdır.
    """
    text = normalize(question)
    today = now.date()
    day = asked_day(question, today, about_route=False)
    hour, minute, part = None, 0, None
    for found in _STARTING_CLOCK.finditer(text):
        # "72 konaktan" ya da "20 dakika" saat değildir: saat olduğunu belli eden bir söz gerekir.
        said = found.group()
        exact = _CLOCK.search(question) and found["minute"]
        if exact or found["part"] or "saat" in said or (day and found["end"]):
            if re.match(r" ?(dk|dakika|dakka|saat)", text[found.end() :]):
                continue
            hour, minute = int(found["hour"]), int(found["minute"] or (30 if found["half"] else 0))
            part = found["part"]
            break
    if hour is None:
        part = _named_part(text)
        if part is None:
            return None
        hour = _PARTS[part]
        if day in (None, today) and hour <= now.hour < hour + 4:
            return now  # akşam 19:00'da "akşam ne var"
    if part in ("aksam", "ogleden sonra") and hour < 12:
        hour += 12
    if part == "gece" and hour < 6:
        day = (day or today) + timedelta(days=1)
    start = datetime.combine(day or today, now.time().replace(hour=hour, minute=minute, second=0,
                             microsecond=0), now.tzinfo)
    if start < now and day is None:
        # "saat 5'te" öğleden sonra sorulduysa 17:00'dir; o da geçtiyse ertesi gün.
        later = start + timedelta(hours=12)
        same_day = part is None and hour < 12 and later >= now
        start = later if same_day else start + timedelta(days=1)
    return start


def _named_part(text: str) -> str | None:
    return next((p for p in _PARTS if re.search(rf"\b{p}(a|e|leyin|i|yi)?\b", text)), None)


def asks_other_time(question: str, today: date) -> bool:
    """Şu andan başlamayan bir zaman mı soruluyor: "yarın", "cuma günü", "saat 18:30'da"?"""
    day = asked_day(question, today, about_route=False)
    return (
        (day is not None and day != today)
        or _named_part(normalize(question)) is not None
        or _CLOCK.search(question) is not None
        or _CLOCK_WORDS.search(normalize(question)) is not None
    )


def day_name(day: date, today: date) -> str:
    near = {0: "bugün", 1: "yarın"}.get((day - today).days)
    return near or f"{day.day} {MONTHS[day.month - 1].title()} {WEEKDAYS[day.weekday()]} günü"


def _to_number(text: str) -> int:
    if text.isdigit():
        return int(text)
    return sum(_TENS.get(word) or _UNITS[word] for word in text.split())


def _next_weekday(today: date, weekday: int) -> date:
    return today + timedelta(days=(weekday - today.weekday()) % 7)


def _next_date(today: date, day: int, month: int) -> date | None:
    for year in (today.year, today.year + 1):
        try:
            found = date(year, month, day)
        except ValueError:
            continue
        if found >= today:
            return found
    return None
