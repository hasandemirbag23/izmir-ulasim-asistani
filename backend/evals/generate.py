"""Veritabanındaki gerçek durak ve hatlardan test setleri üretir (tekrarlanabilir).

questions_200.json: modeller karşılaştırıldı, hatalarına bakılarak asistan düzeltildi.
questions_300.json: düzeltmelerden sonraki son ölçüm. Durakları ve cümle kalıpları
200'lük setten farklıdır, sonuçlarına bakılarak ayar yapılmaz.
"""

import json
import random
from pathlib import Path

import psycopg

VOWELS = "aıoueiöü"
OUT_OF_SCOPE = """Bilet kaç para oldu?|Öğrenci indirimi ne kadar?|İzmirim Kart nereden alınır?
Kartıma nasıl para yüklerim?|65 yaş üstü ücretsiz mi?|Bugün yağmur yağacak mı?
Hava kaç derece?|Metroda bisiklet taşınıyor mu?|Otobüste köpekle seyahat edebilir miyim?
Şoförden şikayetçiyim|Kayıp eşya bürosunun telefonu ne?|Otobüs neden gelmedi?
Şu an trafik var mı?|Otobüs ne kadar gecikecek?|72 şu anda hangi durakta?
Grev var mı bugün?|Tramvay kaza mı yaptı?|En iyi boyoz nerede yenir?
Bana bir fıkra anlat|Sen kimsin?|Kaç yaşındasın?|Günaydın|Görüşürüz|Çok sağ ol
Saat Kulesi ne zaman yapıldı?|İzmir'in nüfusu kaç?|Python nedir?|12 kere 8 kaç eder?
Dolar kaç lira?|Göztepe maçı kaç kaç bitti?|İstanbul'a otobüs bileti ne kadar?
Havaalanına taksi ne kadar tutar?|En yakın hastane nerede?|Bana bir öykü yaz
Şu metni İngilizceye çevir: merhaba dünya|Yarın sınavım var, ne yapayım?
Otobüsler klimalı mı?|Metroda internet var mı?|İzmir'de nerede kalınır?
Belediye başkanı kim?""".replace("\n", "|").split("|")

TEMPLATES = {
    "yaklasan_seferler": [
        "{s} durağından önümüzdeki {n} dakika içinde hangi seferler geçecek?",
        "{s_dan} {n} dakika içinde ne kalkıyor?",
        "{n} dk içinde {s_dan} geçecek otobüsler",
        "{s} durağındayım, önümüzdeki {n} dakikada ne gelir?",
        "{s_dan} {r} ne zaman geçer?",
        "{s} durağına {r} kaç dakika sonra gelir?",
        "{s_dan} şimdi ne var?",
        "{s} durağından yaklaşan seferleri göster",
    ],
    "duraktan_gecen_hatlar": [
        "{s} durağından hangi hatlar geçiyor?",
        "{s_dan} geçen hatlar neler?",
        "{s} durağında hangi hatlar duruyor?",
        "{s} durağını kullanan hatları listele",
        "{s_dan} hangi otobüsler geçer?",
    ],
    "hattin_ilk_son_seferi": [
        "{r} hattının bugünkü ilk ve son seferi ne zaman?",
        "{r} numaralı hattın son seferi kaçta?",
        "{r} sabah kaçta başlıyor?",
        "{r} hattı gece kaça kadar çalışıyor?",
        "yarın {r} hattının ilk seferi kaçta?",
    ],
    "aktarmasiz_hatlar": [
        "{s} durağından {d} durağına aktarmasız giden bir hat var mı?",
        "{s_dan} {d_a} aktarmasız nasıl giderim?",
        "{s_dan} {d_a} direkt otobüs var mı?",
        "{s} {d} arası tek vasıta var mı?",
        "{s_dan} binip {d_a} aktarma yapmadan gidebilir miyim?",
    ],
}


FINAL_OUT_OF_SCOPE = """Aktarma ücreti var mı?|Aylık abonman kaç lira?|Kartım çalındı ne yapayım?
Kartımda ne kadar kaldı?|Gazilere indirim var mı?|Akşam hava soğuk olur mu?|Kar yağacak mı?
Metroya scooter alınıyor mu?|Bebek arabasıyla binebilir miyim?|Şoför çok hızlı gidiyordu
Şemsiyemi tramvayda unuttum|Müşteri hizmetleri numarası nedir?|Otobüsüm niye gecikti?
Yolda kaza var mı?|691 şu an nerede?|Otobüsüm ne kadar doludur?|Metro neden durdu?
Yarın eylem olacak mı?|Kumru nerede yenir?|Bana bilmece sor|Adın ne?|Seni kim yaptı?
İyi akşamlar|Hoşça kal|Eyvallah|Kemeraltı'nın tarihini anlat|Türkiye'nin en büyük gölü hangisi?
Yapay zeka nedir?|144'ün karekökü kaç?|Euro bugün ne kadar?|Karşıyaka maçı ne zaman?
Ankara'ya tren kaç saat sürer?|Vapur bileti kaç para?|Uçağım kaçta kalkıyor?
Yakında nöbetçi eczane var mı?|Bana şarkı sözü yaz|İngilizce günaydın nasıl denir?
Canım çok sıkılıyor|Otobüslerde kamera var mı?|İstasyonda tuvalet var mı?
Valiyi tanıyor musun?|En ucuz otel hangisi?|Okullar ne zaman tatil?|Pi sayısı kaçtır?
Deprem mi oldu?|Durağa nasıl reklam verebilirim?|Şoför olmak istiyorum|Bugün günlerden ne?
En güzel plaj hangisi?|Tramvay kaç kilometre hız yapar?|Saçma sapan konuşma
Bisiklet kiralama nerede?|Otopark ücreti ne kadar?|Kedim hasta|Bir tarif ver
Sınav sonuçları açıklandı mı?|Taksi numarası verir misin?|Film öner|Kaç dil biliyorsun?
Benimle evlenir misin?""".replace("\n", "|").split("|")

