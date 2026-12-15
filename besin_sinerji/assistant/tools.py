from __future__ import annotations

import difflib
import re
from collections.abc import Iterable, Mapping

from besin_sinerji.service import SavedAnalysis
from besin_sinerji.text.matching import FoodIndex
from besin_sinerji.text.normalize import fold, normalize_term
from besin_sinerji.text.parser import MealParse, ParsedItem
from besin_sinerji.text.portion import GRAM_UNITS, VOLUME_UNITS, resolve_portion

MEAL_TIMES = ("breakfast", "lunch", "dinner", "snack", "unknown")
SEARCH_LIMIT = 8
CANDIDATE_LIMIT = 5
CLOSE_CUTOFF = 0.75
PREFIX_MIN_LENGTH = 4
WEIGHT_PATTERN = re.compile(r"(?:^|[\d\s])(?:" + "|".join(sorted((*GRAM_UNITS, *VOLUME_UNITS), key=len, reverse=True)) + r")\b")


def search_foods(index: FoodIndex, query: str, limit: int = SEARCH_LIMIT) -> list[dict]:
    key = fold(normalize_term(query))
    if not key:
        return []
    found: dict[int, None] = {}

    def add(food_ids: Iterable[int]) -> None:
        for food_id in sorted(food_ids):
            found.setdefault(food_id)

    words = key.split()
    match = index.match_food(words, 0)
    if match is not None and match.length == len(words):
        add(match.food_ids)
    for term in sorted((t for t in index.folded if key in t), key=len):
        add(index.folded[term])
    for word in words:
        single = index.match_food([word], 0)
        if single is not None:
            add(single.food_ids)
        if len(word) >= PREFIX_MIN_LENGTH:
            for term in sorted((t for t in index.folded if len(t) >= PREFIX_MIN_LENGTH and word.startswith(t)), key=len):
                add(index.folded[term])
    for term in difflib.get_close_matches(key, list(index.folded), n=limit, cutoff=CLOSE_CUTOFF):
        add(index.folded[term])
    return [
        {"food_id": food_id, "ad": index.names[food_id], "olculer": dict(index.portions.get(food_id, {}))}
        for food_id in list(found)[:limit]
    ]


def resolve_food(index: FoodIndex, name: str) -> int | None:
    words = fold(normalize_term(name)).split()
    if not words:
        return None
    match = index.match_food(words, 0)
    if match is None or match.length != len(words) or match.is_ambiguous:
        return None
    return match.food_ids[0]


def resolve_items(index: FoodIndex, items: Iterable[Mapping]) -> tuple[list[dict], list[dict]]:
    resolved: list[dict] = []
    unresolved: list[dict] = []
    for item in items:
        data = dict(item)
        name = str(data.get("gida") or data.get("yazilan") or "").strip()
        food_id = resolve_food(index, name)
        if food_id is not None:
            data["food_id"] = food_id
        elif data.get("food_id") is None:
            candidates = [{"food_id": r["food_id"], "ad": r["ad"]} for r in search_foods(index, name, CANDIDATE_LIMIT)]
            unresolved.append({"yazilan": str(data.get("yazilan") or name), "gida": name, "adaylar": candidates})
            continue
        resolved.append(data)
    return resolved, unresolved


def build_parse(
    index: FoodIndex,
    text: str,
    meal_time: str | None,
    items: Iterable[Mapping],
    unknown: Iterable[str] = (),
) -> MealParse:
    parsed = tuple(_build_item(index, item) for item in items)
    when = meal_time if meal_time in MEAL_TIMES else "unknown"
    missing = tuple(dict.fromkeys(str(u).strip() for u in unknown if str(u).strip()))
    return MealParse(text.strip(), when, parsed, missing)


def _number(value: object) -> float | None:
    if value is None or value == "":
        return None
    number = float(value)
    return number if number > 0 else None


def _build_item(index: FoodIndex, item: Mapping) -> ParsedItem:
    try:
        food_id = int(item.get("food_id"))
    except (TypeError, ValueError):
        raise ValueError(f"Geçersiz food_id: {item.get('food_id')!r}") from None
    if food_id not in index.names:
        raise ValueError(f"food_id {food_id} veri tabanında yok; önce gida_ara ile geçerli bir gıda seç")
    name = index.names[food_id]
    portions = index.portions.get(food_id, {})
    written = str(item.get("yazilan") or name).strip()
    grams = _number(item.get("gram"))
    quantity = _number(item.get("miktar"))
    raw_unit = str(item.get("olcu") or "").strip()
    unit = index.units.get(fold(normalize_term(raw_unit)), raw_unit) if raw_unit else None
    portion = resolve_portion(quantity, unit, portions)
    if grams is not None and (portion.amount_g is None or WEIGHT_PATTERN.search(fold(written.lower()))):
        quantity, unit = grams, "g"
        portion = resolve_portion(quantity, unit, portions)
    return ParsedItem(
        text=written,
        food_id=food_id,
        food_name=name,
        candidates=((food_id, name),),
        match_method="llm",
        match_confidence=1.0,
        quantity=quantity,
        unit=unit,
        amount_g=portion.amount_g,
        portion_status=portion.status,
        portion_note=portion.note,
        portion_reason=portion.reason,
        written=written,
        known_units=tuple(sorted(portions)),
    )


def analysis_payload(saved: SavedAnalysis, unresolved: Iterable[dict] = ()) -> dict:
    analysis = saved.analysis
    payload = {
        "kalemler": [
            {
                "ad": i.food_name,
                "yazilan": i.written,
                "gram": i.amount_g,
                "porsiyon": i.portion_status,
                "not": i.portion_note,
            }
            for i in analysis.parse.items
        ],
        "netlestirilecekler": list(analysis.parse.warnings),
        "rapor": analysis.text,
    }
    unresolved = list(unresolved)
    if unresolved:
        payload["eslesmeyenler"] = unresolved
    return payload
