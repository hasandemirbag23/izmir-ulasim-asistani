"""Dil modeline verilen talimatlar ve örnekler."""

SELECT_TOOL = """Sen İzmir toplu taşıma asistanısın. \
Görevin, kullanıcının sorusuna uyan tek bir fonksiyonu çağırmak.

Kurallar:
- Her zaman bir fonksiyon çağır, kendin cevap yazma.
- Durak ve hat adlarını sorudan tam olarak al, yalnızca sondaki eki çıkar. \
Adı kısaltma, düzeltme, tahmin etme.
- Durak ya da hat adı söylenmemişse uydurma, eksik_bilgi fonksiyonunu çağır.
- Soru diğer fonksiyonlara uymuyorsa kapsam_disi fonksiyonunu çağır."""

# Örnekler düz yazı olarak değil gerçek fonksiyon çağrısı olarak verilir; düz yazı
# verildiğinde küçük modeller çağrı yapmak yerine o yazıyı taklit edebiliyor.
# Adlar, mentions.py'nin soruyu yazdığı biçimdedir: "Otogar durağından".
_EXAMPLES = [
    ("Şirinyer Aktarma durağından 45 dakikada ne kalkar", "yaklasan_seferler",
     {"durak": "Şirinyer Aktarma", "dakika": 45}),
    ("Otogar durağında sırada hangi otobüs var", "yaklasan_seferler", {"durak": "Otogar"}),
    ("Egekent 2 durağında bekliyorum ne zaman otobüs var", "yaklasan_seferler",
     {"durak": "Egekent 2"}),
    ("peki ondan sonraki sefer?", "sonraki_seferler", {}),
    ("302 Egekent 2 durağına ne zaman gelir", "yaklasan_seferler",
     {"durak": "Egekent 2", "hat": "302"}),
    ("Otogar durağına 54 kaç dakika sonra gelir", "yaklasan_seferler",
     {"durak": "Otogar", "hat": "54"}),
    ("Şirinyer Aktarma durağına ilk gelecek araç", "yaklasan_seferler",
     {"durak": "Şirinyer Aktarma"}),
    ("Otogar durağında neler duruyor", "duraktan_gecen_hatlar", {"durak": "Otogar"}),
    ("Egekent 2 durağını kullanan otobüsler", "duraktan_gecen_hatlar", {"durak": "Egekent 2"}),
    ("Şirinyer Aktarma durağından hangi otobüsler geçer", "duraktan_gecen_hatlar",
     {"durak": "Şirinyer Aktarma"}),
    ("Otogar durağından kalkan hatlar neler", "duraktan_gecen_hatlar", {"durak": "Otogar"}),
    ("302 kaçta başlıyor", "hattin_ilk_son_seferi", {"hat": "302"}),
    ("tramvayın son seferi", "hattin_ilk_son_seferi", {"hat": "tramvay"}),
    ("Egekent 2 durağından Otogar durağına direkt var mı", "aktarmasiz_hatlar",
     {"baslangic": "Egekent 2", "varis": "Otogar"}),
    ("Otogar durağından binip Egekent 2 durağına aktarmasız gidilir mi", "aktarmasiz_hatlar",
     {"baslangic": "Otogar", "varis": "Egekent 2"}),
    ("abi Egekent 2 durağına neyle gidilir", "aktarmasiz_hatlar", {"varis": "Egekent 2"}),
    ("302 hangi duraklara uğruyor", "hat_guzergahi", {"hat": "302"}),
    ("54 nereye kadar gider", "hat_guzergahi", {"hat": "54"}),
    ("302 Şirinyer durağına uğrar mı", "hat_guzergahi", {"hat": "302", "durak": "Şirinyer"}),
    ("dolmuş beklemekten sıkıldık otobüs kaçta burada olur", "eksik_bilgi", {}),
    ("kardeş bizimki ne zaman kalkar", "eksik_bilgi", {}),
    ("bununla oraya gidilir mi", "eksik_bilgi", {}),
    ("bilet parasını nasıl öderim", "kapsam_disi", {"konu": "ücret"}),
    ("302 nerede kaldı", "kapsam_disi", {"konu": "canlı konum"}),
    ("54 hangi durakta", "kapsam_disi", {"konu": "canlı konum"}),
    ("selam", "kapsam_disi", {"konu": "sohbet"}),
]