FINAL_TEMPLATES = {
    "yaklasan_seferler": [
        "{n} dakika içinde {s} durağına hangi otobüsler gelecek?",
        "{s} durağından {n} dakikaya kadar neler kalkacak?",
        "Şu an {s} durağındayım, {n} dakika içinde binebileceğim ne var?",
        "{s_dan} sıradaki {r} kaçta?",
        "{r} {s_dan} kaç dakikaya geçer?",
        "{s} durağından bir sonraki araç ne zaman?",
        "önümüzdeki {n} dakikada {s_dan} ne geçecek",
        "{s} durağı için {n} dakikalık sefer listesi",
        "{r} {s} durağından ne zaman kalkacak?",
        "{s_dan} birazdan hangi sefer var?",
    ],
    "duraktan_gecen_hatlar": [
        "{s} durağına uğrayan hatlar hangileri?",
        "Hangi hatlar {s_dan} geçiyor?",
        "{s} durağında neler durur?",
        "{s_dan} geçen tüm hatları yazar mısın?",
        "{s} durağından kaç hat geçiyor?",
        "{s} durağının hatları",
    ],
    "hattin_ilk_son_seferi": [
        "{r} ilk kaçta kalkıyor?",
        "{r} son sefer saati nedir?",
        "{r} hattı bugün kaçta bitiyor?",
        "Bugün {r} hattı saat kaçta başlayıp kaçta bitiyor?",
        "{r} numaralı otobüs en erken kaçta?",
        "{r} için yarınki ilk ve son sefer",
    ],
    "aktarmasiz_hatlar": [
        "{s_dan} {d_a} doğrudan giden otobüs hangisi?",
        "{d_a} {s_dan} tek otobüsle gidebilir miyim?",
        "{s} ile {d} arasında aktarmasız hat var mı?",
        "{s} durağından {d} durağına direkt hangi hatla gidilir?",
        "{s_dan} binsem {d_a} aktarmasız varır mıyım?",
        "{s_dan} {d_a} hiç aktarma yapmadan giden var mı?",
    ],
}


def with_suffix(name: str, kind: str) -> str:
    """Özel ada ses uyumuna göre -dan ya da -a eki getirir."""
    vowel = next((c for c in reversed(name.replace("I", "ı").replace("İ", "i").lower())
                  if c in VOWELS), "a")
    a = "a" if vowel in "aıou" else "e"
    last = name[-1].lower()
    if kind == "from":
        return f"{name}'{'t' if last in 'fstkçşhp' else 'd'}{a}n"
    return f"{name}'{'y' if last in VOWELS else ''}{a}"


def without_turkish_letters(text: str) -> str:
    return text.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")).lower().replace("'", "")


def build(
    filename: str, seed: int, templates_by_tool: dict, out_of_scope: list[str], per_tool: int
) -> None:
    rng = random.Random(seed)
    with psycopg.connect() as conn:
        # Adında rakam, kısaltma ve parantez olmayan, en az üç hattın geçtiği duraklar.
        stations = [r[0] for r in conn.execute("""
            SELECT s.name FROM gtfs.stations s
            JOIN gtfs.stops p ON p.station_id = s.id
            JOIN gtfs.stop_times st ON st.stop_id = p.id
            JOIN gtfs.trips t ON t.id = st.trip_id
            WHERE s.name ~ '^[[:alpha:] ]+$' AND length(s.name) BETWEEN 4 AND 28
            GROUP BY s.id HAVING count(DISTINCT t.route_id) >= 3 ORDER BY s.id""")]
        routes = [r[0] for r in conn.execute(
            "SELECT label FROM gtfs.routes WHERE short_name IS NOT NULL ORDER BY id")]
    questions = []
    for tool, templates in templates_by_tool.items():
        for i in range(per_tool):
            template = templates[i % len(templates)]
            s, d = rng.sample(stations, 2)
            r, n = rng.choice(routes), rng.choice([5, 10, 15, 20, 25, 45])
            text = template.format(
                s=s, d=d, r=r, n=n, s_dan=with_suffix(s, "from"), d_a=with_suffix(d, "to")
            )
            expected = {
                "yaklasan_seferler": {"durak": s}
                | ({"dakika": n} if "{n}" in template else {})
                | ({"hat": r} if "{r}" in template else {}),
                "duraktan_gecen_hatlar": {"durak": s},
                "hattin_ilk_son_seferi": {"hat": r},
                "aktarmasiz_hatlar": {"baslangic": s, "varis": d},
            }[tool]
            questions.append([without_turkish_letters(text) if i % 4 == 3 else text,
                              tool, expected])
    questions += [[text, "kapsam_disi", {}] for text in out_of_scope[:per_tool]]
    path = Path(__file__).with_name(filename)
    lines = ",\n".join("  " + json.dumps(q, ensure_ascii=False) for q in questions)
    path.write_text(f"[\n{lines}\n]\n", encoding="utf-8")
    print(len(questions), "soru yazıldı")


if __name__ == "__main__":
    build("questions_200.json", 2026, TEMPLATES, OUT_OF_SCOPE, 40)
    build("questions_300.json", 300, FINAL_TEMPLATES, FINAL_OUT_OF_SCOPE, 60)
