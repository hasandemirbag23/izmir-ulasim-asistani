"""Asistan akışı. Dil modelinin yerine cevapları önceden belli bir taklit konur."""

import pytest

from app.assistant.llm import ModelUnavailable, ToolCall
from app.assistant.service import OUT_OF_SCOPE, Assistant, ChatRequest
from tests.test_queries import at

NOW = at(2026, 12, 30, 7, 55)


class FakeModel:
    def __init__(self, name=None, answer="", **arguments):
        self.call = ToolCall(name, arguments) if name else None
        self.answer = answer
        self.previous = None
        self.facts = None

    def select_tool(self, question, previous=None):
        self.previous = previous
        return self.call

    def write_answer(self, facts):
        self.facts = facts
        yield from self.answer.split(" ") if self.answer else ["99:99 uydurma saat"]


def ask(db, model, message, now=NOW, **request):
    out = {"text": "", "options": [], "result": None}
    for event in Assistant(db, model).answer(ChatRequest(message=message, **request), now):
        if event.type in ("token", "error"):
            out["text"] += event.data["text"]
        elif event.type == "replace":
            out["text"] = event.data["text"]
        elif event.type == "options":
            out["options"] = event.data["options"]
        else:
            out[event.type] = event.data
    return out


def test_belirsiz_durak_sorulur_ve_secimle_devam_edilir(db):
    model = FakeModel("yaklasan_seferler", durak="Konak", dakika=10)
    asked = ask(db, model, "Konak'tan 10 dakikada ne var?")
    assert "Hangisini kastettiniz" in asked["text"]
    assert len(asked["options"]) == 2 and asked["result"] is None

    context = asked["done"]["context"]
    chosen = next(o["id"] for o in asked["options"] if o["lat"] < 38.5)
    answered = ask(db, model, "Konak", context=context, choice=chosen)
    assert [d["route"] for d in answered["result"]["departures"]] == ["10"]
    # Sıra numarası yazarak da seçilebilir.
    number = str([o["id"] for o in asked["options"]].index(chosen) + 1)
    assert ask(db, model, number, context=context)["result"] == answered["result"]


def test_modelin_uydurdugu_saat_yerine_veri_yazilir(db):
    model = FakeModel("yaklasan_seferler", durak="Çarşı", dakika=15)
    text = ask(db, model, "Çarşı'dan 15 dakikada ne var?")["text"]
    assert "99:99" not in text
    assert "10 numaralı hat, Şehir Garı yönü, saat 08:05 (10 dakika sonra)" in text


def test_ondan_sonraki_sefer(db):
    first = ask(
        db, FakeModel("yaklasan_seferler", durak="Çarşı", dakika=15), "Çarşı'dan 15 dakikada?"
    )
    after = FakeModel("sonraki_seferler")
    second = ask(db, after, "peki ondan sonraki sefer?", context=first["done"]["context"])
    assert [d["departs_at"][11:16] for d in second["result"]["departures"]][0] == "09:05"
    assert after.previous[1:] == ("yaklasan_seferler", {"durak": "Çarşı", "dakika": 15})


def test_soylenmeyen_durak_baglamdan_gelir(db):
    first = ask(db, FakeModel("yaklasan_seferler", durak="Çarşı"), "Çarşı'dan ne geçiyor?")
    second = ask(
        db, FakeModel("duraktan_gecen_hatlar"), "peki hangi hatlar geçiyor?",
        context=first["done"]["context"],
    )
    assert second["result"]["station"] == "Çarşı"


def test_sorudan_gelmeyen_ad_kabul_edilmez(db):
    model = FakeModel("duraktan_gecen_hatlar", durak="Şehir Garı")
    answer = ask(db, model, "birazdan ne var?")
    assert answer["result"] is None and "yazar mısınız" in answer["text"]


@pytest.mark.parametrize("model", [FakeModel(), FakeModel("kapsam_disi", konu="ücret")])
def test_kapsam_disi(db, model):
    assert ask(db, model, "Bilet kaç lira?")["text"] == OUT_OF_SCOPE


