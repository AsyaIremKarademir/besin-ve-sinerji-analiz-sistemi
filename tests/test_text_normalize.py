from __future__ import annotations

import pytest

from besin_sinerji.text.normalize import fold, normalize, normalize_term, split_segments, turkish_lower


def test_turkish_lower_handles_dotted_and_dotless_i():
    assert turkish_lower("IŞIK İNCİR") == "ışık incir"


def test_fold_removes_turkish_letters():
    assert fold("çığır öğün şüphe") == "cigir ogun suphe"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("  Mercimek   ÇORBASI!! ", "mercimek çorbası"),
        ("200g tavuk", "200 g tavuk"),
        ("1,5kg", "1,5 kg"),
        ("½ ekmek", "1/2 ekmek"),
        ("Ayşe'nin kahvaltısı", "ayşenin kahvaltısı"),
    ],
)
def test_normalize(text, expected):
    assert normalize(text) == expected


def test_normalize_term_drops_brackets():
    assert normalize_term("Kekik (Oregano)") == "kekik oregano"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1 kase çorba ve 2 dilim ekmek", ["1 kase çorba", "2 dilim ekmek"]),
        ("1,5 bardak süt, elma", ["1,5 bardak süt", "elma"]),
        ("ekmek + peynir; zeytin", ["ekmek", "peynir", "zeytin"]),
        ("simit ile çay. Sonra elma!", ["simit", "çay", "sonra elma"]),
        ("vegan yemek", ["vegan yemek"]),
        ("   ", []),
    ],
)
def test_split_segments(text, expected):
    assert split_segments(text) == expected
