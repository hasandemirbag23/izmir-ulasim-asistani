"""Günlük konuşma dili: hitap ve işaret sözleri, eksik bilgi ve cevaplanamayan konular."""

import re
from typing import Literal

from ..text import normalize

OUT_OF_SCOPE = (
    "Bu bilgi elimdeki veride yok. Yalnızca İzmir'deki otobüs, metro ve tramvayın tarifeli "
    "seferleri hakkında bilgi verebilirim: bir duraktan yaklaşan seferler, duraktan geçen "
    "hatlar, bir hattın güzergâhı, ilk ve son seferi, iki durak arasında aktarmasız hatlar."
)
LIVE = (
    "Araçların anlık konumunu ve gecikmelerini bilmiyorum, elimde yalnızca tarife var. "
    "Durağın adını yazarsanız tarifeye göre sıradaki seferleri söyleyebilirim."
)
TRAVEL_TIME = (
    "Yolculuğun ne kadar süreceğini hesaplayamıyorum. İki durağın adını yazarsanız "
    "aradaki aktarmasız hatları ve kaç durak sürdüğünü söyleyebilirim."
)
NEAREST = (
    "Konumunuzu bilmediğim için en yakın durağı bulamıyorum. Durağın adını yazarsanız "
    "oradan geçen hatları söyleyebilirim."
)
OTHER_TIME = (
    "Bir duraktan yalnızca şu andan sonraki seferleri listeleyebiliyorum, başka bir gün ya da "
    "belirli bir saat için arama yapamıyorum. Süre vererek sorabilirsiniz: “3 saat içinde” gibi. "
    "Bir hattın başka bir gündeki ilk ve son seferini de söyleyebilirim."
)
REFUSALS = (OUT_OF_SCOPE, LIVE, TRAVEL_TIME, NEAREST, OTHER_TIME)

_VEHICLE = re.compile(
    r"\b(otobus|otobs|araba|arac|metro|tramvay|hat|durak|durag|sefer|bin)|\b\d+\b"
)
_TRAVEL_TIME = re.compile(
    r"\bkac (dakika|dakka|dk|saat)\w* (ulas|vari|gidi|gider|surer|surede)"
    r"|\bvar(maya|mak|mamiz|mama)\b.*\bkac (dakika|dakka|dk|saat)|\bne kadar sur(er|ede)\b"
)
_NEAREST = re.compile(r"\b(en|daha) yakin\b")
_LIVE = re.compile(
    r"\b(nerede|nerde|hangi durakta\w*|gecik\w*|gec (mi|kal\w*)|gec(ti|mis) ?mi|gelmis ?mi"
    r"|gelmedi|yaklasti)\b"
)

_UNNAMED_VEHICLE = re.compile(
    r"\b(bu|su|o|bizim|bir|bi|son|ilk|sonraki) (otobus|araba|arac|hat|durag|taraf)\w*"
)
_TRIP_VERB = re.compile(
    r"\b(git|gid|ugra|gec|gel|don|kalk|calis|kacta|guzergah|durak"
    r"|bin(e|i|m)|bekle|gotur|birak|dur(uyor|ur))"
)
_OTHER_TOPIC = re.compile(
    r"\b(ucret|para|lira|kart|bilet|nakit|sikayet|unut|kayb|kayip|niye|neden)"
)

# Durak ya da hat adı olamayacak sözler. Ad yalnızca bunlardan oluşuyorsa kullanıcı
# ad söylememiş demektir.
_FILLERS = frozenset(
    """abi abla aga agam arkadas baba bacim bro dayi gardas haci hacim hocam kanka kanki kardes
    kardesim usta ustam ya hele hey selam merhaba peki
    bu su o bi bir ben biz bizim benim sen siz simdi suan an anda anki
    bura buradan burdan burada burda buraya burasi sura suradan surdan surada surda suraya
    ora oradan ordan orada orda oraya taraf taraftan
    otobus otobusu otobusun otobusler araba arabaya arac hat hatti durak duragi yolcu vasita tek
    ne nereye nereden nerden hangi""".split()
)


