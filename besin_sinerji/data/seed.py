from __future__ import annotations

import json
import sqlite3
import zlib
from pathlib import Path

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data import (
    condition_repository,
    family_repository,
    food_repository,
    label_repository,
    recipe_repository,
    reference_repository,
    rule_repository,
)
from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import (
    Condition,
    ConditionRule,
    FoodFamily,
    FoodLabelTag,
    InteractionRule,
    LabelFunction,
    LabelIngredient,
    LabelThreshold,
    Source,
)
from besin_sinerji.data.turkomp import SOURCE_NAME as TURKOMP_SOURCE

NUTRIENT_KEYS = {"code", "name", "unit", "category"}
SOURCE_REQUIRED_KEYS = {"source_id", "ref_key", "title", "source_type"}
SOURCE_OPTIONAL_KEYS = {"authors", "publisher", "year", "url", "doi", "accessed_at"}


FOOD_REQUIRED_KEYS = {"name", "category", "usda_description", "aliases", "portions", "tags", "allergens"}
FOOD_OPTIONAL_KEYS = {"derived_from", "note", "fdc_id", "source_version", "status", "nutrients"}
USDA_SOURCE = "USDA FoodData Central"
DERIVED_SOURCE = "Türetilmiş tahmin"
TURKOMP_REQUIRED_KEYS = {"name", "category", "turkomp_name", "aliases", "portions", "tags", "allergens"}
TURKOMP_OPTIONAL_KEYS = {"note", "turkomp_code", "source_version", "status", "nutrients"}
RECIPE_SOURCE = "Tarif hesaplaması"
REFERENCE_REQUIRED_KEYS = {"nutrient", "ref_type", "unit", "source_id", "values"}
REFERENCE_OPTIONAL_KEYS = {"applies_to", "note"}
REFERENCE_AGE_GROUPS = {
    "male": ((18, 18), (19, 30), (31, 50), (51, 70), (71, None)),
    "female": ((18, 18), (19, 30), (31, 50), (51, 70), (71, None)),
    "pregnant": ((18, 18), (19, 30), (31, 50)),
    "lactating": ((18, 18), (19, 30), (31, 50)),
}
RULE_REQUIRED_KEYS = {
    "rule_id",
    "component_a",
    "component_b",
    "direction",
    "type_label",
    "scope",
    "trigger_condition",
    "condition_text",
    "effect_text",
    "limitation_text",
    "suggestion_text",
    "evidence_level",
    "status",
    "reviewed_at",
    "sources",
}
RECIPE_REQUIRED_KEYS = {"name", "category", "aliases", "portions", "ingredients"}
RECIPE_OPTIONAL_KEYS = {"yield_g", "note"}
FAMILY_KEYS = {"name", "terms", "base", "portions_from", "filling_from", "filling_categories"}
TERM_DEFAULT_KEYS = {"term", "food"}
LABEL_TAG_KEYS = {"code", "name", "kind", "source_id"}
THRESHOLD_KEYS = {"code", "name", "unit", "per", "high_above", "portion_high_above", "low_max", "source_id"}
CONDITION_KEYS = {"code", "name", "kind", "aliases", "summary", "rules"}
CONDITION_RULE_KEYS = {"rule_id", "target_type", "targets", "level", "message", "source_id", "evidence"}
CONDITION_NUTRIENT_TARGETS = ("fat_high", "saturated_fat_high", "sugars_high", "salt_high", "fiber_source")
FOOD_LABEL_TAG_KEYS = {"tag", "contains", "may_contain"}
LABEL_FUNCTION_KEYS = {"code", "name", "aliases", "description", "source_id"}
LABEL_INGREDIENT_KEYS = {"name", "aliases", "tags", "description"}
ADDITIVE_KEYS = {
    "name",
    "aliases",
    "tags",
    "functions",
    "e_code",
    "group",
    "permitted_2023",
    "name_en",
    "vegan",
    "vegetarian",
    "efsa",
    "source_id",
}
SEED_FILES = (
    "nutrients.json",
    "sources.json",
    "foods.json",
    "turkomp_foods.json",
    "recipes.json",
    "food_families.json",
    "food_defaults.json",
    "dri.json",
    "rules.json",
    "label_tags.json",
    "label_thresholds.json",
    "conditions.json",
    "food_label_tags.json",
    "label_functions.json",
    "label_ingredients.json",
    "additives.json",
)


