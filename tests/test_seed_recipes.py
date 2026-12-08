from __future__ import annotations

import json
import sqlite3

import pytest

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data import food_repository as repo
from besin_sinerji.data import recipe_repository as recipes
from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import NutrientValue
from besin_sinerji.data.schema import FOOD_CATEGORIES, table_names
from besin_sinerji.data.seed import (
    RECIPE_SOURCE,
    SeedError,
    load_json,
    seed_foods,
    seed_nutrients,
    seed_recipes,
    seed_sources,
    seed_turkomp_foods,
)

RECIPES = load_json(SEED_DIR / "recipes.json")
FOODS = load_json(SEED_DIR / "foods.json") + load_json(SEED_DIR / "turkomp_foods.json")
FOOD_NAMES = {f["name"] for f in FOODS}


def _value(amount):
    status = "missing" if amount is None else "measured"
    return NutrientValue("iron", "Demir", "mg", amount, status)


@pytest.fixture
def catalog(db):
    seed_nutrients(db)
    seed_sources(db)
    seed_foods(db)
    seed_turkomp_foods(db)
    return db


@pytest.fixture
def seeded(catalog):
    seed_recipes(catalog)
    return catalog


def _write(tmp_path, records):
    path = tmp_path / "recipes.json"
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    return path


def test_recipe_tables_are_created(db):
    assert {"Recipe", "RecipeIngredient"} <= table_names(db)


def test_recipe_file_is_valid():
    names = [r["name"] for r in RECIPES]

    assert len(RECIPES) >= 60
    assert len(names) == len(set(names))
    assert not set(names) & FOOD_NAMES
    for recipe in RECIPES:
        assert recipe["category"] in FOOD_CATEGORIES
        assert set(recipe["ingredients"]) <= FOOD_NAMES
        assert all(g > 0 for g in recipe["ingredients"].values())
        assert recipe["portions"] and all(g > 0 for g in recipe["portions"].values())


def test_recipe_terms_do_not_collide_with_catalog():
    catalog_terms = {t for f in FOODS for t in [f["name"], *f["aliases"]]}
    recipe_terms = [t for r in RECIPES for t in [r["name"], *r["aliases"]]]

    assert len(recipe_terms) == len(set(recipe_terms))
    assert not set(recipe_terms) & catalog_terms


def test_combine_nutrients_uses_weighted_average():
    parts = [("a", 300, {"iron": _value(3.0)}), ("b", 100, {"iron": _value(1.0)})]

    assert recipes.combine_nutrients(parts, 400, ["iron"])["iron"].amount == 2.5
    assert recipes.combine_nutrients(parts, 200, ["iron"])["iron"].amount == 5.0


def test_small_missing_share_gives_partial_value():
    parts = [("a", 300, {"iron": _value(3.0)}), ("b", 20, {"iron": _value(None)})]

    value = recipes.combine_nutrients(parts, 320, ["iron"])["iron"]

    assert value.amount == pytest.approx(900 / 320, abs=1e-3)
    assert value.excluded == ("b",)
    assert value.is_partial


def test_large_missing_share_keeps_value_missing():
    parts = [("a", 300, {"iron": _value(3.0)}), ("b", 100, {"iron": _value(None)})]

    value = recipes.combine_nutrients(parts, 400, ["iron"])["iron"]

    assert value.amount is None
    assert not value.is_partial
    assert recipes.combine_nutrients([("a", 300, {})], 300, ["iron"])["iron"].amount is None


def test_combine_nutrients_rejects_zero_yield():
    with pytest.raises(ValueError):
        recipes.combine_nutrients([], 0, ["iron"])


def test_combine_allergens_prefers_contains():
    merged = recipes.combine_allergens(
        [{"gluten": "may_contain"}, {"gluten": "contains", "milk": "may_contain"}, {}]
    )

    assert merged == {"gluten": "contains", "milk": "may_contain"}


def test_seed_recipes_loads_dishes(seeded):
    ids = recipes.list_recipe_ids(seeded)

    assert len(ids) == len(RECIPES)
    assert len(repo.list_foods(seeded)) == len(FOODS) + len(RECIPES)
    assert {repo.get_food(seeded, i).source for i in ids} == {RECIPE_SOURCE}


def test_lentil_soup_matches_hand_calculation(seeded):
    record = next(r for r in RECIPES if r["name"] == "mercimek çorbası")
    total = sum(record["ingredients"].values())
    expected = sum(
        grams * repo.get_food_nutrients(seeded, repo.get_food_by_name(seeded, name).food_id)["iron"].amount_per_100g / 100
        for name, grams in record["ingredients"].items()
    ) / total * 100

    soup = repo.get_food_by_name(seeded, "mercimek çorbası")
    values = repo.get_food_nutrients(seeded, soup.food_id)

    assert values["iron"].amount_per_100g == pytest.approx(expected, abs=1e-3)
    assert values["iron"].status == "estimated"
    assert "Tarif" in values["iron"].source_note


def test_recipe_is_stored_with_ingredients(seeded):
    soup = repo.get_food_by_name(seeded, "mercimek çorbası")

    recipe = recipes.get_recipe(seeded, soup.food_id)

    assert recipe.ingredients[0].name == "su"
    assert {i.name for i in recipe.ingredients} >= {"mercimek", "soğan", "tereyağı"}
    assert recipe.yield_g == recipe.total_ingredient_g


