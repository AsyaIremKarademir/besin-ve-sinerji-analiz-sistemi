# Kişiselleştirilmiş Besin ve Sinerji Analiz Sistemi

Kullanıcının gün içinde yediklerini günlük dille yazmasıyla öğünün besin değerlerini hesaplayan, kişisel profile göre günlük hedeflerle karşılaştıran ve besinler arasındaki emilim etkileşimlerini kaynaklarıyla açıklayan bir web uygulaması.

Örnek kullanım: "sabah kahvaltıda bir haşlanmış patates, bir simit, bir bardak çay ve 4-5 zeytin yedim" yazıldığında sistem gıdaları ve porsiyonları tanır, enerji ve 19 besin ögesini hesaplar, eksik kalanlar için profile uygun gıda önerir.

![Öğün analizi](docs/images/sohbet.png)

## Özellikler

- **Günlük dille öğün girişi:** Gemini tabanlı sohbet asistanı yazılan cümleden gıdaları ve miktarları çıkarır. API anahtarı yoksa ya da servise ulaşılamazsa kural tabanlı ayrıştırıcı devreye girer.
- **Veri tabanına dayalı hesaplama:** Bütün sayısal değerler yerel veri tabanından gelir. Dil modeli yalnızca metni yorumlar ve sonucu anlatır, besin değeri üretmez.
- **Kişisel hedefler:** Yaş, cinsiyet, boy, kilo, aktivite düzeyi, gebelik/emzirme durumu ve hedefe göre enerji ihtiyacı (Mifflin-St Jeor) ve günlük referans değerler belirlenir.
- **Besin etkileşimleri:** Demir, çinko, kalsiyum, B12, folat, K vitamini, sodyum ve D vitamini gibi besinler için 20 etkileşim kuralı uygulanır. Her açıklama, dayandığı kaynağa numarayla bağlanır.
- **Alerji, intolerans ve beslenme biçimi kontrolü:** Öğündeki uygun olmayan gıdalar için uyarı verilir. Öneriler bu kısıtlara uymayan gıdaları içermez.
- **Bugün sayfası:** Gün içindeki öğünlerin toplamı günlük hedeflerle karşılaştırılır ve en çok eksik kalan besin ögeleri için porsiyonlu gıda önerileri sunulur.
- **Geçmiş ve veri kontrolü:** Analizlerin kaydedilmesi kullanıcı iznine bağlıdır. Kayıtlı veriler JSON olarak dışa aktarılabilir veya silinebilir.
- **Sistem performansı:** Öğün ayrıştırma doğruluğu, elle etiketlenmiş bir test setiyle ölçülür ve uygulama içinde gösterilir.

## Ekran görüntüleri

**Öğündeki besin ögeleri ve gıdalara göre dağılımı**

![Besin ögeleri](docs/images/besin-ogeleri.png)

**Besin etkileşimleri ve sonraki öğünler için öneriler**

![Etkileşimler ve öneriler](docs/images/oneriler.png)

**Gıda bazında besin ögeleri tablosu**

![Besin ögeleri tablosu](docs/images/besin-tablosu.png)

**Bugün sayfası**

![Bugün sayfası](docs/images/bugun.png)

**Profil sayfası**

![Profil sayfası](docs/images/profil.png)

**Sistem performansı**

![Sistem performansı](docs/images/performans.png)

## Veri kaynakları

| Veri | Kaynak |
|---|---|
| Gıda besin değerleri (314 gıda) | USDA FoodData Central, SR Legacy |
| Türk gıdaları (67 gıda) | TürKomp Ulusal Gıda Kompozisyon Veri Tabanı |
| Türk yemekleri (74 tarif) | Malzemelerin besin değerlerinden hesaplanır, tahmini olarak işaretlenir |
| Günlük referans değerler | Health Canada Dietary Reference Intakes tabloları |
| Enerji ihtiyacı | Mifflin-St Jeor denklemi |
| Etkileşim kuralları | NIH Office of Dietary Supplements bilgi sayfaları ve hakemli makaleler |

