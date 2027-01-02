<p align="center">
  <img src="app/logo.svg" alt="Besin ve Sinerji logosu" width="110">
</p>

<h1 align="center">Kişiselleştirilmiş Besin ve Sinerji Analiz Sistemi</h1>

<p align="center">
  Ne yediğini günlük dille yaz; besin değerini, sana uyup uymadığını ve tabağındaki besinlerin birbirini nasıl etkilediğini kaynaklarıyla gör.
</p>

<p align="center">
  Web uygulaması ve Android uygulaması · Bitirme projesi · Asya İrem Karademir
</p>

![Web uygulamasının açılış ekranı](docs/images/web/acilis.png)

## İçindekiler

- [Projenin amacı](#projenin-amacı)
- [Neler yapabiliyor](#neler-yapabiliyor)
- [Web uygulaması](#web-uygulaması)
- [Android uygulaması](#android-uygulaması)
- [Sistem nasıl çalışıyor](#sistem-nasıl-çalışıyor)
- [Veri kaynakları](#veri-kaynakları)
- [Değerlendirme sonuçları](#değerlendirme-sonuçları)
- [Kurulum ve çalıştırma](#kurulum-ve-çalıştırma)
- [Testler](#testler)
- [Proje yapısı](#proje-yapısı)
- [Gizlilik](#gizlilik)
- [Sınırlılıklar](#sınırlılıklar)

## Projenin amacı

Kalori sayan uygulamaların çoğu bir öğünü gıdaların toplamı olarak görür. Oysa aynı tabaktaki besinler birbirini etkiler: çaydaki polifenoller mercimekteki demirin emilimini azaltırken, portakaldaki C vitamini aynı demirin emilimini artırır.

Bu proje üç soruya birlikte yanıt verir:

1. **Ne yedim?** Serbest metinle yazılan öğündeki gıdalar ve miktarlar bulunur, enerji ve besin ögeleri hesaplanır.
2. **Birlikte ne yapıyorlar?** Besinler arasındaki destekleyici ve azaltıcı etkileşimler, dayandıkları kaynaklarla açıklanır.
3. **Bana uygun mu?** Sonuçlar yaşa, vücut ölçülerine, hedefe, alerjilere, hastalıklara ve kullanılan ilaçlara göre yorumlanır.

Liste içinden gıda aramak ya da gram girmek gerekmez. Şöyle yazmak yeterlidir:

> Öğlen 1 kase mercimek çorbası, 1 dilim tam buğday ekmeği ve 1 bardak çay içtim.

## Neler yapabiliyor

| Özellik | Açıklama |
|---|---|
| Günlük dille öğün girişi | Türkçe cümledeki gıdalar, porsiyonlar ve öğün zamanı bulunur. Çekim ekleri, yazım hataları ve "yarım", "4-5 tane" gibi ifadeler anlaşılır. |
| Besin hesabı | Enerjiyle birlikte 19 değer hesaplanır ve kişinin günlük hedefiyle karşılaştırılır. |
| Besin etkileşimleri | 20 kural; demir, çinko, kalsiyum, B12, folat, K vitamini ve D vitamini gibi besinlerin birbirine etkisini kanıt düzeyi ve kaynağıyla anlatır. |
| Kişiye özel uyarılar | 24 hastalık, 3 ilaç ve gebelik için tanımlı kurallarla alerji, intolerans ve beslenme biçimi kontrol edilir. |
| Etiket kontrolü | Paketli ürünün içindekiler listesi yazılarak ya da fotoğrafla eklenir. Her içeriğin ne olduğu ve profile uyup uymadığı gösterilir. |
| Günlük öneriler | Gün içinde en çok eksik kalan besin ögeleri için, profile uygun gıdalar porsiyonuyla önerilir. |
| Haftalık rapor | Haftanın öğünleri ve besin ögeleri tek sayfada toplanır, PDF veya CSV olarak alınır. |
| Hedefe göre enerji | Kilo verme, koruma ve alma hedefleri günlük enerji aralığını değiştirir. |
| Besin bilgileri | Açılış ekranında, kaynağı belirtilmiş 100 kısa bilgi döner. |
| Veri kontrolü | Öğün geçmişi JSON olarak dışa aktarılabilir veya silinebilir. |

## Web uygulaması

### Öğün analizi

Öğün sohbet kutusuna yazılır. Asistan sonucu doğal bir dille anlatır; günün öğünleri ve toplam besin değerleri yan panellerde güncellenir. Ardından "bir dilim daha ekmek yedim" gibi eklemeler yapılabilir veya soru sorulabilir.

![Öğün sohbeti, günün öğünleri ve besin değerleri](docs/images/web/sohbet.png)

Bu örnekte kokoreç veri tabanında yoktur. Sistem bunu açıkça belirtir, yapay zekâdan aldığı yaklaşık değerleri ayrı bir not olarak verir ve günlük toplama katmaz.

Yanıtın altındaki öğün kartı her gıdanın katkısını, öne çıkan besin ögelerini ve tabaktaki eşleşmeleri gösterir. Aşağıdaki kart demir eksikliği anemisi olan bir profile aittir; bu yüzden yemekle birlikte içilen çay için ayrıca uyarı çıkmıştır.

<p align="center">
  <img src="docs/images/web/ogun-karti.png" alt="Öğün kartı, kişiye özel uyarı ve besin etkileşimleri" width="480">
</p>

### Etiket kontrolü

İçindekiler listesindeki her madde, 1101 içerik ve katkı maddesinden oluşan sözlükle eşleştirilir. Sonuç "Uygun değil", "Dikkat" gibi başlıklara ayrılır ve her uyarının nedeni yazılır. Örnekteki ürün, profilde sert kabuklu yemiş alerjisi bulunduğu için uygun görülmemiştir.

![Etiket kontrolü sonucu](docs/images/web/etiket.png)

### Bugün

Günün toplamı enerji ihtiyacıyla karşılaştırılır. En çok eksik kalan besin ögeleri için hangi gıdanın, hangi porsiyonda ne kadar katkı vereceği gösterilir.

![Bugün sayfası ve gıda önerileri](docs/images/web/bugun.png)

### Haftalık rapor

![Haftalık rapor](docs/images/web/hafta.png)

### Profil

![Profil ve enerji ihtiyacı](docs/images/web/profil.png)

## Android uygulaması

Android uygulaması web sürümündeki öğün, etiket, günlük, haftalık, geçmiş ve profil özelliklerini telefona taşır. APK olarak kurulur ve bilgisayara ya da ayrı bir sunucuya bağlanmadan çalışır. Gıda veri tabanı uygulamanın içindedir, hesaplamalar telefonda yapılır ve kayıtlar telefonda kalır.

**Öğün analizi, öğün kartı, günlük toplam ve haftalık rapor**

![Android uygulamasında öğün ve takip ekranları](docs/images/mobil/ogun-ve-takip.png)

**Etiket tarama, etiket sonucu, geçmiş ve profil**

![Android uygulamasında etiket, geçmiş ve profil ekranları](docs/images/mobil/etiket-ve-profil.png)

Öğün hesaplama ve yazılan etiketi kontrol etme internetsiz de çalışır. Yapay zekâyla sohbet, etiket fotoğrafı okuma ve bilinmeyen içerikleri açıklama için internet ve kullanıcının kendi Gemini anahtarı gerekir.

### Telefona kurulum

1. APK dosyasını Android telefona indirip aç.
2. Telefon sorarsa bu kaynaktan uygulama yüklemeye izin ver.
3. Uygulamayı açıp profilini oluştur.
4. Yapay zekâ özelliklerini kullanmak istersen Gemini anahtarını uygulama içinden ekle.

## Sistem nasıl çalışıyor

```mermaid
flowchart TD
    A[Kullanıcının yazdığı öğün] --> B{Gemini kullanılabiliyor mu?}
    B -- Evet --> C[Gemini gıdaları ve miktarları belirler]
    B -- Hayır --> D[Kural tabanlı Türkçe ayrıştırıcı]
    C --> E[Veri tabanında gıda eşleştirme]
    D --> E
    E --> F[Besin değeri hesabı]
    F --> G[Etkileşim kuralları]
    F --> H[Alerji, hastalık ve ilaç kontrolü]
    F --> I[Günlük hedeflerle karşılaştırma]
    G --> J[Kaynaklı yanıt ve öğün kartı]
    H --> J
    I --> J
```

**Dil modeli hesap yapmaz.** Gemini cümleyi yorumlar ve sonucu anlatır. Gramdan besin değerine geçiş, günlük toplamlar, etkileşimler ve sağlık uyarıları veri tabanı ve kurallarla üretilir. Böylece sonuçlar izlenebilir ve test edilebilir kalır.

**Tek istisna veri tabanında olmayan yiyeceklerdir.** Bunlar için Gemini yaklaşık bir değer verir. Bu değer yaklaşık olduğu belirtilerek gösterilir; günlük toplama, geçmişe ve haftalık rapora eklenmez, alerji ve sağlık kontrolünden geçmez.

**Yapay zekâ olmadan da çalışır.** Anahtar girilmemişse veya servise ulaşılamıyorsa kural tabanlı ayrıştırıcı devreye girer.

**Enerji ihtiyacı** Mifflin-St Jeor denklemi ve fiziksel aktivite düzeyiyle hesaplanır. Kilo verme hedefinde ihtiyaçtan günde en çok 500 kcal düşülür ve alt sınırın altına inilmez; kilo alma hedefinde 300-500 kcal eklenir. Gebelik ve emzirmede bu ayarlamalar yapılmaz.

### Kullanılan teknolojiler

| Katman | Teknoloji |
|---|---|
| Çekirdek ve web | Python, SQLite, Streamlit |
| Android | React Native, Expo, TypeScript, expo-sqlite |
| Yapay zekâ | Google Gemini, araç çağırma (function calling) |
| Rapor | ReportLab |
| Test | pytest |

## Veri kaynakları

| Veri | Miktar | Kaynak |
|---|---|---|
| Temel gıdalar | 343 | USDA FoodData Central, SR Legacy |
| Türk gıdaları | 67 | TürKomp Ulusal Gıda Kompozisyon Veri Tabanı |
| Türk yemekleri | 238 | Malzemelerinin besin değerlerinden hesaplanır ve tahmini olarak işaretlenir |
| Günlük referans değerler | | Health Canada Dietary Reference Intakes |
| Etkileşim kuralları | 20 | NIH Office of Dietary Supplements ve hakemli makaleler |
| Hastalık, ilaç ve gebelik kuralları | 69 | NIDDK, NHLBI, MedlinePlus, NHS ve benzeri sağlık kurumları |
| Etiket içerikleri ve katkı maddeleri | 1101 | Türk Gıda Kodeksi ve Open Food Facts |

Toplamda 648 gıda ve 55 kaynak bulunur. Bir gıdanın eksik olan besin değeri uydurulmaz, eksik olarak gösterilir.

## Değerlendirme sonuçları

Sistem, doğru gıdası ve miktarı elle etiketlenmiş 55 öğün cümlesiyle ölçüldü. Sette basit cümlelerin yanında yazım hataları, çekim ekleri, sayı ifadeleri, günlük konuşma dili ve veri tabanında bulunmayan yiyecekler de vardır.

| Ölçüt | Kural tabanlı | Gemini |
|---|---|---|
| Gıda tanıma (F1) | %98,7 | %100 |
| Porsiyon doğruluğu (±%10) | %98,7 | %90,8 |
| Tam doğru öğün | %96,4 | %89,1 |
| Ortalama enerji hatası (MAPE) | %1,9 | %10,0 |

Gemini gıdaları tanımada, kural tabanlı ayrıştırıcı ise porsiyonlarda daha başarılıdır. Kural tabanlı yöntem bu cümle türleri gözetilerek geliştirildiği için, hiç görülmemiş cümlelerdeki başarısı daha düşük olabilir. Gemini tahminleri 15 Aralık 2026 tarihinde toplandı.

![Sistem performansı sayfası](docs/images/web/performans.png)

Kategori bazındaki sonuçlar [değerlendirme raporunda](docs/degerlendirme.md) yer alır.

## Kurulum ve çalıştırma

### Web uygulaması

Proje Python 3.13 ile geliştirildi.

```bash
git clone https://github.com/AsyaIremKarademir/besin-ve-sinerji-analiz-sistemi.git
cd besin-ve-sinerji-analiz-sistemi
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

Uygulama `http://localhost:8501` adresinde açılır. Veri tabanı ilk açılışta otomatik oluşturulur.

Yapay zekâ özellikleri için `.env.example` dosyasını `.env` adıyla kopyala ve [Google AI Studio](https://aistudio.google.com/apikey) üzerinden aldığın anahtarı ekle:

```
GEMINI_API_KEY=anahtarın
```

### Android uygulamasını geliştirme

```bash
cd mobil
npm install
npx expo start
```

Ekrandaki kod telefondaki Expo Go ile okutulur. Yeni bir APK oluşturmak için Expo hesabıyla şu komut kullanılır:

```bash
npx eas-cli@latest build -p android --profile apk
```

### Yardımcı komutlar

| Komut | İşlevi |
|---|---|
| `python scripts/seed_database.py --reset` | Web veri tabanını sıfırdan kurar; kayıtlı profil ve öğünler silinir |
| `python scripts/build_mobile_catalog.py` | Android uygulamasının gıda veri tabanını günceller |
| `python scripts/evaluate.py --yontem kural` | Kural tabanlı ayrıştırıcıyı yeniden ölçer |

## Testler

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Projede 1549 otomatik test vardır. Hesaplama, metin ayrıştırma, kurallar, etiket kontrolü ve arayüzün yanında, Android uygulamasının Python sürümüyle aynı sonucu verdiği de denetlenir. Uçtan uca senaryolar:

| Senaryo | Girdi | Beklenen davranış |
|---|---|---|
| Demir ve C vitamini | Mercimek çorbası, ekmek ve portakal | Destekleyici etkileşim açıklanır |
| Demir ve çay | Mercimek çorbasıyla birlikte çay | Demir emiliminin azalabileceği söylenir, tanı konmaz |
| Vejetaryen profil | Nohut, bulgur ve cacık | Beslenme biçimine özel not verilir, eksiklik varsayılmaz |
| Belirsiz porsiyon | "Bir tabak yemek yedim" | Ek bilgi istenir, gram uydurulmaz |
| Alerji | Fındık alerjisi olan profilde aşure | Sert kabuklu yemiş içerebileceği belirtilir |

## Proje yapısı

```
app/                  Streamlit web arayüzü
besin_sinerji/        Python çekirdeği
  assistant/          Gemini asistanı, etiket okuma ve açıklama
  data/               SQLite şeması ve veri erişimi
  nutrition/          Besin hesabı, hedefler ve öneriler
  profile/            Profil doğrulama ve enerji ihtiyacı
  rules/              Etkileşim, sağlık ve etiket kuralları
  text/               Türkçe metin ayrıştırma ve gıda eşleştirme
  response/           Yanıt ve öğün kartı üretimi
  api/                Mobil sonuçların karşılaştırıldığı API
mobil/                Android uygulaması (Expo)
  src/app/            Ekranlar
  src/core/           Telefonda çalışan hesaplama ve kurallar
data/seed/            Gıda, tarif, kural ve kaynak verileri
data/eval/            Etiketli değerlendirme seti
scripts/              Veri hazırlama ve değerlendirme betikleri
tests/                Otomatik testler
docs/                 Değerlendirme raporu ve ekran görüntüleri
```

## Gizlilik

- Profil ve öğün kayıtları, webde uygulamanın çalıştığı bilgisayarda, Android'de telefonda saklanır.
- Öğünler otomatik kaydedilir. Sohbet temizlendiğinde o sohbetin öğünleri de silinir; geçmiş ayrıca silinebilir veya dışa aktarılabilir.
- Yapay zekâ açıkken yazılan mesajlar ve analiz sonuçları, etiket okumada ise fotoğraf Google Gemini'ye gönderilir.
- Android uygulaması profildeki hastalık ve alerji bilgisini Gemini'ye göndermez. Kullanıcının anahtarı telefonda şifreli saklanır.

## Sınırlılıklar

- Porsiyonlar ev ölçülerinden tahmin edilir; gerçek miktar tabaktan tabağa değişir.
- Yemeklerin değerleri standart tariflere dayanır, evdeki tarif farklı olabilir.
- Etiket kontrolünde uyarı çıkmaması ürünün kesin güvenli olduğu anlamına gelmez. Alerjisi olanlar paketteki uyarıları ayrıca okumalıdır.

**Bu uygulama genel beslenme bilgisi verir; tanı veya tedavi önerisi değildir. Sağlık durumunla ilgili kararlar için hekimine veya diyetisyenine danış.**

Ekran görüntülerindeki profil örnek amaçlı oluşturulmuştur.
