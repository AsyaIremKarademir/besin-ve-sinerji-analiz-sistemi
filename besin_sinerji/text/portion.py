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
UNIT_SYNONYMS = {"tane": "adet", "kasik": "yemek kaşığı"}
UNIT_ALIASES = {
    "bardak": ("su bardağı",),
    "su bardağı": ("bardak",),
    "kase": ("çorba kasesi",),
    "çorba kasesi": ("kase",),
}
COUNT_FALLBACKS = ("adet", "porsiyon")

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


def resolve_portion(
    quantity: float | None,
    unit: str | None,
    portions: Mapping[str, float] | None,
    vague: str | None = None,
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
        return Portion(None, "unknown", _unknown_unit_note(None, portions), "no_count_unit")
    for candidate in (unit, *UNIT_ALIASES.get(unit, ())):
        if candidate in portions:
            grams = portions[candidate]
            note = f"1 {candidate} ≈ {_fmt(grams)} g varsayımı."
            if candidate != unit:
                note = f"'{unit}' ölçüsü '{candidate}' olarak alındı; {note}"
            return Portion(round(quantity * grams, 1), "estimated", note)
    return Portion(None, "unknown", _unknown_unit_note(unit, portions), "unknown_unit")


def _unknown_unit_note(unit: str | None, portions: Mapping[str, float]) -> str:
    known = ", ".join(sorted(portions)) or "yok"
    if unit is None:
        return f"Ölçü belirtilmedi ve sayı ile kullanılabilecek bir ölçü yok; bilinen ölçüler: {known}."
    return f"'{unit}' ölçüsünün bu gıda için gram karşılığı yok; bilinen ölçüler: {known}."
