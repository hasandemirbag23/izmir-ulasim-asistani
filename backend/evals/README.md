# Model karşılaştırması

30 Aralık 2026, MacBook (Apple M2, 16 GB bellek), Ollama 0.40.26, Metal ile ekran kartında.
Modeller Ollama'nın varsayılan sıkıştırılmış sürümleridir; sıcaklık 0, düşünme modu kapalı.

## 1. Model seçimi (`questions_200.json`)

Beş soru türünün her birinden 40 soru. Durak ve hatlar veritabanından rastgele seçildi, soruların
dörtte biri Türkçe karaktersiz. Sorular kalıplardan üretildiği için gerçek kullanıcıların
yazacaklarından daha düzenlidir.

| Model | Fonksiyon | Fonksiyon + parametre | Uygulamada | %95 güven aralığı | Medyan süre |
|---|---|---|---|---|---|
| **qwen3:1.7b** | 175 | 157 | **176/200** | %83-92 | **0,63 sn** |
| qwen2.5:3b | 172 | 148 | 158/200 | %73-84 | 1,93 sn |
| llama3.2:3b (örneksiz) | 162 | 118 | 119/200 | %53-66 | 1,34 sn |

- **Uygulamada:** Model kapsam dışı bir soruda fonksiyon çağırmazsa uygulama onun yazdığı metni
  göstermez, bilmediğini söyler. Bu yüzden o sorular uygulamada doğru sonuçlanır.
- Süre yalnızca fonksiyon seçme adımıdır.
- Her model geliştirme sorularında (`questions.json`) en iyi sonucu veren biçimle sınandı. Llama
  örnek çağrılarla Türkçe adları bozduğu için (Üçyol yerine "Threeyol") örneksiz çalıştırıldı.
- Örnekler düz yazı olarak verildiğinde qwen3 çağrı yapmak yerine yazıyı taklit etti (5/25);
  aynı örnekler gerçek fonksiyon çağrısı olarak verilince 22/25'e çıktı.

## 2. Son ölçüm (`questions_300.json`)

qwen3:1.7b'nin 200 sorudaki hatalarına bakılarak talimatlar ve çıktıyı denetleyen kod geliştirildi.
Ardından, başka duraklar ve başka cümle kalıplarıyla üretilen 300 yeni soru bir kez soruldu.
Bu kez soru asistanın tamamından geçti: model, ad eşleştirme ve veritabanı.

| Soru türü | Doğru |
|---|---|
| Hattın ilk ve son seferi | 60/60 |
| Duraktan geçen hatlar | 59/60 |
| Kapsam dışı | 58/60 |
| Aktarmasız hat | 55/60 |
| Yaklaşan seferler | 54/60 |
| **Toplam** | **286/300 (%95,3; güven aralığı %92-97)** |

14 hatanın 3'ünde yön ters anlaşıldı ve ters yönün cevabı verildi. Kalan 11'inde asistan durağı
yeniden sordu ya da bilgiyi bulamadığını söyledi. Bu hataların bir kısmı sonradan düzeltildi;
tablo düzeltmeden önceki sonuçtur, çünkü düzeltmeler bu sorular görüldükten sonra yapıldı.

## 3. Günlük dil

Eksik, belirsiz ve ağızla yazılmış sorular: "Abi merkeze giden araba hangisi?". Doğru davranış
çoğunlukla cevap vermek değil, eksik durağı sormak ya da bilginin veride olmadığını söylemektir.

| Set | Beklenen davranış |
|---|---|
| `gunluk_dil.json`, ilk ölçüm | 82/160 |
| `gunluk_dil.json`, bu sorulara bakılarak yapılan düzeltmelerden sonra | 150/160 |
| **`gunluk_dil_son.json`, düzeltmelerde hiç kullanılmayan sorular** | **15/20** |

Son setteki 5 hatanın 4'ünde asistan, veride olmayan bir konuda ("Bavulla bineceğim, körüklü
otobüs mü?") bilmediğini söylemek yerine durak sordu. Birinde kullanıcının söylediği durağın
seferlerini listeledi. Hiçbirinde bilgi uydurmadı.

Bu düzeltmelerden sonra ilk iki set yeniden soruldu: 199/200 ve 295/300. Bunlar yalnızca
bozulma kontrolüdür, sorular artık görülmüş olduğu için başarı ölçüsü sayılmaz.

Takip soruları, aktarmalı yol ve yazım düzeltmesi eklendikten sonra aynı kontrol tekrarlandı:

| Set | Önceki | Son sürüm |
|---|---|---|
| `questions_300.json` | 295/300 | 298/300 |
| `gunluk_dil.json` | 150/160 | 146/160 |

300 sorunun 43'ünde asistan hangi durağın kastedildiğini sordu. Günlük dilde sonuç 4 soru geriledi;
kalan 14 hatanın 6'sında durak sorması gerekirken bilginin veride olmadığını söylüyor.

## 4. Semt adları

Yukarıdaki setlerde durakların tam adı kullanılmıştı. Gerçek bir kullanıcı "balçovadan narlıdereye
nasıl giderim" diye sorunca asistan, metro bu iki semti bağladığı halde "hat yok" dedi: "Narlıdere"yi
semt değil, o adı taşıyan tek durak sanmıştı. Ölçümler bu hatayı gösterememişti.

Düzeltmeden sonra elle yazılmış 20 soru (`semt.json`; ilk ölçümde 11/20, kalan 9'unda gereksiz yere
durak sordu) ve durak adlarından rastgele üretilen 40 soru doğru cevaplandı. Son sürümde 40 sorunun
39'u doğru, birinde ("Çamtepe") hangi durak olduğunu soruyor. `semt.json` düzeltme
sırasında kullanıldı, 40 soru da belli kalıplardan üretildi; bu sonuçlar gerçek kullanımdaki
başarıyı göstermez.

## 5. Dört soru tipi, serbest dille

Şartnamedeki dört soru tipi günlük dille yazıldı: "bucadayım konağa geçeceğim ne bineyim".
Fonksiyon ve parametrelerin hepsi doğruysa soru doğru sayılır. "Son hal" sütunu, hatalar görülüp
düzeltildikten sonradır; yeni sorulardaki başarıyı yalnızca ilk deneme sütunu gösterir.

| Set | İlk deneme | Son hal |
|---|---|---|
| `core.json` (adlar henüz modele bırakılıyordu) | 32/42 | 42/42 |
| `core_son.json` | 33/40 | 38/40 |
| `core_son2.json` | 26/30 | 29/30 |

Ayrıca arayüzde yaklaşık 130 mesajlık sohbet yapıldı. Takip sorularındaki ve saatli sorulardaki
hatalar burada görüldü, çünkü yukarıdaki setlerde her soru tek başına soruluyor.

## 6. Aktarmalı yollar

`transfers.py`, tek aktarmayla en erken varış saatini uygulamanın SQL sorgusunu kullanmadan, ham
GTFS dosyalarındaki bütün seferleri deneyerek hesaplar ve uygulamanın bulduğuyla karşılaştırır.
Rastgele seçilen 14 semt çiftinin 14'ünde sonuç aynı çıktı (3'ünde ikisi de yol bulamadı).

## Yeniden çalıştırma

Veritabanı ve Ollama açıkken `backend` klasöründe:

    uv run python -m evals.run 200 qwen3:1.7b qwen2.5:3b llama3.2:3b+orneksiz
    uv run python -m evals.pipeline questions_300.json 5
    uv run python -m evals.everyday gunluk_dil_son.json
    uv run python -m evals.areas 40 2026
    uv run python -m evals.core core_son2.json
    uv run python -m evals.transfers ../data 14 2027