Toplam 455 gıda, 19 besin ögesi, 20 etkileşim kuralı ve 17 kaynak bulunur. Bir gıdada eksik olan değer tahminle doldurulmaz, eksik olarak gösterilir.

## Kurulum

Proje Python 3.13 ile geliştirilip test edildi.

```bash
git clone https://github.com/AsyaIremKarademir/besin-ve-sinerji-analiz-sistemi.git
cd besin-ve-sinerji-analiz-sistemi
pip install -r requirements.txt
```

`.env.example` dosyasını `.env` adıyla kopyalayıp Gemini API anahtarını yaz:

```
GEMINI_API_KEY=anahtarın
```

Anahtar [Google AI Studio](https://aistudio.google.com/apikey) üzerinden alınabilir. Anahtar girilmezse uygulama kural tabanlı ayrıştırıcıyla çalışır.

## Çalıştırma

```bash
streamlit run app/streamlit_app.py
```

Uygulama `http://localhost:8501` adresinde açılır. Veri tabanı ilk açılışta `data/seed/` altındaki dosyalardan otomatik olarak oluşturulur. Veri tabanını sıfırdan kurmak için:

```bash
python scripts/seed_database.py --reset
```

## Testler ve değerlendirme

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Uçtan uca senaryo testleri `tests/test_scenarios.py` dosyasındadır:

| Senaryo | Girdi | Beklenen davranış |
|---|---|---|
| A. Demir ve C vitamini | Mercimek çorbası, ekmek ve portakal | Destekleyici etkileşim açıklanır |
| B. Çay | Mercimek çorbasıyla birlikte çay | Demir emiliminin azalabileceği temkinli dille anlatılır, tanı konmaz |
| C. Vejetaryen profil | Nohut, bulgur ve cacık | Vejetaryen beslenmeye özel notlar ve fitat bağlamı verilir, eksiklik varsayılmaz |
| D. Belirsiz porsiyon | "Bir tabak yemek yedim" | Ek bilgi istenir, gram uydurulmaz |
| E. Alerji | Fındık alerjisi olan profilde aşure | Sert kabuklu yemiş içerebileceği belirtilir, güvenlik notu gösterilir |

Öğün ayrıştırma değerlendirmesi 55 etiketli öğün cümlesiyle yapılır:

```bash
python scripts/evaluate.py --yontem kural
```

Kural tabanlı ayrıştırıcının sonuçları:

| Gıda tanıma (F1) | Porsiyon doğruluğu (±%10) | Enerji hatası (MAPE) | Tam doğru öğün |
|---|---|---|---|
| %98,0 | %94,7 | %3,9 | %92,7 |

Ayrıntılı sonuçlar [docs/degerlendirme.md](docs/degerlendirme.md) dosyasındadır.

## Proje yapısı

```
app/                  Streamlit arayüzü
besin_sinerji/
  assistant/          Gemini sohbet asistanı ve araç tanımları
  data/               SQLite şeması, veri erişimi, seed yükleme
  nutrition/          Besin hesaplama, hedeflerle karşılaştırma, günlük öneriler
  profile/            Profil doğrulama ve enerji ihtiyacı
  rules/              Etkileşim kuralları, alerji ve beslenme biçimi kontrolleri
  text/               Metin normalleştirme, gıda eşleştirme, porsiyon çıkarma
  response/           Türkçe yanıt üretimi
  service.py          Arayüzün kullandığı servis katmanı
data/seed/            Gıda, tarif, referans, kural ve kaynak verileri
data/eval/            Etiketli değerlendirme seti
scripts/              Veri tabanı kurulumu, veri çekme ve değerlendirme betikleri
tests/                Birim ve senaryo testleri
```

## Kullanılan teknolojiler

Python, SQLite, Streamlit, Google Gemini (google-genai), pytest

## Uyarı

Bu uygulama genel beslenme bilgisi verir, tanı veya tedavi önerisi değildir. Sağlık durumunla ilgili kararlar için hekimine veya diyetisyenine danış.
