from __future__ import annotations

import pytest

from besin_sinerji.assistant.tools import search_foods
from besin_sinerji.data import food_repository as repo
from besin_sinerji.data import recipe_repository as recipes
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import RECIPE_SOURCE, seed_all
from besin_sinerji.text.matching import FoodIndex
from besin_sinerji.text.parser import parse_meal

TURKOMP_SNACKS = (
    "bisküvi",
    "kraker",
    "patates cipsi",
    "gofret",
    "sütlü çikolata",
    "piliç sosis",
    "dana salam",
    "eritme peyniri",
    "kaymak",
    "lavaş",
    "mısır gevreği",
    "şeftali suyu",
)
EVERYDAY_RECIPES = (
    "peynirli poğaça",
    "açma",
    "boyoz",
    "kaşarlı tost",
    "karışık tost",
    "kumpir",
    "tavuk dürüm",
    "çiğ köfte",
    "acuka",
)


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    create_schema(connection)
    seed_all(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def index(conn):
    return FoodIndex.from_connection(conn)


def _names(index, text):
    return {i.food_name: i for i in parse_meal(index, text).items}


@pytest.mark.parametrize("name", TURKOMP_SNACKS)
def test_packaged_foods_come_from_turkomp_measurements(conn, name):
    food = repo.get_food_by_name(conn, name)
    energy = repo.get_food_nutrients(conn, food.food_id)["energy"]

    assert food.source == "TürKomp"
    assert energy.status == "measured" and energy.amount_per_100g > 0


@pytest.mark.parametrize("name", ["patates kızartması", "hamburger", "pizza"])
def test_fast_food_comes_from_usda(conn, name):
    food = repo.get_food_by_name(conn, name)

    assert food.source == "USDA FoodData Central"
    assert food.source_ref.isdigit()


@pytest.mark.parametrize("name", EVERYDAY_RECIPES)
def test_everyday_dishes_are_estimated_recipes(conn, name):
    food = repo.get_food_by_name(conn, name)
    values = repo.get_food_nutrients(conn, food.food_id)

    assert food.source == RECIPE_SOURCE
    assert recipes.is_recipe(conn, food.food_id)
    assert values["energy"].status == "estimated"
    assert repo.get_portions(conn, food.food_id)


def test_pogaca_sodium_skips_ingredient_without_value(conn):
    pogaca = repo.get_food_by_name(conn, "peynirli poğaça")
    recipe = recipes.get_recipe(conn, pogaca.food_id)
    ingredients = {i.name: i.grams for i in recipe.ingredients}
    sodium = {
        name: repo.get_food_nutrients(conn, repo.get_food_by_name(conn, name).food_id)["sodium"].amount_per_100g
        for name in ingredients
    }
    expected = sum(ingredients[n] * (sodium[n] or 0) / 100 for n in ingredients) / sum(ingredients.values()) * 100
    value = repo.get_food_nutrients(conn, pogaca.food_id)["sodium"]

    assert sodium["kabartma tozu"] is None
    assert value.amount_per_100g == pytest.approx(expected, abs=1e-3)
    assert "kabartma tozu" in value.source_note
    assert {"gluten", "milk", "egg"} <= set(repo.get_allergens_for_foods(conn, [pogaca.food_id])[pogaca.food_id])


def test_breakfast_with_everyday_foods_is_parsed(index):
    items = _names(index, "kahvaltıda yarım poğaça, bir kaşarlı tost ve bir kutu meyve suyu")

    assert set(items) == {"peynirli poğaça", "kaşarlı tost", "şeftali suyu"}
    assert items["peynirli poğaça"].amount_g == 35.0
    assert items["şeftali suyu"].amount_g == 200.0


def test_snack_with_packaged_foods_is_parsed(index):
    items = _names(index, "akşam bir küçük paket cips, 2 sosis ve 3 adet bisküvi")

    assert items["patates cipsi"].amount_g == 35.0
    assert items["piliç sosis"].amount_g == 40.0
    assert items["bisküvi"].amount_g == 21.0


@pytest.mark.parametrize(
    "term, name",
    [
        ("poğaça", "peynirli poğaça"),
        ("tost", "kaşarlı tost"),
        ("dürüm", "tavuk dürüm"),
        ("cips", "patates cipsi"),
        ("kraker", "kraker"),
        ("kaymak", "kaymak"),
        ("çikolata", "sütlü çikolata"),
        ("lavaş", "lavaş"),
    ],
)
def test_common_words_point_to_one_food(conn, term, name):
    assert [f.name for f in repo.find_foods(conn, term)] == [name]


def test_assistant_search_finds_pogaca(index):
    assert search_foods(index, "poğaça")[0]["ad"] == "peynirli poğaça"
