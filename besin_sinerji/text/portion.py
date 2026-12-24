from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from besin_sinerji.text.normalize import fold

NUMBER_WORDS = {
    "bir": 1.0,
    "iki": 2.0,
    "uc": 3.0,
    "dort": 4.0,
    "bes": 5.0,
    "alti": 6.0,
    "yedi": 7.0,
    "sekiz": 8.0,
    "dokuz": 9.0,
    "on": 10.0,
    "yarim": 0.5,
    "ceyrek": 0.25,
}
HALF_WORD = "bucuk"
VAGUE_WORDS = {"biraz", "az", "azicik", "bol", "birkac", "cok", "epey", "bolca"}

GRAM_UNITS = {
    "g": ("g", 1.0),
    "gr": ("g", 1.0),
    "gram": ("g", 1.0),
    "kg": ("kg", 1000.0),
    "kilo": ("kg", 1000.0),
    "kilogram": ("kg", 1000.0),
}
VOLUME_UNITS = {
    "ml": ("ml", 1.0),
    "mililitre": ("ml", 1.0),
    "cc": ("ml", 1.0),
    "l": ("l", 1000.0),
    "lt": ("l", 1000.0),
    "litre": ("l", 1000.0),
}
UNIT_SYNONYMS = {
    "tane": "adet",
    "tanesi": "adet",
    "kasik": "yemek kaşığı",
    "kasigi": "yemek kaşığı",
    "corba kasigi": "yemek kaşığı",
    "bardagi": "bardak",
    "ince belli": "çay bardağı",
    "ince belli bardak": "çay bardağı",
    "canak": "kase",
    "tas": "kase",
    "kasesi": "kase",
    "tabagi": "tabak",
    "fincani": "fincan",
    "dilimi": "dilim",
    "porsiyonu": "porsiyon",
}
UNIT_ALIASES = {
    "bardak": ("su bardağı",),
    "su bardağı": ("bardak",),
    "kase": ("çorba kasesi",),
    "çorba kasesi": ("kase",),
}
COUNT_FALLBACKS = ("adet", "porsiyon")
SERVING_FALLBACKS = {
    "tabak": ("porsiyon", "kase"),
    "kase": ("porsiyon", "tabak"),
    "porsiyon": ("tabak", "kase"),
}
SLICE_AS_PIECE_CATEGORIES = {"yemek", "tatli"}
PIECE_UNITS = ("adet", "dilim")
MIN_SERVING_PIECE_G = 30.0
DERIVED_REASON = "derived"

_NUMBER = re.compile(r"^\d+(?:[.,]\d+)?$")
_FRACTION = re.compile(r"^(\d+)/(\d+)$")


@dataclass(frozen=True)
class Portion:
    amount_g: float | None
    status: str
    note: str | None = None
    reason: str | None = None


def parse_number_token(token: str) -> float | None:
    if _NUMBER.match(token):
        return float(token.replace(",", "."))
    fraction = _FRACTION.match(token)
    if fraction and int(fraction.group(2)) != 0:
        return int(fraction.group(1)) / int(fraction.group(2))
    return NUMBER_WORDS.get(fold(token))


def parse_quantity(tokens: Sequence[str], start: int) -> tuple[float, int] | None:
    value = parse_number_token(tokens[start])
    if value is None:
        return None
    used = 1
    if start + 1 < len(tokens):
        following = parse_number_token(tokens[start + 1])
        if fold(tokens[start + 1]) == HALF_WORD:
            return value + 0.5, 2
        if following is not None and following < 1 and value >= 1 and value == int(value):
            return value + following, 2
    if value <= 0:
        return None
    return value, used


