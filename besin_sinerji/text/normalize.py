from __future__ import annotations

import re
import unicodedata

FOLD_TABLE = str.maketrans("çğıöşüâîû", "cgiosuaiu")
FRACTIONS = {"½": " 1/2 ", "¼": " 1/4 ", "¾": " 3/4 ", "⅓": " 1/3 ", "⅔": " 2/3 "}

_SEPARATORS = re.compile(r"(?<!\d),|,(?!\d)|;|\+|&|\n|\.(?!\d)|!|\?|\bve\b|\bile\b|\bveya\b")
_DIGIT_LETTER = re.compile(r"(\d)([^\W\d_])")
_LETTER_DIGIT = re.compile(r"([^\W\d_])(\d)")
_NOISE = re.compile(r"[^\w\s.,/]")


def turkish_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def fold(text: str) -> str:
    return text.translate(FOLD_TABLE)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    for symbol, replacement in FRACTIONS.items():
        text = text.replace(symbol, replacement)
    text = turkish_lower(text).replace("’", "").replace("'", "")
    text = _NOISE.sub(" ", text)
    text = _DIGIT_LETTER.sub(r"\1 \2", text)
    text = _LETTER_DIGIT.sub(r"\1 \2", text)
    return " ".join(text.split())


def normalize_term(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", normalize(text)).split())


def tokenize(text: str) -> list[str]:
    return [t for t in re.split(r"\s+", text.strip(" .,")) if t and t not in {".", ","}]


def split_segments(text: str) -> list[str]:
    parts = _SEPARATORS.split(turkish_lower(unicodedata.normalize("NFC", text)))
    return [" ".join(tokenize(normalize(p))) for p in parts if tokenize(normalize(p))]