def without_fillers(name: str) -> str:
    """Baştaki hitap ve işaret sözleri atılmış ad; geriye bir şey kalmıyorsa boş metin."""
    words = name.split()
    while words and normalize(words[0]) in _FILLERS | {""}:
        words.pop(0)
    return " ".join(words)


def only_fillers(name: str) -> bool:
    return all(word in _FILLERS for word in normalize(name).split())


def unanswerable(question: str) -> str | None:
    """Modelin başka bir soruya çevirebildiği, veriyle cevaplanamayan konular."""
    text = normalize(question)
    if _TRAVEL_TIME.search(text):
        return TRAVEL_TIME
    if _NEAREST.search(text) and _VEHICLE.search(text):
        return NEAREST
    return None


def refusal(question: str) -> str:
    text = normalize(question)
    return LIVE if _LIVE.search(text) and _VEHICLE.search(text) else OUT_OF_SCOPE


def lacks_only_a_name(question: str) -> bool:
    """Model kapsam dışı dedi ama soru, adı söylenmemiş bir araç ya da durak hakkında mı?

    "Şu araba garaja gider mi?" cevaplanabilir bir sorudur, yalnızca hat ve durak eksiktir.
    """
    text = normalize(question)
    return (
        _UNNAMED_VEHICLE.search(text) is not None
        and _TRIP_VERB.search(text) is not None
        and _OTHER_TOPIC.search(text) is None
        and refusal(question) == OUT_OF_SCOPE
    )


_OBJECTION = re.compile(
    r"(nasil|niye|neden|nicin) (yok|olmaz)|(emin|ciddi) mi(sin|siniz)|olamaz|olmaz oyle"
    r"|(bu )?(yanlis|dogru degil|sacma)|(hayir )?var ama|(gercekten|cidden)( mi)?( yok( mu)?)?"
    r"|yok mu( gercekten)?|(niye|neden)"
)


def is_objection(question: str) -> bool:
    """Mesajın tamamı önceki cevaba bir itiraz mı: "nasıl yok", "emin misin"?"""
    text = without_fillers(normalize(question))
    return _OBJECTION.fullmatch(text) is not None


def may_ask_journey(question: str) -> bool:
    return _OTHER_TOPIC.search(normalize(question)) is None and refusal(question) != LIVE


def is_about_trips(question: str) -> bool:
    text = normalize(question)
    return (
        re.search(rf"{_VEHICLE.pattern}|{_TRIP_VERB.pattern}|\bkac (dakika|dakka|dk)", text)
        is not None
        and re.search(r"\bkac|\bne |\bhangi|\bnasil|" + _TRIP_VERB.pattern, text) is not None
        and _OTHER_TOPIC.search(text) is None
        and refusal(question) != LIVE
    )


def asks_passing_routes(question: str) -> bool:
    text = normalize(question)
    return re.search(r"\b(hat|hatlar\w*|otobus\w*)\b", text) is not None and (
        re.search(r"\bgec(er|en|iyor|mekte)|\bhatlari\b", text) is not None
    )


def asks_first_or_last(question: str) -> bool:
    pattern = r"\b(ilk|son|en (erken|gec)|basl\w*|bit(er|iyor))\b"
    return re.search(pattern, normalize(question)) is not None


def intended_tool(
    question: str,
) -> Literal["aktarmasiz_hatlar", "hattin_ilk_son_seferi", "yaklasan_seferler"]:
    """Durağı ya da hattı eksik bir soruda neyin istendiği; buna göre eksik olan sorulur."""
    text = normalize(question)
    if re.search(r"\b(ilk|son) (otobus|araba|arac|sefer|metro|tramvay)", text):
        return "hattin_ilk_son_seferi"
    if re.search(r"\b(gid|git|ulas|gotur|birak|bin(e|i|m)|ugra)", text):
        return "aktarmasiz_hatlar"
    return "yaklasan_seferler"