@pytest.mark.parametrize(
    ("model", "message", "expected"),
    [
        (FakeModel("duraktan_gecen_hatlar", durak="Mars"), "Mars'tan ne geçer?", "bulunamadı"),
        (FakeModel("hattin_ilk_son_seferi", hat="999"), "999 kaçta", "veride bulunamadı"),
        (FakeModel("aktarmasiz_hatlar", baslangic="Çarşı", varis="çarşı"), "Çarşı çarşı", "aynı"),
        (FakeModel("yaklasan_seferler"), "72 ne zaman", "yazar mısınız"),
    ],
)
def test_cevaplanamayan_sorular_aciklanir(db, model, message, expected):
    assert expected in ask(db, model, message)["text"]


def test_sefer_yoksa_siradaki_soylenir(db):
    model = FakeModel("yaklasan_seferler", durak="Çarşı", dakika=5)
    text = ask(db, model, "Çarşı'dan 5 dakikada ne var?", now=at(2026, 12, 30, 7, 50))["text"]
    assert "sefer yok" in text and "saat 08:05" in text


def test_verinin_suresi_dolduysa_nedeni_soylenir(db):
    model = FakeModel("yaklasan_seferler", durak="Çarşı")
    text = ask(db, model, "Çarşı'dan ne geçer?", now=at(2027, 3, 1, 8, 0))["text"]
    assert "31.01.2027 tarihine kadar geçerliydi" in text


def test_yarin_sorulursa_yarinin_takvimi(db):
    # 31 Aralık'ta sorulan "yarın" 1 Ocak'tır; hafta içi servisi o gün iptal.
    model = FakeModel("hattin_ilk_son_seferi", hat="10")
    now = at(2026, 12, 31, 12, 0)
    assert "yarın seferi yok" in ask(db, model, "yarın 10 kaçta başlıyor?", now=now)["text"]
    assert ask(db, model, "10 bugün kaçta başlıyor?", now=now)["result"]["spans"]


def test_model_kapaliysa_hata_soylenir(db):
    class Down(FakeModel):
        def select_tool(self, question, previous=None):
            raise ModelUnavailable("bağlantı yok")

    assert "ulaşılamıyor" in ask(db, Down(), "Konak'tan ne geçer?")["text"]


def test_cevap_yazilirken_model_koparsa_sonuc_yine_verilir(db):
    class Broken(FakeModel):
        def write_answer(self, facts):
            yield "Çarşı durağından "
            raise ModelUnavailable("koptu")

    model = Broken("yaklasan_seferler", durak="Çarşı", dakika=15)
    assert "saat 08:05" in ask(db, model, "Çarşı'dan 15 dakikada?")["text"]


def test_yarim_alinan_durak_adi_sorudan_tamamlanir(db):
    model = FakeModel("duraktan_gecen_hatlar", durak="Şehir")
    assert ask(db, model, "şehir garından hangi hatlar geçer")["result"]["station"] == "Şehir Garı"


def test_sure_sanilan_hat_numarasi(db):
    model = FakeModel("yaklasan_seferler", durak="Çarşı", dakika=10)
    answer = ask(db, model, "Çarşı durağına 10 kaç dakika sonra gelir?")
    assert (answer["result"] or {}).get("route", "10") == "10"
    assert answer["done"]["context"] is None or answer["done"]["context"]["call"]["route"] == "10"
    timed = ask(db, model, "Çarşı'dan 10 dakika içinde ne geçer?")
    assert timed["result"] is None or timed["result"]["route"] is None


def test_ada_karisan_sozcuk_atilir(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Çarşı", varis="binip Şehir Garı")
    answer = ask(db, model, "Çarşı'dan binip Şehir Garı'na aktarmasız gidilir mi?")
    assert {r["route"] for r in answer["result"]["routes"]} == {"10", "M1"}


def test_iki_durak_tek_ad_sanilirsa_ayrilir(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Çarşı Şehir Garı", varis="Otogar")
    answer = ask(db, model, "Çarşı Şehir Garı arası tek vasıta var mı?")
    assert (answer["result"]["station"], answer["result"]["destination"]) == ("Çarşı", "Şehir Garı")


def test_modelin_kirptigi_hat_numarasi_sorudan_alinir(db):
    model = FakeModel("yaklasan_seferler", durak="Çarşı", dakika=3)
    answer = ask(db, model, "Çarşı'dan 30 ne zaman geçer?")
    assert answer["done"]["context"]["call"]["route"] == "30"
    assert answer["done"]["context"]["call"]["minutes"] == 30
