# Öğün Ayrıştırma Değerlendirmesi

- **Vaka sayısı:** 55
- **Porsiyon toleransı:** ±%10

## Genel sonuçlar

| Yöntem | Vaka | Kesinlik | Duyarlılık | F1 | Porsiyon doğruluğu (±%10) | Porsiyon MAE | Enerji MAPE | Tam doğru vaka |
|---|---|---|---|---|---|---|---|---|
| Kural tabanlı | 55 | %98,7 | %97,4 | %98,0 | %94,7 | 1,4 g | %3,9 | %92,7 |

## Kategori bazında

| Kategori | Vaka | Kural tabanlı F1 | Kural tabanlı tam doğru |
|---|---|---|---|
| basit | 10 | %100,0 | %100,0 |
| çoklu | 8 | %100,0 | %100,0 |
| çekim eki | 6 | %88,9 | %83,3 |
| yazım hatası | 6 | %92,3 | %83,3 |
| sayı ifadesi | 7 | %100,0 | %85,7 |
| gram/ml | 5 | %100,0 | %100,0 |
| günlük dil | 8 | %100,0 | %87,5 |
| veri tabanında yok | 5 | %100,0 | %100,0 |

## Hatalı vakalar: Kural tabanlı (4)

| Vaka | Metin | Beklenen | Tahmin |
|---|---|---|---|
| ek-03 | 1 kase mercimek çorbasından içtim | mercimek çorbası (250,0 g) | mercimek (200,0 g) |
| yazim-06 | 1 simid yedim | simit (110,0 g) | — |
| sayi-04 | 3-4 tane siyah zeytin | siyah zeytin (14,0 g) | siyah zeytin (12,0 g) |
| gunluk-01 | sabah bir bardak çay içtim, yanına bir poğaça | çay (100,0 g), peynirli poğaça (70,0 g) | çay (200,0 g), peynirli poğaça (70,0 g) |