def _fmt(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def derived_measures(
    portions: Mapping[str, float], category: str, typical: Mapping[str, float]
) -> dict[str, tuple[float, str]]:
    derived: dict[str, tuple[float, str]] = {}
    for unit, fallbacks in SERVING_FALLBACKS.items():
        source = next((f for f in fallbacks if f in portions), None)
        if unit not in portions and source is not None:
            derived[unit] = (portions[source], f"'{unit}' için ayrı bir ölçü yok; 1 {source} miktarı kullanıldı")
    if "adet" not in portions and "dilim" in portions and category in SLICE_AS_PIECE_CATEGORIES:
        derived["adet"] = (portions["dilim"], "'adet' için ayrı bir ölçü yok; 1 dilim miktarı kullanıldı")
    if "porsiyon" not in portions and "porsiyon" not in derived:
        piece = next((p for p in PIECE_UNITS if portions.get(p, 0) >= MIN_SERVING_PIECE_G), None)
        if piece is not None:
            derived["porsiyon"] = (portions[piece], f"'porsiyon' için ayrı bir ölçü yok; 1 {piece} miktarı kullanıldı")
    for unit, grams in typical.items():
        if unit not in portions and unit not in derived:
            derived[unit] = (grams, f"'{unit}' için bu gıdaya özel ölçü yok; benzer gıdaların tipik ölçüsü kullanıldı")
    return derived


def resolve_portion(
    quantity: float | None,
    unit: str | None,
    portions: Mapping[str, float] | None,
    vague: str | None = None,
    derived: Mapping[str, tuple[float, str]] | None = None,
) -> Portion:
    if vague is not None and quantity is None:
        return Portion(None, "unknown", f"'{vague}' belirsiz bir miktar; gram tahmini yapılmadı.", "vague")
    if quantity is None and unit is None:
        return Portion(None, "unknown", "Miktar belirtilmedi.", "no_amount")
    if unit is not None and fold(unit) in GRAM_UNITS:
        if quantity is None:
            return Portion(None, "unknown", "Gram miktarı belirtilmedi.", "no_amount")
        return Portion(round(quantity * GRAM_UNITS[fold(unit)][1], 1), "given")
    if unit is not None and fold(unit) in VOLUME_UNITS:
        if quantity is None:
            return Portion(None, "unknown", "Hacim miktarı belirtilmedi.", "no_amount")
        ml = quantity * VOLUME_UNITS[fold(unit)][1]
        return Portion(round(ml, 1), "estimated", f"{_fmt(ml)} ml, 1 ml ≈ 1 g varsayımıyla grama çevrildi.")
    if portions is None:
        return Portion(None, "unknown", "Gıda netleşmeden ölçü grama çevrilemez.", "food_unclear")
    quantity = 1.0 if quantity is None else quantity
    if unit is None:
        for fallback in COUNT_FALLBACKS:
            if fallback in portions:
                grams = portions[fallback]
                return Portion(
                    round(quantity * grams, 1),
                    "estimated",
                    f"{_fmt(quantity)} {fallback} olarak alındı; 1 {fallback} ≈ {_fmt(grams)} g varsayımı.",
                )
        for fallback in COUNT_FALLBACKS:
            if fallback in (derived or {}):
                return _derived_portion(quantity, fallback, derived[fallback])
        return Portion(None, "unknown", _unknown_unit_note(None, portions), "no_count_unit")
    for candidate in (unit, *UNIT_ALIASES.get(unit, ())):
        if candidate in portions:
            grams = portions[candidate]
            note = f"1 {candidate} ≈ {_fmt(grams)} g varsayımı."
            if candidate != unit:
                note = f"'{unit}' ölçüsü '{candidate}' olarak alındı; {note}"
            return Portion(round(quantity * grams, 1), "estimated", note)
    for candidate in (unit, *UNIT_ALIASES.get(unit, ())):
        if candidate in (derived or {}):
            return _derived_portion(quantity, candidate, derived[candidate])
    return Portion(None, "unknown", _unknown_unit_note(unit, portions), "unknown_unit")


def _derived_portion(quantity: float, unit: str, measure: tuple[float, str]) -> Portion:
    grams, explanation = measure
    note = f"{explanation}; 1 {unit} ≈ {_fmt(grams)} g varsayımı."
    return Portion(round(quantity * grams, 1), "estimated", note, DERIVED_REASON)


def _unknown_unit_note(unit: str | None, portions: Mapping[str, float]) -> str:
    known = ", ".join(sorted(portions)) or "yok"
    if unit is None:
        return f"Ölçü belirtilmedi ve sayı ile kullanılabilecek bir ölçü yok; bilinen ölçüler: {known}."
    return f"'{unit}' ölçüsünün bu gıda için gram karşılığı yok; bilinen ölçüler: {known}."