class SeedError(ValueError):
    pass


def load_json(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SeedError(f"Seed dosyası bulunamadı: {path.name}") from exc
    except json.JSONDecodeError as exc:
        raise SeedError(f"{path.name} geçerli JSON değil: {exc}") from exc
    if not isinstance(data, list):
        raise SeedError(f"{path.name} bir JSON dizisi olmalı")
    return data


def _check_keys(record: dict, required: set[str], optional: set[str], where: str) -> None:
    missing = required - record.keys()
    unknown = record.keys() - required - optional
    if missing:
        raise SeedError(f"{where}: eksik alanlar {sorted(missing)}")
    if unknown:
        raise SeedError(f"{where}: tanınmayan alanlar {sorted(unknown)}")


def seed_nutrients(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "nutrients.json"
    records = load_json(path)
    for i, record in enumerate(records, start=1):
        _check_keys(record, NUTRIENT_KEYS, set(), f"{path.name} kayıt {i}")
        food_repository.upsert_nutrient(conn, **record)
    return len(records)


def seed_sources(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "sources.json"
    records = load_json(path)
    for i, record in enumerate(records, start=1):
        _check_keys(record, SOURCE_REQUIRED_KEYS, SOURCE_OPTIONAL_KEYS, f"{path.name} kayıt {i}")
        rule_repository.upsert_source(conn, Source(**record))
    return len(records)


def _seed_food(
    conn: sqlite3.Connection,
    record: dict,
    nutrient_codes: set[str],
    where: str,
    source: str,
    source_ref: str | None,
    fetch_hint: str,
) -> None:
    nutrients = record.get("nutrients")
    if not nutrients:
        raise SeedError(f"{where} ({record['name']}): besin değerleri yok; önce {fetch_hint} çalıştırın")
    unknown = set(nutrients) - nutrient_codes
    if unknown:
        raise SeedError(f"{where} ({record['name']}): tanınmayan besin ögeleri {sorted(unknown)}")

    food_id = food_repository.upsert_food(
        conn,
        name=record["name"],
        category=record["category"],
        source=source,
        source_ref=source_ref,
        source_version=record.get("source_version"),
        note=record.get("note"),
    )
    value_status = record.get("status", "measured")
    for code in nutrient_codes:
        amount = nutrients.get(code)
        food_repository.set_food_nutrient(
            conn,
            food_id,
            code,
            amount,
            status="missing" if amount is None else value_status,
            source_note=None if amount is None else record.get("source_version"),
        )
    food_repository.set_aliases(conn, food_id, record["aliases"])
    food_repository.set_portions(conn, food_id, record["portions"])
    food_repository.set_tags(conn, food_id, record["tags"])
    food_repository.set_allergens(conn, food_id, record["allergens"])


def _nutrient_codes(conn: sqlite3.Connection) -> set[str]:
    codes = {n.code for n in food_repository.list_nutrients(conn)}
    if not codes:
        raise SeedError("Önce besin ögesi sözlüğü yüklenmeli (seed_nutrients)")
    return codes


def seed_foods(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "foods.json"
    records = load_json(path)
    nutrient_codes = _nutrient_codes(conn)
    for i, record in enumerate(records, start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, FOOD_REQUIRED_KEYS, FOOD_OPTIONAL_KEYS, where)
        source = USDA_SOURCE if record["usda_description"] else DERIVED_SOURCE
        _seed_food(
            conn, record, nutrient_codes, where, source, record.get("fdc_id"), "scripts/fetch_usda_foods.py"
        )
    return len(records)


def seed_turkomp_foods(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "turkomp_foods.json"
    records = load_json(path)
    nutrient_codes = _nutrient_codes(conn)
    for i, record in enumerate(records, start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, TURKOMP_REQUIRED_KEYS, TURKOMP_OPTIONAL_KEYS, where)
        existing = food_repository.find_foods(conn, record["name"])
        if any(f.name == food_repository.clean_name(record["name"]) and f.source != TURKOMP_SOURCE for f in existing):
            raise SeedError(f"{where} ({record['name']}): bu ad katalogda başka kaynaklı bir gıdaya ait")
        _seed_food(
            conn,
            record,
            nutrient_codes,
            where,
            TURKOMP_SOURCE,
            record.get("turkomp_code"),
            "scripts/fetch_turkomp_foods.py",
        )
    return len(records)


def _resolve_ingredients(conn: sqlite3.Connection, record: dict, where: str) -> dict[int, float]:
    ingredients = record["ingredients"]
    if not ingredients:
        raise SeedError(f"{where} ({record['name']}): malzeme listesi boş")
    resolved: dict[int, float] = {}
    for name, grams in ingredients.items():
        try:
            food = food_repository.get_food_by_name(conn, name)
        except NotFoundError as exc:
            raise SeedError(f"{where} ({record['name']}): katalogda olmayan malzeme {name!r}") from exc
        if recipe_repository.is_recipe(conn, food.food_id):
            raise SeedError(f"{where} ({record['name']}): malzeme başka bir tarif olamaz ({name!r})")
        if grams <= 0:
            raise SeedError(f"{where} ({record['name']}): {name!r} miktarı pozitif olmalı")
        resolved[food.food_id] = float(grams)
    return resolved


def _seed_recipe(conn: sqlite3.Connection, record: dict, nutrient_codes: list[str], where: str) -> None:
    ingredients = _resolve_ingredients(conn, record, where)
    total_g = sum(ingredients.values())
    yield_g = float(record.get("yield_g") or total_g)
    values = food_repository.get_nutrients_for_foods(conn, ingredients)
    names = {food_id: food_repository.get_food(conn, food_id).name for food_id in ingredients}
    amounts = recipe_repository.combine_nutrients(
        ((names[food_id], grams, values[food_id]) for food_id, grams in ingredients.items()),
        yield_g,
        nutrient_codes,
    )
    calc_note = f"{len(ingredients)} malzeme, {total_g:g} g malzeme / {yield_g:g} g verim"
    existing = food_repository.find_foods(conn, record["name"])
    if any(f.name == food_repository.clean_name(record["name"]) and f.source != RECIPE_SOURCE for f in existing):
        raise SeedError(f"{where} ({record['name']}): bu ad katalogda tarif olmayan bir gıdaya ait")

    food_id = food_repository.upsert_food(
        conn,
        name=record["name"],
        category=record["category"],
        source=RECIPE_SOURCE,
        source_version=calc_note,
        note=record.get("note"),
    )
    for code in nutrient_codes:
        value = amounts[code]
        note = f"Tarif malzemelerinden hesaplandı, pişirme kayıpları hariç ({calc_note})"
        if value.is_partial:
            note += f"; değeri olmayan malzemeler hesaba katılmadı: {', '.join(value.excluded)}"
        food_repository.set_food_nutrient(
            conn,
            food_id,
            code,
            value.amount,
            status="missing" if value.amount is None else "estimated",
            source_note=None if value.amount is None else note,
        )
    food_repository.set_aliases(conn, food_id, record["aliases"])
    food_repository.set_portions(conn, food_id, record["portions"])
    food_repository.set_tags(conn, food_id, food_repository.get_tag_sources(conn, ingredients))
    allergens = food_repository.get_allergens_for_foods(conn, ingredients)
    food_repository.set_allergens(conn, food_id, recipe_repository.combine_allergens(allergens.values()))
    recipe_repository.set_recipe(conn, food_id, ingredients, yield_g, record.get("note"))


def seed_recipes(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "recipes.json"
    records = load_json(path)
    nutrient_codes = [n.code for n in food_repository.list_nutrients(conn)]
    if not food_repository.list_foods(conn):
        raise SeedError("Önce gıda kataloğu yüklenmeli (seed_foods)")
    for i, record in enumerate(records, start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, RECIPE_REQUIRED_KEYS, RECIPE_OPTIONAL_KEYS, where)
        _seed_recipe(conn, record, nutrient_codes, where)
    return len(records)


def _catalog_id(conn: sqlite3.Connection, name: str, where: str) -> int:
    try:
        return food_repository.get_food_by_name(conn, name).food_id
    except NotFoundError as exc:
        raise SeedError(f"{where}: katalogda olmayan gıda {name!r}") from exc


def _filling_share(conn: sqlite3.Connection, source: dict, where: str) -> float:
    try:
        recipe = recipe_repository.get_recipe(conn, _catalog_id(conn, source["recipe"], where))
    except NotFoundError as exc:
        raise SeedError(f"{where}: {source['recipe']!r} bir tarif değil") from exc
    grams = {i.name: i.grams for i in recipe.ingredients}
    unknown = set(source["ingredients"]) - grams.keys()
    if unknown or not source["ingredients"]:
        raise SeedError(f"{where}: {recipe.name!r} tarifinde olmayan malzemeler {sorted(unknown)}")
    return round(sum(grams[name] for name in source["ingredients"]) / recipe.total_ingredient_g, 3)


def seed_food_families(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "food_families.json"
    families = []
    for i, record in enumerate(load_json(path), start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, FAMILY_KEYS, set(), where)
        filling = record["filling_from"]
        base_id = _catalog_id(conn, record["base"], where)
        families.append(
            FoodFamily(
                name=record["name"],
                terms=tuple(record["terms"]),
                base_food_id=base_id,
                portion_food_id=_catalog_id(conn, record["portions_from"], where) if record["portions_from"] else base_id,
                filling_share=_filling_share(conn, filling, where) if filling else None,
                share_source=filling["recipe"] if filling else None,
                filling_categories=frozenset(record["filling_categories"]),
            )
        )
    return family_repository.replace_families(conn, families)


def seed_food_defaults(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "food_defaults.json"
    defaults = {}
    for i, record in enumerate(load_json(path), start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, TERM_DEFAULT_KEYS, set(), where)
        food_id = _catalog_id(conn, record["food"], where)
        if food_id not in {f.food_id for f in food_repository.find_foods(conn, record["term"])}:
            raise SeedError(f"{where}: {record['food']!r}, {record['term']!r} adıyla bulunamıyor")
        defaults[record["term"]] = food_id
    return family_repository.replace_term_defaults(conn, defaults)


def seed_references(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "dri.json"
    records = load_json(path)
    count = 0
    for i, record in enumerate(records, start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, REFERENCE_REQUIRED_KEYS, REFERENCE_OPTIONAL_KEYS, where)
        for group, amounts in record["values"].items():
            ages = REFERENCE_AGE_GROUPS.get(group)
            if ages is None:
                raise SeedError(f"{where}: bilinmeyen grup {group!r}")
            if len(amounts) != len(ages):
                raise SeedError(f"{where} ({group}): {len(ages)} yaş grubu için değer bekleniyor")
            sex, life_stage = ("female", group) if group in ("pregnant", "lactating") else (group, "none")
            for (age_min, age_max), amount in zip(ages, amounts):
                reference_repository.set_reference(
                    conn,
                    record["nutrient"],
                    record["ref_type"],
                    amount,
                    record["unit"],
                    sex,
                    life_stage,
                    age_min,
                    age_max,
                    record["source_id"],
                    record.get("applies_to", "total_intake"),
                    record.get("note"),
                )
                count += 1
    return count


def seed_rules(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "rules.json"
    records = load_json(path)
    nutrient_codes = _nutrient_codes(conn)
    for i, record in enumerate(records, start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, RULE_REQUIRED_KEYS, set(), where)
        try:
            rule_repository.validate_condition(record["trigger_condition"], nutrient_codes)
        except ValueError as exc:
            raise SeedError(f"{where} ({record['rule_id']}): {exc}") from exc
        if not record["sources"]:
            raise SeedError(f"{where} ({record['rule_id']}): en az bir kaynak gerekli")
        fields = {k: v for k, v in record.items() if k != "sources"}
        rule_repository.upsert_rule(conn, InteractionRule(**fields, source_ids=tuple(record["sources"])))
    return len(records)


def seed_label_tags(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "label_tags.json"
    records = load_json(path)
    for i, record in enumerate(records, start=1):
        _check_keys(record, LABEL_TAG_KEYS, set(), f"{path.name} kayıt {i}")
        condition_repository.upsert_label_tag(conn, **record)
    return len(records)


def seed_thresholds(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "label_thresholds.json"
    records = load_json(path)
    for i, record in enumerate(records, start=1):
        _check_keys(record, THRESHOLD_KEYS, set(), f"{path.name} kayıt {i}")
        fields = {k: v for k, v in record.items() if k not in ("unit", "per")}
        condition_repository.upsert_threshold(conn, LabelThreshold(**fields))
    return len(records)


def seed_conditions(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "conditions.json"
    records = load_json(path)
    tags = condition_repository.label_tag_names(conn)
    for i, record in enumerate(records, start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, CONDITION_KEYS, set(), where)
        rules = []
        for rule in record["rules"]:
            _check_keys(rule, CONDITION_RULE_KEYS, set(), f"{where} ({record['code']})")
            allowed = tags if rule["target_type"] == "tag" else CONDITION_NUTRIENT_TARGETS
            unknown = set(rule["targets"]) - set(allowed)
            if unknown or not rule["targets"]:
                raise SeedError(f"{where} ({rule['rule_id']}): geçersiz hedefler {sorted(unknown)}")
            rules.append(ConditionRule(**{**rule, "targets": tuple(rule["targets"])}))
        fields = {**record, "aliases": tuple(record["aliases"]), "rules": tuple(rules)}
        condition_repository.upsert_condition(conn, Condition(**fields))
    return len(records)


def _merge_label_tags(parts: list[tuple[float, dict[str, FoodLabelTag]]]) -> list[FoodLabelTag]:
    shares: dict[str, dict[str, float]] = {}
    for share, tags in parts:
        for tag in tags.values():
            found = shares.setdefault(tag.tag, {})
            found[tag.certainty] = found.get(tag.certainty, 0.0) + share * tag.share
    merged = []
    for tag, found in sorted(shares.items()):
        certainty = "contains" if "contains" in found else "may_contain"
        merged.append(FoodLabelTag(tag, certainty, min(found[certainty], 1.0)))
    return merged


def seed_food_label_tags(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "food_label_tags.json"
    recipe_ids = recipe_repository.list_recipe_ids(conn)
    foods = {f.name: f.food_id for f in food_repository.list_foods(conn) if f.food_id not in set(recipe_ids)}
    tags: dict[int, dict[str, FoodLabelTag]] = {food_id: {} for food_id in foods.values()}
    for i, record in enumerate(load_json(path), start=1):
        where = f"{path.name} kayıt {i}"
        _check_keys(record, FOOD_LABEL_TAG_KEYS, set(), where)
        for certainty in ("contains", "may_contain"):
            for name in record[certainty]:
                if name not in foods:
                    raise SeedError(f"{where} ({record['tag']}): katalogda olmayan gıda {name!r}")
                tags[foods[name]][record["tag"]] = FoodLabelTag(record["tag"], certainty, 1.0)
    for food_id, allergens in food_repository.get_allergens_for_foods(conn, list(tags)).items():
        for allergen, certainty in allergens.items():
            tags[food_id][allergen] = FoodLabelTag(allergen, certainty, 1.0)
    result = {food_id: list(found.values()) for food_id, found in tags.items()}
    for recipe_id in recipe_ids:
        recipe = recipe_repository.get_recipe(conn, recipe_id)
        total = max(recipe.yield_g, recipe.total_ingredient_g)
        result[recipe_id] = _merge_label_tags([(i.grams / total, tags[i.food_id]) for i in recipe.ingredients])
    return condition_repository.replace_food_label_tags(conn, result)


def seed_label_functions(conn: sqlite3.Connection, path: Path | None = None) -> int:
    path = path or SEED_DIR / "label_functions.json"
    functions = []
    for i, record in enumerate(load_json(path), start=1):
        _check_keys(record, LABEL_FUNCTION_KEYS, set(), f"{path.name} kayıt {i}")
        functions.append(LabelFunction(**{**record, "aliases": tuple(record["aliases"])}))
    return label_repository.replace_label_functions(conn, functions)


def seed_label_ingredients(
    conn: sqlite3.Connection, path: Path | None = None, additives_path: Path | None = None
) -> int:
    path = path or SEED_DIR / "label_ingredients.json"
    additives_path = additives_path or SEED_DIR / "additives.json"
    tags = condition_repository.label_tag_names(conn)
    functions = {f.code for f in label_repository.list_label_functions(conn)}
    ingredients = []
    for file, keys in ((path, LABEL_INGREDIENT_KEYS), (additives_path, ADDITIVE_KEYS)):
        for i, record in enumerate(load_json(file), start=1):
            where = f"{file.name} kayıt {i}"
            _check_keys(record, keys, {"note"}, where)
            unknown = (set(record["tags"]) - set(tags)) | (set(record.get("functions", ())) - functions)
            if unknown:
                raise SeedError(f"{where} ({record['name']}): geçersiz özellikler {sorted(unknown)}")
            ingredients.append(
                LabelIngredient(
                    name=record["name"],
                    aliases=tuple(record["aliases"]),
                    tags=tuple(record["tags"]),
                    e_code=record.get("e_code"),
                    functions=tuple(record.get("functions", ())),
                    description=record.get("description"),
                    permitted=record.get("permitted_2023", True),
                    vegan=record.get("vegan"),
                    vegetarian=record.get("vegetarian"),
                    source_id=record.get("source_id"),
                    note=record.get("note"),
                )
            )
    return label_repository.replace_label_ingredients(conn, ingredients)


def seed_all(conn: sqlite3.Connection) -> dict[str, int]:
    counts = {
        "besin ögesi": seed_nutrients(conn),
        "kaynak": seed_sources(conn),
        "USDA gıdası": seed_foods(conn),
        "TürKomp gıdası": seed_turkomp_foods(conn),
        "tarif": seed_recipes(conn),
        "yemek ailesi": seed_food_families(conn),
        "varsayılan gıda": seed_food_defaults(conn),
        "referans değeri": seed_references(conn),
        "etkileşim kuralı": seed_rules(conn),
        "etiket özelliği": seed_label_tags(conn),
        "etiket eşiği": seed_thresholds(conn),
        "sağlık durumu": seed_conditions(conn),
        "gıda etiket eşleşmesi": seed_food_label_tags(conn),
        "katkı görevi": seed_label_functions(conn),
        "etiket içeriği": seed_label_ingredients(conn),
    }
    conn.execute(f"PRAGMA user_version = {seed_version()}")
    return counts


def seed_version() -> int:
    checksum = 0
    for name in SEED_FILES:
        text = (SEED_DIR / name).read_text(encoding="utf-8")
        checksum = zlib.crc32(text.encode("utf-8"), checksum)
    return checksum & 0x7FFFFFFF


def stored_seed_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]