def test_missing_values_in_main_ingredient_stay_missing(seeded):
    manti = repo.get_food_by_name(seeded, "mantı")
    values = repo.get_food_nutrients(seeded, manti.food_id)

    assert values["vitamin_c"].is_missing
    assert values["energy"].status == "estimated"


def test_minor_ingredient_without_value_is_noted(seeded):
    kisir = repo.get_food_by_name(seeded, "kısır")
    vitamin_c = repo.get_food_nutrients(seeded, kisir.food_id)["vitamin_c"]

    assert vitamin_c.amount_per_100g > 0
    assert vitamin_c.status == "estimated"
    assert "nar ekşisi" in vitamin_c.source_note
    assert "biber salçası" in vitamin_c.source_note


def test_dish_inherits_allergens_and_tags(seeded):
    manti = repo.get_food_by_name(seeded, "mantı")
    ispanak = repo.get_food_by_name(seeded, "ıspanak yemeği")

    allergens = repo.get_allergens_for_foods(seeded, [manti.food_id])[manti.food_id]
    tags = repo.get_tags_for_foods(seeded, [ispanak.food_id])[ispanak.food_id]

    assert {"gluten", "egg", "milk"} <= set(allergens)
    assert {"oxalate", "nonheme_iron"} <= tags


def test_dish_is_found_by_alias(seeded):
    assert [f.name for f in repo.find_foods(seeded, "köfte")] == ["ızgara köfte"]
    assert [f.name for f in repo.find_foods(seeded, "yoğurt çorbası")] == ["yayla çorbası"]


def test_recipe_can_use_turkomp_ingredient(seeded):
    soup = repo.get_food_by_name(seeded, "tarhana çorbası")

    recipe = recipes.get_recipe(seeded, soup.food_id)

    assert "tarhana" in {i.name for i in recipe.ingredients}
    assert repo.get_food_by_name(seeded, "tarhana").source == "TürKomp"


def test_seeding_recipes_twice_is_stable(seeded):
    before = seeded.execute("SELECT COUNT(*) FROM RecipeIngredient").fetchone()[0]

    seed_recipes(seeded)

    assert seeded.execute("SELECT COUNT(*) FROM RecipeIngredient").fetchone()[0] == before
    assert len(recipes.list_recipe_ids(seeded)) == len(RECIPES)


def test_ingredient_used_in_recipe_cannot_be_deleted(seeded):
    mercimek = repo.get_food_by_name(seeded, "mercimek")

    assert recipes.recipes_using(seeded, mercimek.food_id)
    with pytest.raises(sqlite3.IntegrityError):
        seeded.execute("DELETE FROM Food WHERE food_id = ?", (mercimek.food_id,))


def test_deleting_dish_removes_recipe(seeded):
    soup = repo.get_food_by_name(seeded, "mercimek çorbası")

    seeded.execute("DELETE FROM Food WHERE food_id = ?", (soup.food_id,))

    assert not recipes.is_recipe(seeded, soup.food_id)
    with pytest.raises(NotFoundError):
        recipes.get_recipe(seeded, soup.food_id)


def test_recipe_cannot_contain_itself(seeded):
    soup = repo.get_food_by_name(seeded, "mercimek çorbası")

    with pytest.raises(sqlite3.IntegrityError):
        recipes.set_recipe(seeded, soup.food_id, {soup.food_id: 100})


def test_seed_recipes_requires_catalog(db):
    seed_nutrients(db)

    with pytest.raises(SeedError, match="seed_foods"):
        seed_recipes(db)


def test_unknown_ingredient_is_rejected(catalog, tmp_path):
    path = _write(
        tmp_path,
        [{"name": "keşkek", "category": "yemek", "aliases": [], "portions": {"kase": 250}, "ingredients": {"keşkeklik buğday": 50}}],
    )

    with pytest.raises(SeedError, match="keşkeklik buğday"):
        seed_recipes(catalog, path)


def test_recipe_cannot_use_another_recipe(seeded, tmp_path):
    path = _write(
        tmp_path,
        [{"name": "çorba menüsü", "category": "yemek", "aliases": [], "portions": {"porsiyon": 300}, "ingredients": {"mercimek çorbası": 250, "beyaz ekmek": 50}}],
    )

    with pytest.raises(SeedError, match="başka bir tarif"):
        seed_recipes(seeded, path)


def test_recipe_cannot_overwrite_catalog_food(catalog, tmp_path):
    path = _write(
        tmp_path,
        [{"name": "ayran", "category": "yemek", "aliases": [], "portions": {"bardak": 200}, "ingredients": {"yoğurt": 100, "su": 100}}],
    )

    with pytest.raises(SeedError, match="tarif olmayan"):
        seed_recipes(catalog, path)


def test_explicit_yield_concentrates_values(catalog, tmp_path):
    path = _write(
        tmp_path,
        [{"name": "deneme sosu", "category": "yemek", "aliases": [], "portions": {"porsiyon": 100}, "ingredients": {"mercimek": 200}, "yield_g": 100}],
    )
    seed_recipes(catalog, path)

    sauce = repo.get_food_by_name(catalog, "deneme sosu")
    mercimek = repo.get_food_by_name(catalog, "mercimek")

    assert repo.get_food_nutrients(catalog, sauce.food_id)["iron"].amount_per_100g == pytest.approx(
        repo.get_food_nutrients(catalog, mercimek.food_id)["iron"].amount_per_100g * 2
    )
