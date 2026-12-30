"""GTFS servis günü ile gerçek saat arasındaki dönüşümler.

GTFS'te bir seferin saati, ait olduğu servis gününün başından itibaren sayılır ve
24:00'ü aşabilir: çarşamba servisindeki 25:10, perşembe sabahı 01:10'dur. Bu yüzden
gece 00:55'te sorulan soruda bugünün ve dünün servisleri birlikte aranır.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ISTANBUL = ZoneInfo("Europe/Istanbul")


@dataclass(frozen=True)
class ServiceWindow:
    """Aranan zaman aralığının bir servis gününe göre saniye karşılığı."""

    day: date
    from_secs: int
    to_secs: int


def day_start(day: date) -> datetime:
    """GTFS tanımı: servis günü, öğlen 12:00'den 12 saat öncesinde başlar."""
    noon = datetime.combine(day, time(12), ISTANBUL)
    return (noon.astimezone(UTC) - timedelta(hours=12)).astimezone(ISTANBUL)


def to_datetime(day: date, secs: int) -> datetime:
    return (day_start(day).astimezone(UTC) + timedelta(seconds=secs)).astimezone(ISTANBUL)


def wait_minutes(now: datetime, departs_at: datetime) -> int:
    """Ekrandaki saatlerin farkı: 13:32:50'de bakan kişi için 13:34:10, "2 dakika sonra"dır."""
    return int(departs_at.timestamp() // 60 - now.timestamp() // 60)


def service_windows(now: datetime, minutes: int) -> list[ServiceWindow]:
    """[now, now + minutes] aralığına denk gelebilecek servis günleri: dün, bugün, yarın."""
    today = now.astimezone(ISTANBUL).date()
    windows = []
    for offset in (-1, 0, 1):
        day = today + timedelta(days=offset)
        from_secs = int((now - day_start(day)).total_seconds())
        to_secs = from_secs + minutes * 60
        if to_secs >= 0:  # yarın yalnızca aralık gece yarısını geçiyorsa anlamlıdır
            windows.append(ServiceWindow(day, from_secs, to_secs))
    return windows
