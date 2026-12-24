from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping

from besin_sinerji.data.food_repository import clean_name
from besin_sinerji.data.models import FoodFamily


def replace_families(conn: sqlite3.Connection, families: Iterable[FoodFamily]) -> int:
    conn.execute("DELETE FROM FoodFamily")
    count = 0
    for family in families:
        family_id = conn.execute(
            "INSERT INTO FoodFamily (name, base_food_id, portion_food_id, filling_share, share_source) "
            "VALUES (?, ?, ?, ?, ?)",
            (family.name, family.base_food_id, family.portion_food_id, family.filling_share, family.share_source),
        ).lastrowid
        conn.executemany(
            "INSERT INTO FoodFamilyTerm (term, family_id) VALUES (?, ?)",
            [(clean_name(t), family_id) for t in family.terms],
        )
        conn.executemany(
            "INSERT INTO FoodFamilyFilling (family_id, category) VALUES (?, ?)",
            [(family_id, c) for c in sorted(family.filling_categories)],
        )
        count += 1
    return count


def list_families(conn: sqlite3.Connection) -> list[FoodFamily]:
    terms: dict[int, list[str]] = {}
    for row in conn.execute("SELECT family_id, term FROM FoodFamilyTerm ORDER BY term"):
        terms.setdefault(row["family_id"], []).append(row["term"])
    categories: dict[int, set[str]] = {}
    for row in conn.execute("SELECT family_id, category FROM FoodFamilyFilling"):
        categories.setdefault(row["family_id"], set()).add(row["category"])
    return [
        FoodFamily(
            name=row["name"],
            terms=tuple(terms.get(row["family_id"], ())),
            base_food_id=row["base_food_id"],
            portion_food_id=row["portion_food_id"],
            filling_share=row["filling_share"],
            share_source=row["share_source"],
            filling_categories=frozenset(categories.get(row["family_id"], ())),
        )
        for row in conn.execute("SELECT * FROM FoodFamily ORDER BY family_id")
    ]


def recipe_contents(conn: sqlite3.Connection) -> dict[int, tuple[int, ...]]:
    contents: dict[int, list[int]] = {}
    for row in conn.execute("SELECT recipe_id, ingredient_id FROM RecipeIngredient ORDER BY recipe_id, grams DESC, ingredient_id"):
        contents.setdefault(row["recipe_id"], []).append(row["ingredient_id"])
    return {recipe_id: tuple(ids) for recipe_id, ids in contents.items()}


def replace_term_defaults(conn: sqlite3.Connection, defaults: Mapping[str, int]) -> int:
    conn.execute("DELETE FROM FoodTermDefault")
    conn.executemany(
        "INSERT INTO FoodTermDefault (term, food_id) VALUES (?, ?)",
        [(clean_name(term), food_id) for term, food_id in defaults.items()],
    )
    return len(defaults)


def term_defaults(conn: sqlite3.Connection) -> dict[str, int]:
    return {r["term"]: r["food_id"] for r in conn.execute("SELECT term, food_id FROM FoodTermDefault")}
