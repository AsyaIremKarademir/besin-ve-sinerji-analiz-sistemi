from __future__ import annotations

import json

import pytest

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.schema import ALLERGEN_CERTAINTIES, ALLERGENS, FOOD_CATEGORIES, FOOD_TAGS
from besin_sinerji.data.seed import SeedError, load_json, seed_foods, seed_nutrients, seed_sources

FOODS = load_json(SEED_DIR / "foods.json")
NUTRIENT_CODES = {n["code"] for n in load_json(SEED_DIR / "nutrients.json")}
SOURCE_IDS = {s["source_id"] for s in load_json(SEED_DIR / "sources.json")}
INTENDED_AMBIGUOUS_ALIASES = {
    "biber",
    "ciğer",
    "fasulye",
    "fıstık",
    "kabak",
    "kahve",
    "lahana",
    "nane",
    "peynir",
    "pilav",
    "tavuk",
    "çekirdek",
}


@pytest.fixture
def seeded(db):
    seed_nutrients(db)
    seed_sources(db)
    seed_foods(db)
    return db


def test_catalog_is_large_and_has_unique_names():
    names = [f["name"] for f in FOODS]

    assert len(FOODS) >= 300
    assert len(names) == len(set(names))


def test_every_category_except_dishes_is_represented():
    assert {f["category"] for f in FOODS} == set(FOOD_CATEGORIES) - {"yemek"}


@pytest.mark.parametrize("food", FOODS, ids=[f["name"] for f in FOODS])
def test_catalog_record_is_valid(food):
    assert food["category"] in FOOD_CATEGORIES
    assert set(food["tags"]) <= set(FOOD_TAGS)
    assert set(food["tags"].values()) <= SOURCE_IDS
    assert set(food["allergens"]) <= set(ALLERGENS)
    assert set(food["allergens"].values()) <= set(ALLERGEN_CERTAINTIES)
    assert food["portions"] and all(g > 0 for g in food["portions"].values())
    assert set(food["nutrients"]) == NUTRIENT_CODES
    assert food["nutrients"]["energy"] is not None
    if food["usda_description"]:
        assert food["fdc_id"].isdigit()
        assert food["status"] == "measured"
    else:
        assert food["derived_from"] and food["status"] == "estimated" and food["note"]


def test_only_intended_aliases_are_ambiguous():
    owners: dict[str, set[str]] = {}
    for food in FOODS:
        for term in [food["name"], *food["aliases"]]:
            owners.setdefault(term, set()).add(food["name"])

    ambiguous = {term for term, names in owners.items() if len(names) > 1}

    assert ambiguous == INTENDED_AMBIGUOUS_ALIASES


def test_seed_foods_loads_catalog(seeded):
    assert len(repo.list_foods(seeded)) == len(FOODS)


def test_lentil_values_come_from_usda(seeded):
    mercimek = repo.get_food_by_name(seeded, "mercimek")
    values = repo.get_food_nutrients(seeded, mercimek.food_id)

    assert mercimek.source_ref == "172421"
    assert values["energy"].amount_per_100g == 116
    assert values["iron"].amount_per_100g == 3.33
    assert values["iron"].status == "measured"
    assert "SR Legacy" in values["iron"].source_note


def test_heme_and_nonheme_iron_are_separated(seeded):
    heme = {f.name for f in repo.find_foods_by_tag(seeded, "heme_iron")}
    nonheme = {f.name for f in repo.find_foods_by_tag(seeded, "nonheme_iron")}

    assert {"dana kıyma", "somon", "tavuk göğsü"} <= heme
    assert {"mercimek", "ıspanak", "yumurta"} <= nonheme
    assert not heme & nonheme


def test_missing_usda_values_stay_missing(seeded):
    missing = seeded.execute(
        "SELECT COUNT(*) FROM FoodNutrient WHERE status = 'missing'"
    ).fetchone()[0]
    zero_as_missing = seeded.execute(
        "SELECT COUNT(*) FROM FoodNutrient WHERE status = 'missing' AND amount_per_100g IS NOT NULL"
    ).fetchone()[0]

    assert missing > 0
    assert zero_as_missing == 0


