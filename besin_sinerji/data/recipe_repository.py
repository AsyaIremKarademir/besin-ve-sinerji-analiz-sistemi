from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import NutrientValue, Recipe, RecipeIngredient

ALLERGEN_PRIORITY = {"may_contain": 0, "contains": 1}
MAX_MISSING_SHARE = 0.10


@dataclass(frozen=True)
class RecipeValue:
    amount: float | None
    excluded: tuple[str, ...] = ()

    @property
    def is_partial(self) -> bool:
        return self.amount is not None and bool(self.excluded)


def set_recipe(
    conn: sqlite3.Connection,
    food_id: int,
    ingredients: Mapping[int, float],
    yield_g: float | None = None,
    note: str | None = None,
) -> None:
    if not ingredients:
        raise ValueError("Tarifte en az bir malzeme olmalı")
    if yield_g is None:
        yield_g = sum(ingredients.values())
    conn.execute(
        "INSERT INTO Recipe (food_id, yield_g, note) VALUES (?, ?, ?) "
        "ON CONFLICT (food_id) DO UPDATE SET yield_g = excluded.yield_g, note = excluded.note",
        (food_id, float(yield_g), note),
    )
    conn.execute("DELETE FROM RecipeIngredient WHERE recipe_id = ?", (food_id,))
    conn.executemany(
        "INSERT INTO RecipeIngredient (recipe_id, ingredient_id, grams) VALUES (?, ?, ?)",
        [(food_id, ingredient_id, float(grams)) for ingredient_id, grams in ingredients.items()],
    )


def get_recipe(conn: sqlite3.Connection, food_id: int) -> Recipe:
    row = conn.execute(
        "SELECT r.food_id, f.name, r.yield_g, r.note FROM Recipe r "
        "JOIN Food f ON f.food_id = r.food_id WHERE r.food_id = ?",
        (food_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError("Tarif", food_id)
    rows = conn.execute(
        "SELECT i.ingredient_id, f.name, i.grams FROM RecipeIngredient i "
        "JOIN Food f ON f.food_id = i.ingredient_id "
        "WHERE i.recipe_id = ? ORDER BY i.grams DESC, f.name",
        (food_id,),
    )
    ingredients = tuple(RecipeIngredient(r["ingredient_id"], r["name"], r["grams"]) for r in rows)
    return Recipe(row["food_id"], row["name"], row["yield_g"], ingredients, row["note"])


def is_recipe(conn: sqlite3.Connection, food_id: int) -> bool:
    row = conn.execute("SELECT 1 FROM Recipe WHERE food_id = ?", (food_id,)).fetchone()
    return row is not None


def list_recipe_ids(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute(
        "SELECT r.food_id FROM Recipe r JOIN Food f ON f.food_id = r.food_id ORDER BY f.name"
    )
    return [r["food_id"] for r in rows]


def recipes_using(conn: sqlite3.Connection, ingredient_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT recipe_id FROM RecipeIngredient WHERE ingredient_id = ? ORDER BY recipe_id",
        (ingredient_id,),
    )
    return [r["recipe_id"] for r in rows]


def combine_nutrients(
    parts: Iterable[tuple[str, float, Mapping[str, NutrientValue]]],
    yield_g: float,
    codes: Iterable[str],
    max_missing_share: float = MAX_MISSING_SHARE,
) -> dict[str, RecipeValue]:
    if yield_g <= 0:
        raise ValueError("Verim sıfırdan büyük olmalı")
    parts = list(parts)
    total_g = sum(grams for _, grams, _ in parts)
    result: dict[str, RecipeValue] = {}
    for code in codes:
        amount = 0.0
        missing_g = 0.0
        excluded: list[str] = []
        for name, grams, values in parts:
            value = values.get(code)
            if value is None or value.is_missing:
                missing_g += grams
                excluded.append(name)
            else:
                amount += value.amount_per_100g * grams / 100
        if total_g == 0 or missing_g / total_g > max_missing_share:
            result[code] = RecipeValue(None, tuple(excluded))
        else:
            result[code] = RecipeValue(round(amount / yield_g * 100, 3), tuple(excluded))
    return result


def combine_allergens(items: Iterable[Mapping[str, str]]) -> dict[str, str]:
    merged: dict[str, str] = {}
    for allergens in items:
        for allergen, certainty in allergens.items():
            current = merged.get(allergen)
            if current is None or ALLERGEN_PRIORITY[certainty] > ALLERGEN_PRIORITY[current]:
                merged[allergen] = certainty
    return dict(sorted(merged.items()))
