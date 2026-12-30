"""Dil modeline tanıtılan fonksiyonlar.

Model yalnızca hangi fonksiyonun hangi parametreyle çağrılacağını seçer; cevabı hesaplamaz.
Küçük modeller uzun tanımlarda şaşırdığı için açıklamalar kısa ve birbirinden ayrık tutulur.
"""


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


def _text(description: str) -> dict:
    return {"type": "string", "description": description}


_STATION = "Durak adı, kullanıcının yazdığı gibi, ek almadan. Örnek: Konak"
_ROUTE = "Hat numarası ya da adı. Örnek: 72, M1, Konak Tramvayı"

TOOLS = [
    _tool(
        "yaklasan_seferler",
        "Bir duraktan yakında kalkacak seferleri ve saatlerini bulur. "
        "Ne zaman geçecek, kaç dakika sonra, birazdan ne var gibi sorular için.",
        {
            "durak": _text(_STATION),
            "dakika": {
                "type": "integer",
                "description": "Kaç dakika içindeki seferler. Yarım saat 30, bir saat 60. "
                "Kullanıcı süre söylemediyse 30.",
            },
            "hat": _text("Yalnızca belirli bir hat soruluyorsa hat numarası ya da adı"),
        },
        ["durak"],
    ),
    _tool(
        "sonraki_seferler",
        "Az önce listelenen seferlerden sonrakileri bulur. Yalnızca önceki cevabın devamı "
        "istendiğinde: peki ondan sonraki, sonra ne var.",
        {},
        [],
    ),
    _tool(
        "duraktan_gecen_hatlar",
        "Tek bir duraktan geçen, orada duran, o durağı kullanan hatları listeler. "
        "Saat bilgisi vermez.",
        {"durak": _text(_STATION)},
        ["durak"],
    ),
    _tool(
        "hattin_ilk_son_seferi",
        "Bir hattın günün ilk ve son sefer saatlerini bulur.",
        {
            "hat": _text(_ROUTE),
            "gun": {
                "type": "string",
                "enum": ["bugün", "yarın"],
                "description": "Varsayılan bugün",
            },
        },
        ["hat"],
    ),
    _tool(
        "aktarmasiz_hatlar",
        "İki durak arasında aktarma yapmadan, tek vasıtayla, direkt giden hatları bulur. "
        "Bir yere hangi otobüsün gittiği sorulduğunda da bu fonksiyon.",
        {
            "baslangic": _text("Binilecek durağın adı. Söylenmediyse boş bırak"),
            "varis": _text("Gidilecek yerin adı"),
        },
        ["varis"],
    ),
    _tool(
        "hat_guzergahi",
        "Bir hattın hangi duraklardan geçtiğini, nereye gittiğini ve son durağını bulur. "
        "Hat numarası söylenmiş olmalı.",
        {"hat": _text(_ROUTE), "durak": _text("Hattın geçip geçmediği sorulan yer, varsa")},
        ["hat"],
    ),
    _tool(
        "eksik_bilgi",
        "Otobüs, metro ya da tramvay sorusu ama hangi durak ya da hat olduğu söylenmemiş: "
        "bu otobüs, bizim araba, buradan.",
        {},
        [],
    ),
    _tool(
        "kapsam_disi",
        "Diğer fonksiyonların cevaplayamadığı her soru için: ücret, kart, hava durumu, "
        "gecikme, arıza, araç konumu, aktarmalı yol tarifi, genel bilgi ya da sohbet.",
        {"konu": _text("Sorunun konusu, bir iki kelime")},
        ["konu"],
    ),
]
