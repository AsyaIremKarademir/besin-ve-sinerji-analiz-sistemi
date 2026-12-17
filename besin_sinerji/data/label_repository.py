from __future__ import annotations

import sqlite3
from collections.abc import Iterable

from besin_sinerji.data.models import LabelFunction, LabelIngredient


def replace_label_functions(conn: sqlite3.Connection, functions: Iterable[LabelFunction]) -> int:
    functions = list(functions)
    conn.execute("DELETE FROM LabelFunction")
    for item in functions:
        conn.execute(
            "INSERT INTO LabelFunction (code, name, description, source_id) VALUES (?, ?, ?, ?)",
            (item.code, item.name, item.description, item.source_id),
        )
        conn.executemany(
            "INSERT INTO LabelFunctionAlias (alias, function_code) VALUES (?, ?)",
            [(alias, item.code) for alias in item.aliases],
        )
    return len(functions)


def list_label_functions(conn: sqlite3.Connection) -> list[LabelFunction]:
    aliases: dict[str, list[str]] = {}
    for r in conn.execute("SELECT alias, function_code FROM LabelFunctionAlias ORDER BY rowid"):
        aliases.setdefault(r["function_code"], []).append(r["alias"])
    return [
        LabelFunction(r["code"], r["name"], tuple(aliases.get(r["code"], ())), r["description"], r["source_id"])
        for r in conn.execute("SELECT * FROM LabelFunction ORDER BY rowid")
    ]


def replace_label_ingredients(conn: sqlite3.Connection, ingredients: Iterable[LabelIngredient]) -> int:
    conn.execute("DELETE FROM LabelIngredient")
    count = 0
    for item in ingredients:
        row_id = conn.execute(
            "INSERT INTO LabelIngredient (name, e_code, description, permitted, vegan, vegetarian, source_id, note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                item.name,
                item.e_code,
                item.description,
                int(item.permitted),
                item.vegan,
                item.vegetarian,
                item.source_id,
                item.note,
            ),
        ).lastrowid
        conn.executemany(
            "INSERT INTO LabelIngredientAlias (ingredient_id, alias) VALUES (?, ?)",
            [(row_id, alias) for alias in item.aliases],
        )
        conn.executemany(
            "INSERT INTO LabelIngredientTag (ingredient_id, tag) VALUES (?, ?)",
            [(row_id, tag) for tag in item.tags],
        )
        conn.executemany(
            "INSERT INTO LabelIngredientFunction (ingredient_id, function_code) VALUES (?, ?)",
            [(row_id, code) for code in item.functions],
        )
        count += 1
    return count


def list_label_ingredients(conn: sqlite3.Connection) -> list[LabelIngredient]:
    aliases: dict[int, list[str]] = {}
    for r in conn.execute("SELECT ingredient_id, alias FROM LabelIngredientAlias ORDER BY rowid"):
        aliases.setdefault(r["ingredient_id"], []).append(r["alias"])
    tags: dict[int, list[str]] = {}
    for r in conn.execute("SELECT ingredient_id, tag FROM LabelIngredientTag ORDER BY rowid"):
        tags.setdefault(r["ingredient_id"], []).append(r["tag"])
    functions: dict[int, list[str]] = {}
    for r in conn.execute("SELECT ingredient_id, function_code FROM LabelIngredientFunction ORDER BY rowid"):
        functions.setdefault(r["ingredient_id"], []).append(r["function_code"])
    return [
        LabelIngredient(
            name=r["name"],
            aliases=tuple(aliases.get(r["ingredient_id"], ())),
            tags=tuple(tags.get(r["ingredient_id"], ())),
            e_code=r["e_code"],
            functions=tuple(functions.get(r["ingredient_id"], ())),
            description=r["description"],
            permitted=bool(r["permitted"]),
            vegan=r["vegan"],
            vegetarian=r["vegetarian"],
            source_id=r["source_id"],
            note=r["note"],
        )
        for r in conn.execute("SELECT * FROM LabelIngredient ORDER BY ingredient_id")
    ]