def test_every_food_has_all_nutrients_with_missing_marked(seeded):
    for food in repo.list_foods(seeded):
        values = repo.get_food_nutrients(seeded, food.food_id)
        assert set(values) == NUTRIENT_CODES
        assert all((v.status == "missing") == v.is_missing for v in values.values())


def test_derived_food_is_estimated(seeded):
    ayran = repo.get_food_by_name(seeded, "ayran")
    yogurt = repo.get_food_by_name(seeded, "yoğurt")
    ayran_values = repo.get_food_nutrients(seeded, ayran.food_id)
    yogurt_values = repo.get_food_nutrients(seeded, yogurt.food_id)

    assert ayran.source == "Türetilmiş tahmin"
    assert ayran_values["calcium"].status == "estimated"
    assert ayran_values["calcium"].amount_per_100g == pytest.approx(
        yogurt_values["calcium"].amount_per_100g * 0.5
    )


def test_ambiguous_aliases_return_candidates(seeded):
    assert {f.name for f in repo.find_foods(seeded, "pilav")} == {"bulgur", "pirinç pilavı"}
    assert {f.name for f in repo.find_foods(seeded, "peynir")} == {"beyaz peynir", "kaşar peyniri"}
    assert {f.name for f in repo.find_foods(seeded, "fıstık")} == {"yer fıstığı", "antep fıstığı"}
    assert [f.name for f in repo.find_foods(seeded, "ekmek")] == ["beyaz ekmek"]


def test_rule_components_are_tagged(seeded):
    assert {f.name for f in repo.find_foods_by_tag(seeded, "polyphenol")} == {
        "çay",
        "yeşil çay",
        "filtre kahve",
        "espresso",
        "hazır kahve",
    }
    assert {f.name for f in repo.find_foods_by_tag(seeded, "oxalate")} == {
        "ıspanak",
        "haşlanmış ıspanak",
        "kara lahana",
        "tatlı patates",
    }
    assert {f.name for f in repo.find_foods_by_tag(seeded, "piperine")} == {"karabiber"}
    phytate = {f.name for f in repo.find_foods_by_tag(seeded, "phytate")}
    assert {"mercimek", "nohut", "bulgur"} <= phytate


def test_allergens_for_scenario_e(seeded):
    findik = repo.get_food_by_name(seeded, "fındık")
    yulaf = repo.get_food_by_name(seeded, "yulaf")

    allergens = repo.get_allergens_for_foods(seeded, [findik.food_id, yulaf.food_id])

    assert allergens[findik.food_id] == {"tree_nut": "contains"}
    assert allergens[yulaf.food_id] == {"gluten": "may_contain"}


def test_portions_are_loaded(seeded):
    cay = repo.get_food_by_name(seeded, "çay")

    assert repo.get_portions(seeded, cay.food_id)["çay bardağı"] == 100


def test_seeding_foods_twice_is_stable(seeded):
    before = seeded.execute("SELECT COUNT(*) FROM FoodNutrient").fetchone()[0]

    seed_foods(seeded)

    assert seeded.execute("SELECT COUNT(*) FROM FoodNutrient").fetchone()[0] == before
    assert len(repo.list_foods(seeded)) == len(FOODS)


def test_seed_foods_requires_nutrient_dictionary(db):
    with pytest.raises(SeedError, match="sözlüğü"):
        seed_foods(db)


def test_seed_foods_rejects_food_without_values(db, tmp_path):
    seed_nutrients(db)
    record = {k: v for k, v in FOODS[0].items() if k != "nutrients"}
    path = tmp_path / "foods.json"
    path.write_text(json.dumps([record], ensure_ascii=False), encoding="utf-8")

    with pytest.raises(SeedError, match="fetch_usda_foods"):
        seed_foods(db, path)
