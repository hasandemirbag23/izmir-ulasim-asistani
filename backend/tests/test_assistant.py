"""Asistan akışı. Dil modelinin yerine cevapları önceden belli bir taklit konur."""

import psycopg
import pytest

from app.assistant.limits import (
    LIVE,
    NEAREST,
    OUT_OF_SCOPE,
    TRAVEL_TIME,
    WHY_COUNTED,
    WHY_REFUSED,
)
from app.assistant.llm import ModelUnavailable, ToolCall
from app.assistant.resolve import _is_close
from app.assistant.service import Assistant, ChatRequest
from app.assistant.verify import Facts, UnsupportedText, verified_stream
from tests.test_queries import at

NOW = at(2026, 12, 30, 7, 55)


class FakeModel:
    def __init__(self, name=None, answer="", **arguments):
        self.call = ToolCall(name, arguments) if name else None
        self.answer = answer
        self.previous = None
        self.facts = None
        self.retry = None  # "sonraki" fonksiyonu olmadan yeniden sorulduğunda verilecek cevap

    def select_tool(self, question, previous=None, excluded=()):
        self.previous = previous
        return self.retry if excluded else self.call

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
        def select_tool(self, question, previous=None, excluded=()):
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


def test_ters_anlasilan_yon_duzeltilir(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Şehir Garı", varis="Konak")
    answer = ask(db, model, "Şehir Garı'na Çarşı'dan tek otobüsle gidebilir miyim?")
    # "Konak" soruda yok, kabul edilmez; yerine soruda geçen durak bulunur.
    assert (answer["result"]["station"], answer["result"]["destination"]) == ("Çarşı", "Şehir Garı")
    model = FakeModel("aktarmasiz_hatlar", baslangic="Şehir Garı", varis="Çarşı")
    answer = ask(db, model, "Şehir Garı'na Çarşı'dan tek otobüsle gidebilir miyim?")
    assert (answer["result"]["station"], answer["result"]["destination"]) == ("Çarşı", "Şehir Garı")


def test_durak_adi_gecen_soru_onceki_listenin_devami_sayilmaz(db):
    model = FakeModel("sonraki_seferler")
    model.retry = ToolCall("yaklasan_seferler", {"durak": "Çarşı"})
    answer = ask(db, model, "Çarşı durağından bir sonraki araç ne zaman?")
    assert answer["result"]["station"] == "Çarşı"


def test_durak_olmayan_soz_varis_sanilirsa_iki_durak_ayrilir(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Çarşı Şehir Garı", varis="tek vasıta")
    answer = ask(db, model, "Çarşı Şehir Garı arası tek vasıta var mı?")
    assert (answer["result"]["station"], answer["result"]["destination"]) == ("Çarşı", "Şehir Garı")


@pytest.mark.parametrize(
    ("wanted", "name", "close"),
    [
        ("tek vasıta", "Tekkebaşı", False),
        ("fahrettn altay", "Fahrettin Altay", True),
        ("evka", "Evka 3", True),
    ],
)
def test_tek_aday_ancak_yakin_ise_kabul_edilir(wanted, name, close):
    assert _is_close(wanted, name) is close


def test_eksik_durak_sorulur_ve_cevabi_hatirlanir(db):
    model = FakeModel("aktarmasiz_hatlar", varis="Şehir Garı")
    asked = ask(db, model, "Buradan Şehir Garı'na ne gider?")
    assert "Hangi duraktan bineceksiniz" in asked["text"]
    answered = ask(db, FakeModel(), "Çarşı", context=asked["done"]["context"])
    assert {r["route"] for r in answered["result"]["routes"]} == {"10", "M1"}


def test_eksik_bilgi_sorusu_iki_adimda_tamamlanir(db):
    first = ask(db, FakeModel("eksik_bilgi"), "Hangi arabaya bineyim?")
    assert "Nereye gideceksiniz" in first["text"]
    second = ask(db, FakeModel(), "şehir garı", context=first["done"]["context"])
    assert "Hangi duraktan" in second["text"]
    third = ask(db, FakeModel(), "çarşıdan", context=second["done"]["context"])
    assert third["result"]["kind"] == "direct"


def test_soruya_cevap_yerine_yeni_soru_sorulabilir(db):
    first = ask(db, FakeModel("eksik_bilgi"), "Otobüs ne zaman gelir?")
    other = ask(db, FakeModel(), "bilet ne kadar tutuyor", context=first["done"]["context"])
    assert other["text"] == OUT_OF_SCOPE


@pytest.mark.parametrize("name", ["Kanka", "bu", "Buradan", "Hacı bu"])
def test_hitap_ve_isaret_sozleri_durak_sayilmaz(db, name):
    asked = ask(db, FakeModel("yaklasan_seferler", durak=name), f"{name} otobüs ne zaman?")
    assert "Hangi duraktan" in asked["text"] and asked["options"] == []


def test_yonelme_ekli_ad_varis_sayilir(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Çarşıya", varis="yolcu")
    asked = ask(db, model, "Çarşıya gitmek için hangi arabaya bineceğim?")
    assert asked["done"]["context"]["asked_slot"] == "station"
    assert asked["done"]["context"]["call"]["destination"] == "Çarşı"


def test_hattin_guzergahi(db):
    answer = ask(db, FakeModel("hat_guzergahi", hat="10"), "10 numara nerelerden geçiyor?")
    assert answer["result"]["directions"][0]["stops"] == ["Konak", "Çarşı", "Şehir Garı"]
    assert "3 durak var, Konak durağından başlayıp Şehir Garı durağında" in answer["text"]


@pytest.mark.parametrize(("place", "reply"), [("Çarşı", "Evet"), ("Hastane", "Hayır")])
def test_hat_bir_yerden_geciyor_mu(db, place, reply):
    model = FakeModel("hat_guzergahi", hat="10", durak=place)
    assert ask(db, model, f"10 numara {place} durağından geçiyor mu?")["text"].startswith(reply)


@pytest.mark.parametrize(
    ("question", "reply"),
    [
        ("yolculuk ne kadar sürer", TRAVEL_TIME),
        ("En yakın durak hangisi?", NEAREST),
        ("10 numara nerede kaldı?", LIVE),
        ("Kumru nerede yenir?", OUT_OF_SCOPE),
    ],
)
def test_cevaplanamayan_konu_acikca_soylenir(db, question, reply):
    assert ask(db, FakeModel(), question)["text"] == reply


def test_kac_dakika_sonra_sorusu_yolculuk_suresi_sanilmaz(db):
    model = FakeModel("yaklasan_seferler", durak="Çarşı")
    answer = ask(db, model, "Çarşı'ya otobüsün gelmesine kaç dakika var?")
    assert answer["text"] not in (TRAVEL_TIME, OUT_OF_SCOPE)


@pytest.mark.parametrize(
    ("question", "asks"),
    [
        ("Şu araba garaja gider mi?", True),
        ("Bu otobüste nakit geçiyor mu?", False),
        ("Bu otobüs niye geç geldi?", False),
    ],
)
def test_modelin_kapsam_disi_sandigi_eksik_soru(db, question, asks):
    answer = ask(db, FakeModel("kapsam_disi", konu="?"), question)
    assert ("yazar mısınız" in answer["text"]) is asks


def test_sorunun_tamami_durak_adi_sayilmaz(db):
    question = "Kaç dakika var gelmesine?"
    answer = ask(db, FakeModel("yaklasan_seferler", durak=question), question)
    assert "Hangi duraktan" in answer["text"]


def test_durak_adi_gecen_soruda_ad_yeniden_sorulmaz(db):
    model = FakeModel("eksik_bilgi")
    assert ask(db, model, "hangi hatlar carsidan geciyor?")["result"]["station"] == "Çarşı"
    asked = ask(db, model, "Çarşıya giden araba hangisi?")["done"]["context"]
    assert (asked["asked_slot"], asked["call"]["destination"]) == ("station", "carsi")


def test_ulasim_disi_soruda_eksik_bilgi_kabul_edilmez(db):
    assert ask(db, FakeModel("eksik_bilgi"), "Gazilere indirim var mı?")["text"] == OUT_OF_SCOPE


def test_durak_sanilan_hattin_ilk_seferi(db):
    model = FakeModel("yaklasan_seferler", durak="10")
    assert ask(db, model, "10 numaralı otobüs en erken kaçta?")["result"]["kind"] == "spans"


def test_yalniz_binis_duragi_verilen_gecen_hatlar_sorusu(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="çarşı")
    assert ask(db, model, "çarşıdan hangi otobüsler geçer?")["result"]["kind"] == "routes"


def test_model_vazgecse_de_acik_soru_cevaplanir(db):
    answer = ask(db, FakeModel("kapsam_disi", konu="?"), "hangi hatlar carsidan geciyor?")
    assert answer["result"]["station"] == "Çarşı"


def test_haftanin_gunu_sorulursa_o_gunun_takvimi(db):
    model = FakeModel("hattin_ilk_son_seferi", hat="10", gun="bugün")  # model günü yanlış verse de
    assert "3 Ocak pazar günü seferi yok" in ask(db, model, "10 pazar günü kaçta?")["text"]
    monday = ask(db, model, "10 pazartesi günü kaçta?")
    assert monday["result"]["day"] == "2027-01-04"


def test_baska_bir_saat_sorulursa_simdiki_seferler_verilmez(db):
    model = FakeModel("yaklasan_seferler", durak="Çarşı")
    call = ask(db, model, "Çarşı'dan saat 18:30'da ne geçer?")["done"]["context"]["call"]
    assert "T18:30" in str(call["start"]) or "18:30" in str(call["start"])
    vague = ask(db, model, "Çarşı'dan yarın ne geçer?")
    assert vague["result"] is None and "Hangi saatteki" in vague["text"]


def test_sure_modelden_degil_sorudan_alinir(db):
    model = FakeModel("yaklasan_seferler", durak="Çarşı", dakika=2)
    context = ask(db, model, "Çarşı'dan 2 saat içinde ne kalkar?")["done"]["context"]
    assert context["call"]["minutes"] == 120


def test_veritabani_koparsa_hata_soylenir():
    class Down:
        def fetch(self, *_):
            raise psycopg.OperationalError("koptu")

    answer = ask(Down(), FakeModel("duraktan_gecen_hatlar", durak="Çarşı"), "Çarşı'dan ne geçer?")
    assert "Veritabanına şu anda ulaşılamıyor" in answer["text"] and "done" in answer


def test_semt_adiyla_sorulursa_yakin_duraklara_da_bakilir(db):
    # "Fuar" durağından Göl'e hat yok, 500 metre ötedeki "Fuar Kapı"dan var.
    model = FakeModel("aktarmasiz_hatlar", baslangic="Fuar", varis="Göl")
    answer = ask(db, model, "Fuar'dan Göl'e nasıl giderim?")
    assert "40 numaralı hat: Fuar Kapı durağından Göl durağına 2 durak" in answer["text"]
    assert answer["result"]["routes"][0]["origin"] == "Fuar Kapı"


def test_adi_benzeyen_uzak_durak_onerilmez(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Göl", varis="Fuar")
    answer = ask(db, model, "Göl'den Fuar'a nasıl giderim?")
    assert answer["result"] is None and answer["text"].startswith("Hayır")


@pytest.mark.parametrize("name", ["Çarşıda", "Çarşın", "Çarşı"])
def test_modelin_yanlis_kestigi_ek_sorudan_duzeltilir(db, name):
    model = FakeModel("duraktan_gecen_hatlar", durak=name)
    assert ask(db, model, "carsidan hangi hatlar gecer")["result"]["station"] == "Çarşı"


def test_semt_adi_durak_sorulmadan_cevaplanir(db):
    # "Liman" adında durak yok; "Liman Giriş" ve "Liman Çıkış" var.
    model = FakeModel("aktarmasiz_hatlar", baslangic="Limanda", varis="Göl")
    answer = ask(db, model, "limandan göle nasıl giderim")
    assert answer["text"].startswith("Liman ile Göl çevresindeki")
    assert answer["result"]["routes"][0]["origin"] == "Liman Giriş"


def test_modelin_cevirdigi_ad_sorudan_bulunur(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Çarşı", varis="City Garage")
    answer = ask(db, model, "çarşıdan şehir garına nasıl giderim")
    assert answer["result"]["destination"] == "Şehir Garı"


def test_modelin_yanlis_turde_anladigi_yolculuk(db):
    for name in ("kapsam_disi", "hat_guzergahi", None):
        answer = ask(db, FakeModel(name), "Çarşı'dan Şehir Garı'na metro var mı?")
        assert answer["result"]["destination"].casefold() == "şehir garı"


def test_ayri_ilcelerde_gecen_ad_tek_hat_varsa_sorulmaz(db):
    # İki "Konak" var; Çarşı'ya yalnızca birinden hat gidiyor.
    model = FakeModel("aktarmasiz_hatlar", baslangic="Konak", varis="Çarşı")
    assert ask(db, model, "konaktan çarşıya nasıl giderim")["result"]["kind"] == "direct"


def test_hat_yoksa_yurume_mesafesine_bakilir(db):
    # "Pazaryolu"ndan hat geçmiyor, 330 metre ötedeki "Liman Giriş"ten geçiyor.
    model = FakeModel("aktarmasiz_hatlar", baslangic="Pazaryolu", varis="Göl")
    answer = ask(db, model, "pazaryolundan göle nasıl giderim")
    assert answer["result"]["routes"][0]["origin"] == "Liman Giriş"


@pytest.mark.parametrize("message", ["nasıl yok", "Emin misin?", "abi yanlış"])
def test_itiraz_edilince_cevabin_dayanagi_aciklanir(db, message):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Göl", varis="Fuar")
    first = ask(db, model, "Göl'den Fuar'a nasıl giderim?")
    second = ask(db, FakeModel(), message, context=first["done"]["context"])
    assert "“Göl”, “Fuar”" in second["text"] and "tek aktarmalı" in second["text"].lower()


def test_onceki_cevap_yokken_itiraz_kapsam_disidir(db):
    assert ask(db, FakeModel(), "nasıl yok")["text"] == OUT_OF_SCOPE


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("kaç durak var", "Veride toplam 13 durak var"),
        ("İzmir'de toplam kaç hat var?", "Veride toplam 6 hat var"),
        ("kaç metro hattı var", "Veride 1 metro hattı var."),
        ("durak sayısı nedir", "Veride toplam 13 durak var"),
        ("ne kadar durak var", "Veride toplam 13 durak var"),
        ("kaç otobüs var", "Araç sayısı tarife verisinde yok."),
        ("fuarda kaç durak var", "Adı “Fuar” ile başlayan 3 durak var."),
    ],
)
def test_sayi_sorulari(db, question, expected):
    assert ask(db, FakeModel(), question)["text"].startswith(expected)


def test_hat_konusulurken_kac_durak_o_hattin_duraklaridir(db):
    first = ask(db, FakeModel("hattin_ilk_son_seferi", hat="10"), "10 bugün kaçta başlıyor?")
    answer = ask(db, FakeModel(), "kaç durak var", context=first["done"]["context"])
    assert answer["result"]["kind"] == "itinerary"


def test_sayiya_itiraz_sayimi_aciklar(db):
    refused = ask(db, FakeModel(), "Bilet kaç lira?")
    counted = ask(db, FakeModel(), "kaç durak var", context=refused["done"]["context"])
    assert ask(db, FakeModel(), "nasıl yok", context=counted["done"]["context"])["text"] == (
        WHY_COUNTED
    )


def test_red_cevabina_itiraz_onceki_cevapla_karistirilmaz(db):
    refused = ask(db, FakeModel(), "Bilet kaç lira?")
    assert ask(db, FakeModel(), "nasıl yok", context=refused["done"]["context"])["text"] == (
        WHY_REFUSED
    )
    model = FakeModel("aktarmasiz_hatlar", baslangic="Göl", varis="Fuar")
    answered = ask(db, model, "Göl'den Fuar'a nasıl giderim?")
    refused = ask(db, FakeModel(), "Bilet kaç lira?", context=answered["done"]["context"])
    text = ask(db, FakeModel(), "nasıl yok", context=refused["done"]["context"])["text"]
    assert text == WHY_REFUSED


@pytest.mark.parametrize("wrong", ["hat_guzergahi", "aktarmasiz_hatlar"])
def test_adlarla_calisamayacak_fonksiyon_duzeltilir(db, wrong):
    answer = ask(db, FakeModel(wrong), "Çarşı durağından hangi hatlar geçiyor?")
    assert answer["result"]["kind"] == "routes"


def test_durakta_olmayan_arac_turu_yakin_duraklarda_aranir(db):
    first = ask(db, FakeModel("duraktan_gecen_hatlar", durak="Göl"), "gölden hangi hatlar geçiyor")
    text = ask(db, FakeModel(), "metro ya da otobüs yok mu", context=first["done"]["context"])[
        "text"
    ]
    assert "otobüs hattı geçiyor" in text and "500 metre çevresinden metro geçmiyor" in text


def test_takip_sorusu_onceki_cevaba_baglanir(db):
    spans = ask(db, FakeModel("hattin_ilk_son_seferi", hat="10"), "10 kaçta başlıyor")
    context = spans["done"]["context"]
    assert ask(db, FakeModel(), "peki yarın", context=context)["result"]["day"] != (
        spans["result"]["day"]
    )
    assert ask(db, FakeModel(), "çarşıda duruyor mu", context=context)["text"].startswith("Evet")


def test_aktarmasiz_hattan_sonra_ne_zaman_kalktigi_sorulur(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Fuar", varis="Göl")
    context = ask(db, model, "Fuar'dan Göl'e nasıl giderim")["done"]["context"]
    call = ask(db, FakeModel("yaklasan_seferler"), "ne zaman kalkıyor", context=context)["done"][
        "context"
    ]["call"]
    assert call["tool"] == "yaklasan_seferler" and call["route"] == "40"


@pytest.mark.parametrize(
    ("message", "start"), [("merhaba", "Merhaba"), ("teşekkürler", "Rica ederim")]
)
def test_selam_ve_tesekkur(db, message, start):
    assert ask(db, FakeModel(), message)["text"].startswith(start)


def test_son_sefer_uydurulamaz():
    facts = Facts(text="Durak: Çarşı\nToplam sefer: 9\n10 | Göl yönü | 08:00", fallback="yedek")
    with pytest.raises(UnsupportedText):
        list(verified_stream(facts, ["Son sefer 10 numaralı hat, Göl yönü, saat 08:00."]))


def test_yalniz_durak_adi_yazilirsa_hatlari_listelenir(db):
    assert ask(db, FakeModel(), "Şehir Garı")["result"]["kind"] == "routes"


def test_saat_sorulduysa_saatsiz_liste_verilmez(db):
    answer = ask(db, FakeModel("duraktan_gecen_hatlar"), "saat 18:30da şehir garından ne geçer")
    assert answer["done"]["context"]["call"]["tool"] == "yaklasan_seferler"


def test_oradan_onceki_duragi_gosterir(db):
    first = ask(db, FakeModel("duraktan_gecen_hatlar"), "Şehir Garı durağından hangi hatlar geçer")
    context = first["done"]["context"]
    call = ask(db, FakeModel("hat_guzergahi"), "oradan çarşıya", context=context)["done"][
        "context"
    ]["call"]
    assert (call["tool"], call["station"], call["destination"]) == (
        "aktarmasiz_hatlar", "Şehir Garı", "Çarşı",
    )


def test_donus_yonu_sorulabilir(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Çarşı", varis="Şehir Garı")
    context = ask(db, model, "çarşıdan şehir garına nasıl giderim")["done"]["context"]
    call = ask(db, FakeModel(), "peki dönüş", context=context)["done"]["context"]["call"]
    assert (call["station"], call["destination"]) == ("Şehir Garı", "Çarşı")


def test_saatli_sorudan_sonra_gun_degisir_saat_kalir(db):
    first = ask(db, FakeModel("yaklasan_seferler"), "yarın 9'da şehir garından ne kalkıyor")
    before = first["done"]["context"]["call"]["start"]
    followed = ask(db, FakeModel(), "peki cumartesi", context=first["done"]["context"])
    after = followed["done"]["context"]["call"]["start"]
    assert after[:10] != before[:10] and after[10:] == before[10:]


def test_oradan_model_cagrilmadan_baglanir(db):
    first = ask(db, FakeModel("duraktan_gecen_hatlar"), "Şehir Garı durağından hangi hatlar geçer")
    call = ask(db, FakeModel("kapsam_disi"), "oradan çarşıya", context=first["done"]["context"])[
        "done"
    ]["context"]["call"]
    assert (call["station"], call["destination"]) == ("Şehir Garı", "Çarşı")


def test_gece_sorulduysa_butun_hatlar_listelenmez(db):
    answer = ask(db, FakeModel("duraktan_gecen_hatlar"), "gece şehir garından otobüs var mı")
    assert answer["done"]["context"]["call"]["tool"] == "yaklasan_seferler"


def test_aktarmasiz_hat_yoksa_aktarmali_yol_verilir(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Çarşı", varis="Adalar")
    answer = ask(db, model, "çarşıdan adalara nasıl giderim")
    assert answer["result"]["kind"] == "transfer"
    assert "aktarmasız hat yok, bir aktarmayla" in answer["text"]
    assert "varış saat 08:35. Toplam 30 dakika" in answer["text"]


def test_yolculuk_suresi_iki_yer_verilince_soylenir(db):
    answer = ask(db, FakeModel(), "Çarşı'dan Şehir Garı'na kaç dakika sürer?")
    assert "yaklaşık 3 dakika" in answer["text"]
    again = ask(db, FakeModel(), "kaç dakika sürüyor", context=answer["done"]["context"])
    assert again["result"] == answer["result"]


def test_yanlis_yazilan_durak_duzeltilir(db):
    model = FakeModel("duraktan_gecen_hatlar", durak="Pazryolu")
    call = ask(db, model, "pazryolundan hangi hatlar geçiyor")["done"]["context"]["call"]
    assert call["station"] == "Pazaryolu"


def test_hat_calisiyor_mu(db):
    answer = ask(db, FakeModel("kapsam_disi"), "bu saatte m1 çalışıyor mu")
    assert answer["result"]["kind"] == "spans"


def test_aktarmasiz_hat_varken_yok_denemez():
    facts = Facts(text="Aktarmasız hat: var\nToplam aktarmasız hat: 1", fallback="yedek")
    for wrong in ("Aktarmasız hat yok.", "Bir aktarmayla gidebilirsiniz."):
        with pytest.raises(UnsupportedText):
            list(verified_stream(facts, [wrong]))


def test_bulunan_yol_haritaya_verilir(db):
    model = FakeModel("aktarmasiz_hatlar", baslangic="Çarşı", varis="Adalar")
    rides = ask(db, model, "çarşıdan adalara nasıl giderim")["result"]["rides"]
    assert [[s["name"] for s in r["stops"]] for r in rides] == [
        ["Çarşı", "Şehir Garı"],
        ["Rıhtım", "Adalar"],
    ]
    assert len(rides[0]["line"]) == 2  # çizgisi olmayan hatta duraklar birleştirilir
