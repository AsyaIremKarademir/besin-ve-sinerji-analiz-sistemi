# Öğün Ayrıştırma Değerlendirmesi

- **Vaka sayısı:** 55
- **Porsiyon toleransı:** ±%10
- **Gemini modeli:** gemini-3.5-flash-lite,gemini-3.6-flash
- **Gemini tahmin tarihi:** 2026-12-15

## Genel sonuçlar

| Yöntem | Vaka | Kesinlik | Duyarlılık | F1 | Porsiyon doğruluğu (±%10) | Porsiyon MAE | Enerji MAPE | Tam doğru vaka |
|---|---|---|---|---|---|---|---|---|
| Kural tabanlı | 55 | %98,7 | %98,7 | %98,7 | %98,7 | 0,0 g | %1,9 | %96,4 |
| Gemini | 55 | %100,0 | %100,0 | %100,0 | %90,8 | 6,3 g | %10,0 | %89,1 |

## Kategori bazında

| Kategori | Vaka | Kural tabanlı F1 | Kural tabanlı tam doğru | Gemini F1 | Gemini tam doğru |
|---|---|---|---|---|---|
| basit | 10 | %100,0 | %100,0 | %100,0 | %90,0 |
| çoklu | 8 | %100,0 | %100,0 | %100,0 | %87,5 |
| çekim eki | 6 | %100,0 | %100,0 | %100,0 | %100,0 |
| yazım hatası | 6 | %92,3 | %83,3 | %100,0 | %100,0 |
| sayı ifadesi | 7 | %100,0 | %100,0 | %100,0 | %85,7 |
| gram/ml | 5 | %100,0 | %100,0 | %100,0 | %100,0 |
| günlük dil | 8 | %96,0 | %87,5 | %100,0 | %62,5 |
| veri tabanında yok | 5 | %100,0 | %100,0 | %100,0 | %100,0 |

## Hatalı vakalar: Kural tabanlı (2)

| Vaka | Metin | Beklenen | Tahmin |
|---|---|---|---|
| yazim-06 | 1 simid yedim | simit (110,0 g) | — |
| gunluk-03 | iş çıkışı 1 dürüm tavuk yedim | tavuk dürüm (280,0 g) | tavuk dürüm (280,0 g), tavuk göğsü (–) |

## Hatalı vakalar: Gemini (6)

| Vaka | Metin | Beklenen | Tahmin |
|---|---|---|---|
| basit-10 | 1 porsiyon mantı | mantı (170,0 g) | mantı (300,0 g) |
| coklu-05 | 1 kaşarlı tost ve 1 bardak ayran | kaşarlı tost (105,0 g), ayran (200,0 g) | kaşarlı tost (–), ayran (–) |
| sayi-02 | bir buçuk porsiyon mantı | mantı (255,0 g) | mantı (450,0 g) |
| gunluk-02 | akşam yemeğinde annemin yaptığı 1 tabak mantıdan yedim | mantı (170,0 g) | mantı (300,0 g) |
| gunluk-03 | iş çıkışı 1 dürüm tavuk yedim | tavuk dürüm (280,0 g) | tavuk dürüm (–) |
| gunluk-05 | kahvaltıda 1 tava sucuklu yumurta yaptım | sucuklu yumurta (260,0 g) | sucuklu yumurta (–) |