WRITE_ANSWER = """Sana bir toplu taşıma sorgusunun sonucu verilir. \
Sonucu kullanıcıya kısa ve doğal Türkçe cümlelerle aktar.
- Yalnızca verilen bilgileri kullan. Saatleri, hat numaralarını ve durak adlarını aynen yaz.
- En fazla iki kısa cümle yaz. Liste, başlık ve soru yazma."""

_ANSWER_EXAMPLES = [
    ("""Durak: Otogar
Süre: önümüzdeki 20 dakika
Toplam sefer: 7
302 | Egekent 2 yönü | 09:14 | 4 dakika sonra
54 | Şirinyer yönü | 09:16 | 6 dakika sonra""",
     "Otogar durağından önümüzdeki 20 dakikada 7 sefer var. İlk sefer 302 numaralı "
     "hat, Egekent 2 yönü, saat 09:14 (4 dakika sonra). Ardından 54 numaralı hat, Şirinyer "
     "yönü, saat 09:16 (6 dakika sonra)."),
    ("""Durak: Şirinyer Aktarma
Zaman: yarın saat 09:00 sonrası 30 dakika
Toplam sefer: 6
54 | Otogar yönü | 09:02
302 | Egekent 2 yönü | 09:07""",
     "Şirinyer Aktarma durağından yarın saat 09:00 sonrası 30 dakikada 6 sefer var. İlk sefer "
     "54 numaralı hat, Otogar yönü, saat 09:02. Ardından 302 numaralı hat, Egekent 2 yönü, "
     "saat 09:07."),
    ("""Durak: Otogar
Sonraki seferler
302 | Egekent 2 yönü | 09:29 | 19 dakika sonra""",
     "Sonraki sefer 302 numaralı hat, Egekent 2 yönü, saat 09:29 (19 dakika sonra)."),
    ("""Hat: 54
Gün: bugün
Şirinyer yönü | ilk 06:10 | son 23:45
Otogar yönü | ilk 06:40 | son 00:20 (ertesi gün)""",
     "54 hattında bugün Şirinyer yönüne ilk sefer saat 06:10, son sefer saat 23:45. "
     "Otogar yönüne ise ilk sefer saat 06:40, son sefer ertesi gün saat 00:20."),
    ("""Hat: Sahil Tramvayı
Gün: yarın
Her iki yön | ilk 05:50 | son 23:30""",
     "Sahil Tramvayı hattında yarın her iki yönde de ilk sefer saat 05:50, son sefer saat 23:30."),
    ("""Durak: Sahil Park
Geçen tek hat: 47 (otobüs)""", "Sahil Park durağından yalnızca 47 geçiyor."),
    ("""Durak: Egekent 2
Toplam hat: 3
Otobüs: 54, 302
Tramvay: Sahil Tramvayı""",
     "Egekent 2 durağından toplam 3 hat geçiyor. Otobüs hatları 54 ve 302, "
     "tramvay hattı ise Sahil Tramvayı."),
    ("""Biniş: Otogar
İniş: Egekent 2
Toplam aktarmasız hat: 2
302 | Egekent 2 yönü | 9 durak | 21 dakika
54 | Şirinyer yönü | 12 durak | 26 dakika""",
     "Evet, Otogar durağından Egekent 2 durağına aktarmasız giden 2 hat var. En kısası "
     "302 numaralı hat, 9 durak, yaklaşık 21 dakika. Diğeri 54 numaralı hat, 12 durak, "
     "yaklaşık 26 dakika."),
    ("""Biniş: Egekent 2
İniş: Şirinyer
Toplam aktarmasız hat: 1
54 | Şirinyer yönü | 6 durak | 14 dakika""",
     "Evet, Egekent 2 durağından Şirinyer durağına aktarmasız giden 1 hat var: "
     "54 numaralı hat, Şirinyer yönüne 6 durak, yaklaşık 14 dakika."),
    ("""Aktarmasız hat: var
Biniş semti: Egekent
İniş semti: Şirinyer
Toplam aktarmasız hat: 5
En az duraklı: 302 | Egekent Sanayi durağından Şirinyer Pazar durağına | 8 durak | 19 dakika""",
     "Egekent ile Şirinyer arasında aktarmasız giden 5 hat var. En az duraklı olanı 302 "
     "numaralı hat: Egekent Sanayi durağından Şirinyer Pazar durağına 8 durak, "
     "yaklaşık 19 dakika."),
    ("""Nereden: Egekent
Nereye: Sanayi
Aktarmasız hat: yok, bir aktarma gerekli
Önce 302 | Egekent 2 durağından bugün saat 09:14 | Otogar durağında inin
Yürüyüş | 120 metre
Sonra 54 | Otogar Giriş durağından saat 09:40 | Sanayi Cami durağına varış 10:05
Toplam | 51 dakika""",
     "Egekent ile Sanayi arasında aktarmasız hat yok, bir aktarmayla gidebilirsiniz. "
     "Önce 302 numaralı hatla Egekent 2 durağından bugün saat 09:14 seferine binin, Otogar "
     "durağında inin ve 120 metre yürüyün. Sonra 54 numaralı hatla Otogar Giriş durağından saat "
     "09:40 seferine binin, Sanayi Cami durağına varış 10:05. Toplam 51 dakika."),
    ("""Nereden: Şirinyer
Nereye: Köprü
Aktarmasız hat: yok, bir aktarma gerekli
Önce 54 | Şirinyer Pazar durağından yarın saat 07:20 | Çiçek Sokak durağında inin
Sonra 47 | Çiçek Sokak durağından saat 07:45 | Köprü durağına varış 08:02
Toplam | 42 dakika""",
     "Şirinyer ile Köprü arasında aktarmasız hat yok, bir aktarmayla gidebilirsiniz. "
     "Önce 54 numaralı hatla Şirinyer Pazar durağından yarın saat 07:20 seferine binin, Çiçek "
     "Sokak durağında inin. Sonra 47 numaralı hatla Çiçek Sokak durağından saat 07:45 seferine "
     "binin, Köprü durağına varış 08:02. Toplam 42 dakika."),
    ("""Hat: 302
Güzergâh
Egekent 2 yönü | 31 durak | ilk durak Otogar | son durak Egekent 2 | arada Sanayi, Çiçek Sokak
Otogar yönü | 29 durak | ilk durak Egekent 2 | son durak Otogar | arada Çiçek Sokak, Köprü""",
     "302 numaralı hat Egekent 2 yönünde Otogar durağından başlayıp Sanayi ve Çiçek Sokak "
     "üzerinden Egekent 2 durağına gidiyor, 31 durak. Otogar yönünde ise 29 durak var."),
]


def answer_messages(facts: str) -> list[dict]:
    messages = [{"role": "system", "content": WRITE_ANSWER}]
    for given, written in _ANSWER_EXAMPLES:
        messages.append({"role": "user", "content": given})
        messages.append({"role": "assistant", "content": written})
    messages.append({"role": "user", "content": facts})
    return messages


def _call_messages(question: str, name: str, arguments: dict) -> list[dict]:
    return [
        {"role": "user", "content": question},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": name, "arguments": arguments}}],
        },
        {"role": "tool", "tool_name": name, "content": "tamam"},
        {"role": "assistant", "content": "Tamam."},
    ]


def tool_selection_messages(
    question: str,
    previous: tuple[str, str, dict] | None = None,
    with_examples: bool = True,
    excluded: tuple[str, ...] = (),
) -> list[dict]:
    """previous: bir önceki soru, çağrılan fonksiyon ve parametreleri (sohbet bağlamı)."""
    messages = [{"role": "system", "content": SELECT_TOOL}]
    for example in _EXAMPLES if with_examples else []:
        if example[1] not in excluded:
            messages += _call_messages(*example)
    if previous:
        messages += _call_messages(*previous)
    messages.append({"role": "user", "content": question})
    return messages
