# llm-test-kit

LLM cevaplarını tek komutla test eden, Türkçe'ye duyarlı bir araç. Soruları ve beklentileri bir dosyaya yazarsınız; araç modeli dener, kaç sorunun geçtiğini, doğruluğu, ortalama süreyi ve önceki sonuca göre değişimi gösterir.

- Ollama ile bilgisayarınızda ücretsiz çalışır; OpenAI biçimindeki sunuculara da bağlanır.
- Cevapta kaynak metinde olmayan sayıları yakalar.
- Model değişince hangi soruların bozulduğunu, hangilerinin düzeldiğini listeler.
- Tek dosyalık HTML rapor üretir.
- Kalite belirlenen sınırın altına inerse hata koduyla çıkar, böylece CI durur.

![Beş yerel modelin aynı sorulara verdiği cevaplar ve puanları](docs/sonuc.png)

*Beş yerel model, uydurma bir şirket metninden hazırlanan 7 soruda. Araç, qwen3:8b'nin hesap hatasını ve qwen2.5:7b'nin cevaplarına karışan Çince ve Rusça harfleri yakaladı.*

## Kurulum

Python 3.11 veya üstü gerekir. Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

Aşağıdaki komutlar Windows içindir. Linux ve macOS'ta `.\.venv\Scripts\llmtest` yerine `.venv/bin/llmtest` yazın.

## Kendi metninle dene

Ollama açıkken `baslat.bat` dosyasına çift tıklayın veya şunu yazın:

```powershell
.\.venv\Scripts\llmtest app
```

Tarayıcıda açılan sayfada:

1. Metninizi yapıştırın. Bir model metinden soru ve cevap önerir, ikinci bir model aynı soruları cevaplayarak denetler.
2. Soruları onaylayın, düzeltin veya kendi sorunuzu ekleyin.
3. Karşılaştırılacak modelleri seçip testi başlatın.

![Soruları onaylama adımı](docs/sorular.png)

*İkinci modelin farklı cevap verdiği üç soru işaretsiz geldi.*

Haksız yere kalan bir cevap görürseniz **Doğru say** düğmesi onu kabul eder ve modelleri yeniden çalıştırmadan puanları yeniler.

Üç tür soru hazırlanır: cevabı metinde yazanlar, hesap veya koşul gerektirenler ve cevabı metinde olmayanlar. Sonuncular modelin uydurup uydurmadığını ölçer. İki modelin anlaşamadığı sorular işaretsiz gelir ve kararı siz verirsiniz. Cevaba Çince veya Kiril gibi yabancı harfler karışırsa soru kalır. Metin bilgisayarınızdan çıkmaz. Testler `testlerim/`, sonuçlar `results/` altına kaydedilir ve ikisi de Git'e eklenmez.

## Komut satırı

