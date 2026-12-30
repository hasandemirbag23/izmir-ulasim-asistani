# Model karşılaştırması

30 Aralık 2026, MacBook (Apple M2, 16 GB bellek), Ollama 0.40.26, Metal ile ekran kartında.
Modeller Ollama'nın varsayılan sıkıştırılmış sürümleridir; sıcaklık 0, düşünme modu kapalı.

`questions.json` içindeki 25 "gelistirme" sorusuna bakılarak talimatlar düzeltildi. Aşağıdaki
sonuçlar, talimatlar dondurulduktan sonra sorulan 30 "sinav" sorusuna aittir.

| Model | Fonksiyon | Fonksiyon + parametre | Uygulamada | Medyan süre |
|---|---|---|---|---|
| **qwen3:1.7b** | 25/30 | 24/30 | **28/30** | **0,64 sn** |
| qwen2.5:3b | 24/30 | 22/30 | 23/30 | 1,87 sn |
| llama3.2:3b (örneksiz) | 25/30 | 21/30 | 21/30 | 0,88 sn |

- **Uygulamada:** Model kapsam dışı bir soruda fonksiyon çağırmazsa uygulama onun yazdığı metni
  göstermez, bilmediğini söyler. Bu yüzden o sorular uygulamada doğru sonuçlanır.
- Süre yalnızca fonksiyon seçme adımıdır.
- Her model geliştirme sorularında en iyi sonucu veren biçimle sınandı. Llama örnek çağrılarla
  Türkçe adları bozduğu için (Üçyol yerine "Threeyol") örneksiz çalıştırıldı.
- Örnekler düz yazı olarak verildiğinde qwen3 çağrı yapmak yerine yazıyı taklit etti (5/25);
  aynı örnekler gerçek fonksiyon çağrısı olarak verilince 22/25'e çıktı.
- 30 soru küçük bir örneklemdir; bir iki soruluk farklar anlamlı sayılmamalıdır.

Yeniden çalıştırmak için `backend` klasöründe:

    uv run python -m evals.run sinav qwen3:1.7b qwen2.5:3b llama3.2:3b+orneksiz
