"""Günlük konuşma dili: hitap ve işaret sözleri, eksik bilgi ve cevaplanamayan konular."""

import re
from typing import Literal

from ..text import normalize

OUT_OF_SCOPE = (
    "Bu soruya elimdeki tarife verisiyle cevap veremiyorum. İzmir'deki otobüs, metro ve "
    "tramvayın tarifeli seferleri hakkında şunları sorabilirsiniz: bir duraktan yaklaşan "
    "seferler, duraktan geçen hatlar, bir hattın güzergâhı, ilk ve son seferi, bir yerden "
    "başka bir yere nasıl gidileceği."
)
LIVE = (
    "Araçların anlık konumunu ve gecikmelerini bilmiyorum, elimde yalnızca tarife var. "
    "Durağın adını yazarsanız tarifeye göre sıradaki seferleri söyleyebilirim."
)
TRAVEL_TIME = (
    "Yolculuk süresini söyleyebilmem için nereden bineceğinizi ve nerede ineceğinizi "
    "yazar mısınız? Örneğin: “Üçyol'dan Bornova'ya kaç dakika sürer?”"
)
NEAREST = (
    "Konumunuzu bilmediğim için en yakın durağı bulamıyorum. Durağın adını yazarsanız "
    "oradan geçen hatları söyleyebilirim."
)
OTHER_TIME = (
    "Hangi saatteki seferlere bakayım? Durağı, günü ve saati birlikte yazar mısınız? "
    "Örneğin: “Yarın 08:00'de Konak İskele durağından ne kalkıyor?”"
)
GREETING = (
    "Merhaba! İzmir'deki otobüs, metro ve tramvay tarifesine bakabilirim. Örneğin "
    "“Balçova'dan Konak'a nasıl giderim?” ya da “Metro kaçta kapanıyor?” diye sorabilirsiniz."
)
THANKS = "Rica ederim. Başka bir durak ya da hat sorabilirsiniz."
REFUSALS = (OUT_OF_SCOPE, LIVE, TRAVEL_TIME, NEAREST, OTHER_TIME, GREETING, THANKS)

_GREETING = re.compile(
    r"(merhaba\w*|selam\w*|slm|mrb|gunaydin|iyi (gunler|aksamlar)|hey|alo)"
    r"( (merhaba\w*|selam\w*|naber|nasilsin\w*))?"
)
_THANKS = re.compile(
    r"(cok )?(tesekkur\w*|sag ?ol\w*|eyvallah|tamam|tamamdir|super|harika)( \w+)?"
)


def small_talk(question: str) -> str | None:
    text = normalize(question)
    if _GREETING.fullmatch(text):
        return GREETING
    return THANKS if _THANKS.fullmatch(text) else None

_VEHICLE = re.compile(
    r"\b(otobus|otobs|araba|arac|metro|tramvay|hat|durak|durag|sefer|bin)|\b\d+\b"
)
_TRAVEL_TIME = re.compile(
    r"\bkac (dakika|dakka|dk|saat)\w* (ulas|vari|gidi|gider|sur(er|uyor|ede))"
    r"|\bvar(maya|mak|mamiz|mama)\b.*\bkac (dakika|dakka|dk|saat)"
    r"|\bne kadar (surer|surede|suruyor|zaman alir)\b|\byolculuk suresi"
)
_NEAREST = re.compile(r"\b(en|daha) yakin\b(?! (saat|sefer|zaman|vakit))")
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
    if _NEAREST.search(text) and _VEHICLE.search(text):
        return NEAREST
    return None


def asks_travel_time(question: str) -> bool:
    return _TRAVEL_TIME.search(normalize(question)) is not None


def asks_if_runs(question: str) -> bool:
    """"Bu saatte M1 çalışıyor mu": cevabı hattın ilk ve son seferidir."""
    return re.search(r"\b(calis|isl)\w* m[iu]\b", normalize(question)) is not None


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


WHY_REFUSED = (
    "Önceki sorunuza karşılık gelen bir bilgi tarife verisinde olmayabilir ya da soruyu "
    "anlayamamış olabilirim. Durak ya da hat adını yazarak sorarsanız yeniden bakarım. "
    "Örneğin: “Konak İskele durağından hangi hatlar geçiyor?”"
)

