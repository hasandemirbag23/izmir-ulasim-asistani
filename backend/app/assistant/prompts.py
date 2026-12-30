"""Dil modeline verilen talimatlar ve örnekler."""

SELECT_TOOL = """Sen İzmir toplu taşıma asistanısın. \
Görevin, kullanıcının sorusuna uyan tek bir fonksiyonu çağırmak.

Kurallar:
- Her zaman bir fonksiyon çağır, kendin cevap yazma.
- Durak ve hat adlarını sorudan tam olarak al, yalnızca sondaki eki çıkar. \
Adı kısaltma, düzeltme, tahmin etme.
- Soru diğer fonksiyonlara uymuyorsa kapsam_disi fonksiyonunu çağır."""

# Örnekler düz yazı olarak değil gerçek fonksiyon çağrısı olarak verilir; düz yazı
# verildiğinde küçük modeller çağrı yapmak yerine o yazıyı taklit edebiliyor.
_EXAMPLES = [
    ("Şirinyer Aktarma'dan 45 dakikada ne kalkar", "yaklasan_seferler",
     {"durak": "Şirinyer Aktarma", "dakika": 45}),
    ("Otogar'dan sırada ne var", "yaklasan_seferler", {"durak": "Otogar"}),
    ("302 Egekent 2 durağına ne zaman gelir", "yaklasan_seferler",
     {"durak": "Egekent 2", "hat": "302"}),
    ("otogar durağında neler duruyor", "duraktan_gecen_hatlar", {"durak": "otogar"}),
    ("302 kaçta başlıyor", "hattin_ilk_son_seferi", {"hat": "302"}),
    ("egekent 2 den otogara direkt var mı", "aktarmasiz_hatlar",
     {"baslangic": "egekent 2", "varis": "otogar"}),
    ("302 nerede kaldı", "kapsam_disi", {"konu": "canlı konum"}),
    ("selam", "kapsam_disi", {"konu": "sohbet"}),
]


def tool_selection_messages(question: str, with_examples: bool = True) -> list[dict]:
    messages = [{"role": "system", "content": SELECT_TOOL}]
    for text, name, arguments in _EXAMPLES if with_examples else []:
        call = {"function": {"name": name, "arguments": arguments}}
        messages.append({"role": "user", "content": text})
        messages.append({"role": "assistant", "content": "", "tool_calls": [call]})
        messages.append({"role": "tool", "tool_name": name, "content": "tamam"})
        messages.append({"role": "assistant", "content": "Tamam."})
    messages.append({"role": "user", "content": question})
    return messages
