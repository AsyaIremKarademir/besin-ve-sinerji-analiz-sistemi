# Öğün Ayrıştırma Değerlendirmesi

- **Vaka sayısı:** 55
- **Porsiyon toleransı:** ±%10
- **Gemini modeli:** gemini-3.5-flash-lite,gemini-3.6-flash
- **Gemini tahmin tarihi:** 2026-12-15

## Genel sonuçlar

| Yöntem | Vaka | Kesinlik | Duyarlılık | F1 | Porsiyon doğruluğu (±%10) | Porsiyon MAE | Enerji MAPE | Tam doğru vaka |
|---|---|---|---|---|---|---|---|---|
| Kural tabanlı | 55 | %98,7 | %97,4 | %98,0 | %94,7 | 1,4 g | %3,9 | %92,7 |
| Gemini | 55 | %100,0 | %100,0 | %100,0 | %94,7 | 0,0 g | %5,7 | %94,5 |

## Kategori bazında

| Kategori | Vaka | Kural tabanlı F1 | Kural tabanlı tam doğru | Gemini F1 | Gemini tam doğru |
|---|---|---|---|---|---|
| basit | 10 | %100,0 | %100,0 | %100,0 | %100,0 |
| çoklu | 8 | %100,0 | %100,0 | %100,0 | %87,5 |
| çekim eki | 6 | %88,9 | %83,3 | %100,0 | %100,0 |
| yazım hatası | 6 | %92,3 | %83,3 | %100,0 | %100,0 |
| sayı ifadesi | 7 | %100,0 | %85,7 | %100,0 | %100,0 |
| gram/ml | 5 | %100,0 | %100,0 | %100,0 | %100,0 |
| günlük dil | 8 | %100,0 | %87,5 | %100,0 | %75,0 |
| veri tabanında yok | 5 | %100,0 | %100,0 | %100,0 | %100,0 |

## Hatalı vakalar: Kural tabanlı (4)

| Vaka | Metin | Beklenen | Tahmin |
|---|---|---|---|
| ek-03 | 1 kase mercimek çorbasından içtim | mercimek çorbası (250,0 g) | mercimek (200,0 g) |
| yazim-06 | 1 simid yedim | simit (110,0 g) | — |
| sayi-04 | 3-4 tane siyah zeytin | siyah zeytin (14,0 g) | siyah zeytin (12,0 g) |
| gunluk-01 | sabah bir bardak çay içtim, yanına bir poğaça | çay (100,0 g), peynirli poğaça (70,0 g) | çay (200,0 g), peynirli poğaça (70,0 g) |

## Hatalı vakalar: Gemini (3)

| Vaka | Metin | Beklenen | Tahmin |
|---|---|---|---|
| coklu-05 | 1 kaşarlı tost ve 1 bardak ayran | kaşarlı tost (105,0 g), ayran (200,0 g) | kaşarlı tost (–), ayran (–) |
| gunluk-03 | iş çıkışı 1 dürüm tavuk yedim | tavuk dürüm (280,0 g) | tavuk dürüm (–) |
| gunluk-05 | kahvaltıda 1 tava sucuklu yumurta yaptım | sucuklu yumurta (260,0 g) | sucuklu yumurta (–) |
