from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace

from besin_sinerji.data.schema import MEAL_TEXT_MAX_LENGTH
from besin_sinerji.text.normalize import fold, normalize
from besin_sinerji.text.parser import MealParse, ParsedItem

ItemGroup = tuple[ParsedItem, ...]


def _groups(items: Iterable[ParsedItem]) -> list[ItemGroup]:
    groups: list[list[ParsedItem]] = []
    for item in items:
        if item.leads or not groups:
            groups.append([item])
        else:
            groups[-1].append(item)
    return [tuple(g) for g in groups]


def _foods(group: ItemGroup) -> tuple[int | None, ...]:
    return tuple(i.food_id for i in group)


def _same_food(first: ItemGroup, second: ItemGroup) -> bool:
    return None not in _foods(first) and _foods(first) == _foods(second)


def _same_portion(first: ItemGroup, second: ItemGroup) -> bool:
    return _same_food(first, second) and [i.amount_g for i in first] == [i.amount_g for i in second]


def _is_filled_by(old: ItemGroup, new: ItemGroup) -> bool:
    if old[0].food_id is None:
        return new[0].food_id in {food_id for food_id, _ in old[0].candidates}
    return old[0].amount_g is None and _same_food(old, new)


def _key(text: str) -> str:
    return fold(normalize(text))


def _without_repeats(old: Sequence[ItemGroup], new: list[ItemGroup], text: str, mentioned: Iterable[int]) -> list[ItemGroup]:
    said, foods = _key(text), set(mentioned)
    fresh = [
        g
        for g in new
        if g[0].food_id in foods
        or (g[0].written and _key(g[0].written) in said)
        or not any(_same_portion(g, o) for o in old)
    ]
    return fresh or new


def fills_missing_amount(previous: MealParse, change: MealParse) -> bool:
    return any(_is_filled_by(o, n) for o in _groups(previous.items) for n in _groups(change.items))


def repeats_whole_meal(previous: MealParse, change: MealParse, mentioned: Iterable[int]) -> bool:
    old = [g for g in _groups(previous.items) if g[0].amount_g is not None]
    new = _groups(change.items)
    fresh = _without_repeats(old, new, change.raw_text, mentioned)
    return bool(old) and len(new) - len(fresh) == len(old)


def merge_meals(
    previous: MealParse,
    change: MealParse,
    mentioned: Iterable[int] = (),
    removed: Iterable[str] = (),
    correct: bool = False,
) -> MealParse:
    names = {_key(r) for r in removed if r.strip()}

    def is_removed(group: ItemGroup) -> bool:
        lead = group[0]
        return bool(names & {_key(t) for t in (lead.display_name, lead.food_name, lead.written) if t})

    old = [g for g in _groups(previous.items) if not is_removed(g)]
    new = _groups(change.items)
    if not correct:
        new = _without_repeats(old, new, change.raw_text, mentioned)
    for group in new:
        spot = next(
            (n for n, o in enumerate(old) if _is_filled_by(o, group) or correct and _same_food(o, group)),
            None,
        )
        if spot is None:
            old.append(group)
        else:
            old[spot] = group
    unrecognized = [u for u in previous.unrecognized if _key(u) not in names]
    return replace(
        change,
        raw_text=f"{previous.raw_text}, {change.raw_text}"[:MEAL_TEXT_MAX_LENGTH].strip(),
        meal_time=change.meal_time if correct and change.meal_time != "unknown" or previous.meal_time == "unknown" else previous.meal_time,
        items=tuple(i for g in old for i in g),
        unrecognized=tuple(dict.fromkeys([*unrecognized, *change.unrecognized])),
    )
