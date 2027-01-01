# İzmir toplu taşıma asistanı

**Tanıtım videosu:** [Videoyu izle (19 dakika)](https://drive.google.com/file/d/1XI64SzxQNgx18OaVViBIKDXugpC6z8bC/view?usp=sharing)

İzmir'in otobüs, metro ve tramvay tarifelerinde durak ve hat aranabilen, Türkçe soru sorulabilen
bir web uygulaması. Dil modeli tamamen bilgisayarda çalışır; ücretli ya da uzak bir yapay zekâ
servisi kullanılmaz.

Temel kural: **model soruyu anlar ve sonucu cümleye çevirir, cevabı PostgreSQL hesaplar.**

![Asistan bir durağın yaklaşan seferlerini gösteriyor](docs/asistan.jpg)

## Kurulum

Gerekenler: Docker (Compose 2.24.4 ya da üstü), Docker'a ayrılmış en az 6 GB bellek, ilk kurulumda
internet.

```bash
git clone https://github.com/hasandemirbag23/izmir-ulasim-asistani.git
cd izmir-ulasim-asistani
cp .env.example .env        # dosyayı açıp POSTGRES_PASSWORD değerini doldurun
docker compose up -d --build
```

Komut bittiğinde uygulama <http://localhost:3000>, API belgeleri <http://localhost:8010/docs>
adresindedir. Bu tek komut veritabanını kurar, repodaki GTFS verisini aktarır, dil modelini indirir
(1,4 GB) ve uygulamayı başlatır. Boş bir klasöre
yapılan kurulum denemesi, Ollama ve PostgreSQL imajları önceden inmişken 4 dakika sürdü; bunun
çoğu modelin indirilmesidir. İmajlar da ineceği için ilk kurulum bağlantı hızına göre daha uzun
sürebilir. Sonraki açılışlar 10 saniye kadardır.

Model açılıştan sonra arka planda belleğe yüklenir (denemede 44 saniye). Bu bitmeden sorulan ilk
soru geç cevaplanır; denemede kurulum biter bitmez sorulan soru 79 saniye sürdü. Durak ve hat arama
hemen kullanılabilir.

Durdurmak için `docker compose down`, veritabanı ve modelle birlikte silmek için
`docker compose down -v`.

### Mac'te hızlı mod

Docker, Mac'in ekran kartını kullanamaz ve model işlemcide çalışır. Modeli Docker dışındaki
Ollama'da çalıştırmak cevap süresini yarıdan aza indirir. Önce normal mod açıksa
`docker compose down` ile kapatın:

```bash
brew install ollama
OLLAMA_KEEP_ALIVE=-1 OLLAMA_NUM_PARALLEL=2 ollama serve   # açık kalmalı
ollama pull qwen3:1.7b                                     # başka bir terminalde
docker compose -f docker-compose.yml -f docker-compose.mac.yml up -d --build
```

### Ortam değişkenleri

| Ad | Açıklama |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Veritabanı bilgileri. Parola boş bırakılamaz. |
| `WEB_PORT` | Uygulamanın portu (3000) |
| `API_PORT` | API'nin portu (8010) |
| `DB_PORT` | PostgreSQL'in bilgisayardaki portu (5433) |
| `LLM_MODEL` | Ollama'daki model adı (`qwen3:1.7b`) |

Portlar yalnızca `127.0.0.1` üzerinden açılır.

### Veriyi yeniden aktarma

Aktarma ilk kurulumda kendiliğinden çalışır. İstendiğinde yeniden çalıştırılabilir:

```bash
docker compose run --rm veri-aktar                                    # veri değişmediyse atlar
docker compose run --rm veri-aktar python -m app.importer --indir     # güncel veriyi indirip aktarır
docker compose run --rm veri-aktar python -m app.importer --zorla     # aynı veriyi baştan aktarır
```

Yeni veri ayrı bir şemaya yüklenir ve iş bitince eskisinin yerine geçer. Aktarma yarıda kalırsa
eski veri çalışmaya devam eder.

## Mimari

```mermaid
flowchart LR
    T[Tarayıcı<br>React] --> N[nginx<br>web]
    N -->|/api| A[FastAPI<br>api]
    A -->|SQL| P[(PostgreSQL 17)]
    A -->|fonksiyon seçme<br>cümle yazma| O[Ollama<br>qwen3:1.7b]
    G[GTFS dosyaları] --> I[veri-aktar] --> P
```

| Parça | Seçim | Neden |
|---|---|---|
| API | Python, FastAPI | Cevabı parça parça gönderebiliyor, veri tiplerini doğruluyor ve API belgesini kendisi üretiyor |
| Veritabanı erişimi | psycopg, elle yazılmış SQL | Sorgular bu projenin asıl işi; index kullanımı ve sürelerin görülebilmesi için araya ORM konmadı |
| Dil modeli sunucusu | Ollama | Modeli bellekte hazır tutuyor, fonksiyon çağırmayı destekliyor, Docker'da ve Mac'te aynı API ile çalışıyor |
| Arayüz | React, TypeScript, Vite | Sohbet, harita ve sayfalar tek uygulamada; tipler API hatalarını derlemede yakalıyor |
| Harita | Leaflet, OpenStreetMap | Anahtar ya da üyelik gerektirmiyor |

### Bir sorunun izlediği yol

"Üçyol Metro durağından 15 dakika içinde hangi seferler geçecek?"

```mermaid
sequenceDiagram
    participant K as Kullanıcı
    participant A as API
    participant M as Dil modeli
    participant V as PostgreSQL
    K->>A: soru
    A->>V: soruda geçen durak ve hat adları
    V-->>A: "Üçyol Metro"
    A->>M: adları ayrılmış soru ve 8 fonksiyonun tanımı
    M-->>A: yaklasan_seferler(durak: "Üçyol Metro", dakika: 15)
    A->>V: durağı bul
    V-->>A: tek eşleşme, id 1216
    A->>V: bugün çalışan seferlerden 15 dakika içinde kalkanlar
    V-->>A: 16 sefer
    A-->>K: sonuç tablosu
    A->>M: sonucun özeti
    M-->>A: cümle, sözcük sözcük
    A->>A: saat, hat ve adları sonuçla karşılaştır
    A-->>K: denetlenmiş cümle
```

1. **Anlama.** Küçük model Türkçe ekleri adın içinde bırakabildiği için soru modele gitmeden önce
   adlar veritabanında aranır ve eklerinden ayrılır: "bornova metrodan" → "Bornova Metro
   durağından" (ortanca 3 ms). Hangi fonksiyonun hangi parametreyle çağrılacağını model seçer. Seçtiği
   fonksiyon sorudaki adlarla çalışamıyorsa (hat söylenmeden güzergâh gibi) uygun olanı kullanılır.
   GTFS verisi modele gönderilmez. Selamlaşma, "kaç durak var" ve "peki yarın" gibi kısa takip
   mesajları kurallarla yanıtlanır, model çağrılmaz.
2. **Eşleştirme.** Modelin yazdığı durak adı kullanıcının sözüyle ve veritabanıyla karşılaştırılır.
   "Balçova'dan Narlıdere'ye" gibi semt sorularında adı o sözle başlayan durakların hepsine bakılır.
   Birden fazla durak uyuyorsa asistan seçim yapmaz, hangisi olduğunu sorar. Süre ("bir buçuk saat")
   gün ve saat ("yarın sabah 8'de") da modelin çıkardığı değerle yetinilmeyip sorudan okunur.
3. **Hesaplama.** Cevap index'li SQL sorgularından gelir ve modelin cümlesi beklenmeden ekrana konur.
   "Nasıl giderim" sorularında önerilen yol haritada da çizilir: biniş, aktarma ve iniş durakları
   adlarıyla, her araç kendi renginde, yürünecek bölüm kesikli.
4. **Anlatma.** Model yalnızca bu sonucu cümleye çevirir.
5. **Denetim.** Cümledeki saatler, sayılar, hatlar ve adlar sonuçta yoksa ya da yanlış hatta
   bağlanmışsa cümle atılır, yerine koddan üretilen doğru cümle gösterilir.

Kapsam dışı sorularda (ücret, hava durumu, gecikme) model bir metin üretmiş olsa bile gösterilmez;
asistan bu bilginin veride olmadığını söyler. Her sorunun seçilen fonksiyonu, sorguları ve süreleri
`docker compose logs api` çıktısında ve ekrandaki "nasıl bulundu?" bölümünde görülür.

### Fonksiyonlar

| Fonksiyon | Ne zaman |
|---|---|
| `yaklasan_seferler(durak, dakika, hat)` | Duraktan önümüzdeki N dakikada ya da sorulan saatten sonra kalkanlar |
| `sonraki_seferler()` | "Peki ondan sonraki?" |
| `duraktan_gecen_hatlar(durak)` | Duraktan geçen hatlar |
| `hattin_ilk_son_seferi(hat, gun)` | Hattın ilk ve son seferi |
| `aktarmasiz_hatlar(baslangic, varis)` | İki yer arasındaki aktarmasız hatlar ve süresi; yoksa tek aktarmalı en erken varış |
| `hat_guzergahi(hat, durak)` | Hattın durakları, bir yerden geçip geçmediği |
| `eksik_bilgi()` | Ulaşım sorusu ama durak ya da hat söylenmemiş |
| `kapsam_disi(konu)` | Veride cevabı olmayan her şey |

Son iki fonksiyon, modelin emin olmadığında cevap uydurmak yerine seçebileceği bir çıkış olsun diye
vardır.

## Model seçimi

Üç açık ağırlıklı model aynı 200 Türkçe soruyla karşılaştırıldı:

| Model | Uygulamada doğru | Fonksiyon seçme süresi (ortanca) |
|---|---|---|
| **qwen3:1.7b** | **176/200** | **0,63 sn** |
| qwen2.5:3b | 158/200 | 1,93 sn |
| llama3.2:3b | 119/200 | 1,34 sn |

En küçük model hem en doğru hem en hızlı çıktığı için qwen3:1.7b kullanıldı. Talimatlar ve denetim
kodu geliştirildikten sonra, daha önce sorulmamış 300 yeni soruda asistanın tamamı **286 doğru
(%95,3)** verdi. Bu sorular kalıplardan üretildiği için gerçek konuşmadan daha düzenlidir. Günlük
dille yazılmış, geliştirmede hiç kullanılmamış 20 soruda sonuç **15/20** oldu; gerçek kullanıma
daha yakın olan sayı budur. Şartnamedeki dört soru tipi serbest dille ve daha önce sorulmamış
sorularla ölçüldüğünde sonuç önce 32/42 çıktı. Adlar modelden önce bulunmaya başlayınca iki yeni
sette ilk denemede 33/40 ve 26/30 oldu; görülen hatalar sonradan düzeltildi.

Son sürümde aynı 300 soru yeniden sorulduğunda sonuç 298/300 çıktı. Sorular artık görülmüş olduğu
için bu bir başarı ölçüsü değil, sonradan eklenenlerin eskiyi bozmadığının kontrolüdür.

Yöntem, soru setleri ve hatalar: [backend/evals/README.md](backend/evals/README.md).

## Veritabanı

Tablolar GTFS dosyalarını izler (`routes`, `trips`, `stop_times`...). İki ekleme vardır:

- **`stations`**: Yolun iki yanındaki aynı adlı duraklar GTFS'te ayrı kayıtlardır, kullanıcı ise tek
  durak olarak düşünür. Adı aynı olan ve birbirine 300 metreden yakın duraklar tek istasyonda
  toplanır; başka semtteki aynı adlı durak ayrı kalır.
- **`normalize_tr()`**: Türkçe harfleri, büyük/küçük harfi ve noktalamayı sadeleştirir. "ataturk"
  yazınca "Atatürk" böyle bulunur.

| Index | Hangi soru için |
|---|---|
| `stop_times (stop_id, departure_secs) INCLUDE (trip_id, stop_sequence)` | "Bu duraktan önümüzdeki N dakikada ne kalkar?" Önce durak, sonra saat aralığı daraltılır; gereken sütunlar index'te olduğu için tablo okunmayabilir |
| `stop_times (trip_id, stop_sequence)` | Bir seferin duraklarını sırayla okumak: hat sayfası, aktarmasız hat |
| `trips (route_id, direction, service_id, departure_secs)` | Hattın o günkü ilk ve son seferi |
| `stops (station_id)` | İstasyona bağlı duraklar |
| `stations` üzerinde `gin_trgm_ops` | Adın bir bölümüyle ya da yazım hatasıyla durak arama |

### Zaman

- O gün çalışan servisler `calendar` ve `calendar_dates` birlikte okunarak bulunur.
- Saatler servis gününün başından itibaren saniye olarak saklanır. `25:10` ertesi günün 01:10'udur;
  gece yarısından sonra bir önceki günün seferleri de aranır.
- Şimdiki zaman, bilgisayarın ayarından bağımsız olarak `Europe/Istanbul` saatine göre alınır.

### Veri boyutu

| Tablo | Satır |
|---|---|
| `stop_times` | 2.267.006 |
| `trips` | 68.322 |
| `stops` | 11.971 |
| `stations` | 6.390 |
| `routes` | 445 |

Veritabanı 256 MB'tır. Metin kimlikler yerine sayısal kimlikler kullanılır, veri `COPY` ile yüklenir
ve index'ler yüklemeden sonra kurulur.

## Süreler

MacBook, Apple M2, 16 GB bellek. Docker'a 4 işlemci çekirdeği ve 6 GB bellek ayrıldı;
model bunun 4,9 GB'ını kullanır. Hızlı modda
model Mac'in ekran kartında, normal modda işlemcide çalışır.

| Soru | Mod | Fonksiyon seçme | SQL | Tablo ekranda | Cevap tamam |
|---|---|---|---|---|---|
| Üçyol Metro durağından 15 dakika içinde hangi seferler geçecek? | normal | 3,0 sn | 32 ms | 3,0 sn | 8,5 sn |
| | hızlı | 1,0 sn | 141 ms | 1,1 sn | 3,2 sn |
| Üçyol Metro durağından hangi hatlar geçiyor? | normal | 2,2 sn | 22 ms | 2,2 sn | 9,7 sn |
| | hızlı | 0,7 sn | 30 ms | 0,7 sn | 3,5 sn |
| 72 hattının bugünkü ilk ve son seferi ne zaman? | normal | 2,4 sn | 5 ms | 2,4 sn | 6,2 sn |
| | hızlı | 0,7 sn | 21 ms | 0,7 sn | 2,2 sn |
| Bornova Metro'dan Otogar'a aktarmasız giden hat var mı? | normal | 3,1 sn | 41 ms | 3,1 sn | 8,4 sn |
| | hızlı | 0,9 sn | 175 ms | 1,1 sn | 3,1 sn |
| Bilet kaç lira? (kapsam dışı) | normal | 2,0 sn | yok | yok | 2,0 sn |
| | hızlı | 0,6 sn | yok | yok | 0,7 sn |

Her soru model belleğe yüklendikten sonra bir kez soruldu. SQL sütunu sorudaki bütün sorguların
toplamıdır. Hızlı modda ölçümden önce veritabanı da yeniden başlatıldığı için veriler diskten okundu;
o satırlardaki SQL süreleri bu yüzden daha uzundur.

API isteklerinin süreleri (HTTP dahil, her tür için 40-60 istek):

| İstek | Ortanca | %95'i bundan kısa |
|---|---|---|
| Durak arama | 12 ms | 16 ms |
| Yaklaşan seferler, 1 saat | 5 ms | 18 ms |
| Hat sayfası | 4 ms | 6 ms |
| Durak bilgisi | 3 ms | 6 ms |
| Aktarmasız hat | 2 ms | 3 ms |

Sürenin neredeyse tamamı dil modelinde geçer. Bu yüzden model açılışta bir kez yüklenip bellekte
tutulur, talimatları önbellekte kalır, sonuç tablosu cümleden önce gösterilir ve cümle yazıldıkça
akar. Bellek dolduğunda model belirgin biçimde yavaşlar.

## Veri kaynağı

[İzmir Büyükşehir Belediyesi Açık Veri Portalı, Toplu Ulaşım GTFS Verileri](https://acikveri.bizizmir.com/dataset/toplu-ulasim-gtfs-verileri):
ESHOT, İzmir Metro ve İzmir Tramvay. Lisans [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.tr),
indirme tarihi 30 Aralık 2026. Portala ulaşılamadığında da kurulum yapılabilsin diye dosyalar
[`data/`](data) klasöründe tutulur.

## Geliştirme ve testler

Testler takvimi, gece yarısını aşan saatleri, sorguları, asistan akışını, cümle denetimini ve
arayüzün akan cevabı işlemesini kapsar. GitHub Actions her gönderimde lint, test ve derlemeyi
çalıştırır.

```bash
cd backend && uv run ruff check . && uv run pytest     # PGHOST tanımlı değilse veritabanı testleri atlanır
cd frontend && npm ci && npm run lint && npm test && npm run dev
```

Veritabanı testleri için `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD` ve `PGDATABASE` tanımlanır.
Testler kendi geçici veritabanını kurup siler, uygulamanın verisine dokunmaz.

## Bilinen eksikler

- **Saatler tarifeye göredir.** Canlı araç konumu ve gecikme bilgisi yoktur.
- **Resmî tatiller.** `calendar_dates` metro ve tramvay verisinde boştur, ESHOT verisinde hiç
  yoktur. Kod bu dosyayı destekler ve testleri vardır, ama 1 Ocak gibi günler veride sıradan bir
  gün olarak görünür.
- **Gece yarısı seferleri.** ESHOT gece yarısından hemen sonraki seferleri o günün başına yazıyor.
  Bu yüzden bazı hatlarda "ilk sefer" sabah değil 00:00 görünür (örneğin 72, İşçievleri yönü).
- **Yolculuk süresi tarifeden gelir.** Duraklar arası süre gün içindeki ortancadır, trafiği bilmez.
- **Yazım hatası.** Tek harflik yanlışlar ("bornva") düzeltilir. Daha bozuk yazımda ya da birden
  fazla ad uyuyorsa benzer duraklar önerilir.
- **Verinin süresi.** İndirilen ESHOT verisinde otobüs seferi bulunan son gün 7 Şubat 2027'dir.
  Sonrası için veri `--indir` ile yenilenmelidir. Ana sayfadaki uyarı, dosyadaki son tarih olan
  13 Şubat geçince çıkar.
- **Günlük dil.** Dolaylı sorularda ("Bavulla bineceğim, körüklü otobüs mü?") asistan bilmediğini
  söylemek yerine bazen durak sorar.
- **Semtler durak adından bulunur.** "Buca", adı "Buca" ile başlayan duraklar demektir; veride
  semt sınırı yoktur. Hat bulunamazsa bu durakların 500 metre çevresine de bakılır, semtin daha
  uzaktaki başka adlı durakları hesaba katılmaz.
- **En çok bir aktarma.** Aktarmasız hat varsa yalnızca onlar söylenir. Yoksa tek aktarmayla en
  erken varış aranır; aktarma için en çok 300 metre (kuş uçuşu) yürünür. İki aktarma aranmaz.
- **İZBAN ve vapur yoktur.** Kullanılan üç kaynakta yer almazlar.
- **Metro ve tramvay çizgisi.** Bu iki kaynakta güzergâh çizgisi (`shapes.txt`) yayımlanmıyor.
  Haritada otobüsler gerçek yolu izler, metro ve tramvayda duraklar düz çizgiyle birleştirilir.
- **Aynı adlı duraklar.** Adı ve hatları aynı olan bazı duraklar listede ayırt edilemez, yalnızca
  haritada ayrılır.
- **Harita zemini** internet ister. Diğer her şey kurulumdan sonra çevrimdışı çalışır.

## Daha fazla zamanım olsaydı

- İki ve daha fazla aktarmalı yolları da arardım.
- Gerçek kullanıcı soruları toplayıp ölçümü onlarla genişletirdim; kalıplardan üretilen sorular
  gerçek konuşmayı tam yansıtmıyor.
- Yeterli soru birikince küçük modeli fonksiyon seçme işine göre eğitmeyi (fine-tuning) denerdim.
  Bugün modelin hatalarının bir kısmını kod düzeltiyor.
- Aynı adlı durakları ilçe adıyla ayırırdım.
