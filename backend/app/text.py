"""Türkçe metin karşılaştırma yardımcıları."""

import re
import unicodedata
from difflib import get_close_matches

_TURKISH = str.maketrans({"İ": "i", "I": "i", "ı": "i"})

# Ad sonuna gelebilen ekler, uzundan kısaya. Yalnızca eksiz hali veritabanında
# gerçekten varsa kullanılır; tek başına bir adı değiştirmez.
_SUFFIXES = (
    "sindan", "sinden", "ndan", "nden", "daki", "deki", "nin", "nun", "dan", "den", "tan", "ten",
    "sina", "sine", "in", "un", "na", "ne", "ya", "ye", "da", "de", "ta", "te", "a", "e",
)


def normalize(value: str) -> str:
    """Veritabanındaki normalize_tr() ile aynı sonucu verir."""
    decomposed = unicodedata.normalize("NFKD", value.translate(_TURKISH).lower())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", plain).strip()


def one_letter_off(a: str, b: str) -> bool:
    """Bir harf eksik, fazla, farklı ya da yan yana iki harf yer değiştirmiş mi?"""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    rest_a, rest_b = a[start:], b[start:]
    if len(a) != len(b):
        return rest_a[1:] == rest_b or rest_a == rest_b[1:]
    return rest_a[1:] == rest_b[1:] or (rest_a[:2] == rest_b[:2][::-1] and rest_a[2:] == rest_b[2:])


_SUFFIXED = re.compile(r"([^\W\d_]+)(['’])(n?[dt][ae]n?|[yn]?[ae])\b")


def fix_suffixes(text: str) -> str:
    """Kesme işaretinden sonraki eki ada uydurur: "Bornova'a" -> "Bornova'ya"."""

    def fixed(match: re.Match[str]) -> str:
        word, mark, suffix = match.groups()
        vowels = re.findall(r"[aıoueiöü]", word.replace("I", "ı").replace("İ", "i").lower())
        # "AVM" okunuşuna, "Kemal" gibi alıntı sözcükler söylenişine göre ek alır.
        if not vowels or word.isupper() or word.endswith("al"):
            return match.group()
        vowel = "a" if vowels[-1] in "aıou" else "e"
        ends_with_vowel = word[-1].lower() in "aıoueiöü"
        if len(suffix) >= 2 and suffix[0] in "dt" or suffix[:2] in ("nd", "nt"):
            hard = word[-1] in "fstkçşhp"
            buffer = "n" if suffix[0] == "n" and ends_with_vowel else ""
            tail = "n" if suffix.endswith("n") else ""
            return f"{word}{mark}{buffer}{'t' if hard else 'd'}{vowel}{tail}"
        buffer = ("n" if suffix[0] == "n" else "y") if ends_with_vowel else ""
        return f"{word}{mark}{buffer}{vowel}"

    return _SUFFIXED.sub(fixed, text)


def name_variants(name: str, ignored_words: re.Pattern[str]) -> list[str]:
    """Aranacak biçimler: yazıldığı gibi, "durağı/hattı" sözcüğü atılmış, son eki atılmış."""
    text = normalize(name)
    bare = " ".join(ignored_words.sub(" ", text).split()) or text
    stripped = [bare[: -len(s)].strip() for s in _SUFFIXES if bare.endswith(s)]
    # Yumuşayan k: "Konağa" -> "konag" -> "konak"
    stripped += [s[:-1] + "k" for s in stripped if s.endswith("g")]
    return list(dict.fromkeys([text, bare, *(s for s in stripped if len(s) >= 3)]))


def ground_name(name: str, text: str) -> str | None:
    """Modelin verdiği adı sorudaki sözcüklere dayandırır, dayanmıyorsa None döner.

    Modelin bir harfini bozduğu sözcük ("Cevidet") sorudaki haliyle ("cevdet") düzeltilir;
    soruda hiç geçmeyen bir ad uydurulmuş sayılır.
    """
    words = normalize(text).split()
    grounded = []
    for part in normalize(name).split():
        if part.isdigit():
            if not any(re.fullmatch(rf"{part}(y?[ae]|[dt][ae]n?|[iu]|[iu]n)?", w) for w in words):
                return None
        elif not any(word.startswith(part[: max(3, len(part) - 2)]) for word in words):
            close = get_close_matches(part, words, n=1, cutoff=0.8)
            if not close:
                return None
            part = close[0]
        grounded.append(part)
    if not grounded:
        return None
    return name if grounded == normalize(name).split() else " ".join(grounded)


def is_reversed(origin: str, destination: str, question: str) -> bool:
    """Model yönü ters mi anladı? "Sevgi'ye Cami'den" sorusunda biniş, -den eki alandır."""
    text = normalize(question)

    def said_with(name: str, suffix: str) -> bool:
        return re.search(rf"\b{re.escape(normalize(name))} ?{suffix}\b", text) is not None

    from_suffix = "(n?[dt][ae]n)"
    ends_with_from = re.search(r"[dt][ae]n$", normalize(destination)) is not None
    return said_with(origin, "([yn]?[ae])") and (
        said_with(destination, from_suffix) or ends_with_from
    )


def has_dative(name: str, question: str) -> bool:
    """Ad soruda yönelme ekiyle mi geçiyor: "hastaneye", "otogar'a"?"""
    pattern = rf"\b{re.escape(normalize(name))}(si|i|u)? ?([yn]?[ae])\b"
    return re.search(pattern, normalize(question)) is not None


def is_said_as_destination(name: str, question: str) -> bool:
    """Modelin verdiği ad gidilecek yer mi? Model eki adın üstünde bırakmış olabilir."""
    bare = re.sub(r"([yn]?[ae])$", "", normalize(name))
    return has_dative(name, question) or has_dative(bare, question)