WHY_COUNTED = (
    "Bu sayıyı yayımlanan tarife verisindeki kayıtları sayarak buldum. Aynı adlı karşılıklı "
    "duraklar tek durak, bir hattın iki yönü tek hat sayılır; bu yüzden başka kaynaklardaki "
    "sayılardan farklı olabilir."
)

_COUNTED_THING = r"((?P<kind>otobus|metro|tramvay) ?)?\b(?P<what>durak|durag|istasyon|hat)"
_COUNTS = [
    re.compile(pattern)
    for pattern in (
        rf"(?P<place>.*?) ?\b(kac|ne kadar) (tane |adet )?{_COUNTED_THING}\w*"
        r"( var\w*| bulun\w*| mevcut)?( acaba)?",
        rf"(?P<place>.*?) ?\b{_COUNTED_THING}\w* sayisi\w*( ne\w*| kac\w*)?",
        r"(?P<place>)(kac|ne kadar) (tane |adet )?(?P<kind>otobus|metro|tramvay)(?P<what>) var",
    )
]


def asked_count(question: str) -> tuple[str, str, str | None] | None:
    """"Buca'da kaç durak var" -> ("buca da", "durak", None): yer, sayılan şey, araç türü."""
    everywhere = r"\b(izmir(de| de)?|toplam\w*|sehirde|veride|sistemde) ?"
    text = re.sub(everywhere, "", normalize(question))
    words = text.split()
    while words and words[0] in _FILLERS and not re.match(r"durak|hat|otobus|ne$", words[0]):
        words.pop(0)
    text = " ".join(words)
    found = next((m for pattern in _COUNTS if (m := pattern.fullmatch(text))), None)
    if not found:
        return None
    what = {"hat": "hat", "": "arac"}.get(found["what"], "durak")
    return found["place"], what, found["kind"]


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
        and re.search(
            r"\bkac|\bne(ler)?\b|\bhangi|\bnasil|(otobus|araba|arac|metro|tramvay|sefer)\w* var|"
            + _TRIP_VERB.pattern, text
        ) is not None
        and _OTHER_TOPIC.search(text) is None
        and refusal(question) != LIVE
    )


def asks_passing_routes(question: str) -> bool:
    text = normalize(question)
    return re.search(r"\b(hat|hatlar\w*|otobus\w*)\b", text) is not None and (
        re.search(r"\bgec(er|en|iyor|mekte)|\bhatlari\b", text) is not None
    )


def asks_which_routes(question: str) -> bool:
    """Gidilecek yer aranmıyor, yalnızca hatlar soruluyor: "hangi hat var", "hatları neler"."""
    text = normalize(question)
    return re.search(r"\b(hat|otobus|numara)", text) is not None and not re.search(
        r"\b(gid|git|ulas|gotur|birak)", text
    )


_KIND_QUESTION = re.compile(
    r"(peki|hic|burada|buradan|orada|oradan|izmirde|izmir de|ya|da|veya|ve|baska"
    r"|(metro|tramvay|otobus)(su|u)?|yok ?mu|var ?mi|gec(er|iyor|mez|miyor) ?m[iu]| )+"
)


def asked_kinds(question: str) -> list[str]:
    """"metro ya da otobüs yok mu" -> [metro, otobus]; mesajda başka bir söz varsa boş."""
    text = normalize(question)
    if not _KIND_QUESTION.fullmatch(text) or not re.search(r" ?m[iu]$", text):
        return []
    return [kind for kind in ("metro", "tramvay", "otobus") if kind in text]


def asked_kind(question: str) -> str | None:
    """Hat numarası yerine söylenen tür: "metro kaçta kapanıyor"."""
    found = re.search(r"\b(metro|tramvay)(?!\w* (durag|durak|istasyon))", normalize(question))
    return found and found[1]


def asks_if_passes(question: str) -> bool:
    """"alsancakta duruyor mu", "Şirinyer'e uğrar mı"; araç adı geçmiyorsa."""
    text = normalize(question)
    return re.search(r"\b(dur|gec|ugr)\w* m[iu]\b", text) is not None and not re.search(
        r"\b(otobus|metro|tramvay|hat|arac|araba)", text
    )


def is_vehicle_word(name: str) -> bool:
    """ "Metro" adında bir durak da var ama "metro kaçta açılıyor" aracı sorar."""
    return normalize(name) in ("metro", "tramvay")


def asks_first_or_last(question: str) -> bool:
    pattern = r"\b(ilk|son|en (erken|gec)|(basl|bit|acil|kapan)\w*)\b"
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