[Ollama](https://ollama.com) açıkken örnek testi çalıştırın:

```powershell
.\.venv\Scripts\llmtest run examples/turkce.yaml --model qwen2.5:7b --html rapor.html
```

Başka bir modelle yeniden çalıştırınca sonuç, aynı testin son sonucuyla karşılaştırılır:

```powershell
.\.venv\Scripts\llmtest run examples/turkce.yaml --model qwen3:8b --html rapor.html
```

Sonuçlar `results/` altına JSON olarak kaydedilir. Kayıtlı iki sonucu da karşılaştırabilirsiniz:

```powershell
.\.venv\Scripts\llmtest compare eski.json yeni.json --html fark.html
```

## Örnek sonuç

26 soruluk örnek testte iki yerel model, RTX 4060 dizüstü ekran kartıyla (27 Aralık 2026, birer çalıştırma):

| Model | Geçen | Doğruluk |
|---|---|---|
| qwen2.5:7b | 20/26 | %76,9 |
| qwen3:8b | 25/26 | %96,2 |

5 soru düzeldi, bozulan olmadı. Test seti küçük olduğundan bu sonuç genel bir model sıralaması değildir.

## Test dosyası

```yaml
name: magaza-botu
system: Yalnız verilen metne göre cevapla.
cases:
  - id: iade-suresi
    category: iade
    context: Ürünler 21 gün içinde iade edilebilir.
    question: Kaç gün içinde iade edebilirim?
    expect:
      number: 21
      grounded_numbers: true
```

Bütün sorular aynı metni kullanıyorsa `context`, `system` gibi dosyanın başına bir kez yazılabilir.

Bir soru, `expect` altındaki bütün kontroller geçerse geçer.

| Kontrol | Ne arar |
|---|---|
| `contains` | Yazılan ifadelerin hepsi cevapta olmalı |
| `contains_any` | İfadelerden en az biri cevapta olmalı |
| `answer` | Cevaplardan biri, Türkçe ek farkı gözetmeden cevapta olmalı: `30 günde` için "30 gün" geçer, "30 ay" geçmez |
| `not_contains` | İfadelerin hiçbiri cevapta olmamalı |
| `equals` | Cevap, seçeneklerden biriyle aynı olmalı |
| `regex` | Cevap düzenli ifadeyle eşleşmeli |
| `number` | Sayı cevapta geçmeli; `1.250` ve `1250` aynı sayılır |
| `max_words` | Cevap en fazla bu kadar kelime olmalı |
| `json_keys` | Cevap JSON olmalı ve bu alanları içermeli |
| `grounded_numbers` | Cevaptaki her sayı metinde veya soruda geçmeli |
| `no_foreign_letters` | Metinde veya soruda geçmeyen Çince, Kiril, Arapça gibi harfler cevapta olmamalı |
| `judge` | İkinci bir model, cevabı yazdığınız ölçüte göre değerlendirir |

Metin aramaları büyük/küçük harfe ve İ, I, ı, i farkına takılmaz. İfade kelime başından aranır: `Ankara`, "Ankara'dadır" içinde bulunur; `kara` bulunmaz.

`judge` için hakem model verilmelidir:

```powershell
.\.venv\Scripts\llmtest run examples/hakem.yaml --model qwen2.5:7b --judge-model qwen3:8b
```

## Kalite sınırı ve CI

`--min-accuracy 0.8` doğruluk %80'in altındaysa, `--max-drop 0.05` doğruluk önceki sonuca göre 5 puandan fazla düştüyse komutu durdurur.

| Çıkış kodu | Anlamı |
|---|---|
| 0 | Başarılı |
| 1 | Kalite sınırı aşıldı |
| 2 | Test çalıştırılamadı veya bazı sorular değerlendirilemedi |

Soru eklemek, silmek veya beklentiyi değiştirmek değişim oranını etkilemez; yalnız iki sonuçta da aynı olan sorular karşılaştırılır.

GitHub Actions'ta model çalıştırmak yerine `--replay` ile kayıtlı cevaplar yeniden değerlendirilir. `baselines/onceki.json` ve `baselines/guncel.json` yukarıdaki iki sonucu içerir. Yeni bir modeli denediğinizde sonucunu `guncel.json`, eski `guncel.json` dosyasını `onceki.json` yapın. Test sorularını değiştirirseniz `guncel.json` dosyasını yeniden üretmeniz gerekir.

## Diğer sunucular

```powershell
$env:LLMTEST_API_KEY = "anahtarınız"
.\.venv\Scripts\llmtest run examples/turkce.yaml --provider openai --base-url https://sunucu/v1 --model model-adi
```

## Sınırlar

- Soruları hazırlayan veya denetleyen model aynı zamanda test ediliyorsa avantajlı olabilir. İki model aynı hatayı da yapabilir; önerileri, özellikle hesap sorularını, onaylamadan önce okuyun.
- Sayfada metin en fazla 30.000 karakter olabilir. Uzun metinler daha fazla ekran kartı belleği ister ve yavaşlar.
- `grounded_numbers` yalnız uydurma sayıları yakalar. Uydurma isim ve iddialar için `not_contains` veya `judge` gerekir.
- `number`, sayının cevapta geçmesine bakar; cevapta başka sayılar da varsa hangisinin sonuç olduğunu anlamaz.
- Hakem model de yanılabilir; kararları rapordan gözle kontrol edin.
- Sıcaklık 0'dır ve Ollama'da sabit tohum kullanılır, yine de sonuçlar donanıma ve sürüme göre değişebilir.

## Geliştirme

```powershell
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\ruff check .
```

Birim testleri gerçek model kullanmaz; yerel bir sahte sunucuyla çalışır.
