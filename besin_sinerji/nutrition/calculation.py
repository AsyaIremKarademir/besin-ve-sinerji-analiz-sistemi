from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.models import MealItem


@dataclass(frozen=True)
class NutrientTotal:
    code: str
    name: str
    unit: str
    amount: float | None
    status: str
    missing_items: tuple[str, ...] = ()

    @property
    def is_partial(self) -> bool:
        return self.amount is not None and bool(self.missing_items)

    @property
    def is_missing(self) -> bool:
        return self.amount is None


@dataclass(frozen=True)
class ItemNutrients:
    food_id: int
    label: str
    amount_g: float
    values: dict[str, float | None]


@dataclass(frozen=True)
class MealNutrients:
    items: tuple[ItemNutrients, ...]
    totals: dict[str, NutrientTotal]
    excluded_items: tuple[str, ...] = ()

    @property
    def total_g(self) -> float:
        return round(sum(i.amount_g for i in self.items), 1)

    @property
    def is_complete(self) -> bool:
        return not self.excluded_items and not any(t.missing_items for t in self.totals.values())


def scale(amount_per_100g: float | None, grams: float) -> float | None:
    if amount_per_100g is None:
        return None
    return amount_per_100g * grams / 100


def _label(item: MealItem) -> str:
    return item.food_name or item.matched_text


def calculate_meal(conn: sqlite3.Connection, items: Iterable[MealItem]) -> MealNutrients:
    items = list(items)
    counted = [i for i in items if i.amount_g is not None]
    excluded = tuple(_label(i) for i in items if i.amount_g is None)
    values = repo.get_nutrients_for_foods(conn, [i.food_id for i in counted])
    nutrients = repo.list_nutrients(conn)
    item_rows: list[ItemNutrients] = []
    for item in counted:
        food_values = values.get(item.food_id, {})
        item_rows.append(
            ItemNutrients(
                item.food_id,
                _label(item),
                item.amount_g,
                {n.code: _round(scale(_amount(food_values, n.code), item.amount_g)) for n in nutrients},
            )
        )
    totals = {
        n.code: _total(n.code, n.name, n.unit, counted, values)
        for n in nutrients
    }
    return MealNutrients(tuple(item_rows), totals, excluded)


def combine_meals(meals: Iterable[MealNutrients]) -> MealNutrients:
    meals = list(meals)
    items = tuple(i for m in meals for i in m.items)
    excluded = tuple(e for m in meals for e in m.excluded_items)
    totals: dict[str, NutrientTotal] = {}
    for meal in meals:
        for code, total in meal.totals.items():
            current = totals.get(code)
            if current is None:
                totals[code] = total
                continue
            amount = None if current.amount is None and total.amount is None else _round((current.amount or 0) + (total.amount or 0))
            totals[code] = NutrientTotal(
                code,
                total.name,
                total.unit,
                amount,
                _merge_status(current.status, total.status),
                current.missing_items + total.missing_items,
            )
    return MealNutrients(items, totals, excluded)


def _amount(values: Mapping[str, object], code: str) -> float | None:
    value = values.get(code)
    return None if value is None else value.amount_per_100g


def _total(code: str, name: str, unit: str, items: list[MealItem], values: Mapping[int, Mapping]) -> NutrientTotal:
    amount = 0.0
    statuses: set[str] = set()
    missing: list[str] = []
    for item in items:
        value = values.get(item.food_id, {}).get(code)
        if value is None or value.is_missing:
            missing.append(_label(item))
            continue
        amount += value.amount_per_100g * item.amount_g / 100
        statuses.add(value.status)
    if not statuses:
        return NutrientTotal(code, name, unit, None, "missing", tuple(missing))
    status = "measured" if statuses == {"measured"} else "estimated"
    return NutrientTotal(code, name, unit, _round(amount), status, tuple(missing))


def _merge_status(a: str, b: str) -> str:
    if a == "missing":
        return b
    if b == "missing":
        return a
    return "measured" if a == b == "measured" else "estimated"


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 3)
