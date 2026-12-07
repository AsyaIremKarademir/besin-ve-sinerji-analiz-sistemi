from __future__ import annotations

import sqlite3

import pytest

from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.schema import table_names
from besin_sinerji.data.seed import seed_sources

USDA = "USDA FoodData Central"


@pytest.fixture
def food(db):
    seed_sources(db)
    return repo.add_food(db, "mercimek", "baklagil", USDA)


def test_detail_tables_are_created(db):
    assert {"FoodPortion", "FoodTag", "FoodAllergen"} <= table_names(db)


def test_portions_are_cleaned_and_sorted(db, food):
    repo.set_portions(db, food, {"Kase": 200, "yemek  kaşığı": 20})

    assert repo.get_portions(db, food) == {"yemek kaşığı": 20.0, "kase": 200.0}


def test_set_portions_replaces_previous(db, food):
    repo.set_portions(db, food, {"kase": 200})
    repo.set_portions(db, food, {"porsiyon": 180})

    assert repo.get_portions(db, food) == {"porsiyon": 180.0}


@pytest.mark.parametrize("grams", [0, -5])
def test_portion_grams_must_be_positive(db, food, grams):
    with pytest.raises(sqlite3.IntegrityError):
        repo.set_portions(db, food, {"kase": grams})


def test_tags_need_known_tag_and_source(db, food):
    repo.set_tags(db, food, {"nonheme_iron": 1, "phytate": 6})

    assert repo.get_tags_for_foods(db, [food]) == {food: {"nonheme_iron", "phytate"}}
    with pytest.raises(sqlite3.IntegrityError):
        repo.set_tags(db, food, {"gluten_free": 1})
    with pytest.raises(sqlite3.IntegrityError):
        repo.set_tags(db, food, {"phytate": 99})


def test_find_foods_by_tag(db, food):
    cay = repo.add_food(db, "çay", "icecek", USDA)
    repo.set_tags(db, food, {"nonheme_iron": 1})
    repo.set_tags(db, cay, {"polyphenol": 1})

    assert [f.name for f in repo.find_foods_by_tag(db, "polyphenol")] == ["çay"]


def test_allergens_with_certainty(db, food):
    yulaf = repo.add_food(db, "yulaf", "tahil", USDA)
    repo.set_allergens(db, yulaf, {"gluten": "may_contain"})

    result = repo.get_allergens_for_foods(db, [food, yulaf])

    assert result == {food: {}, yulaf: {"gluten": "may_contain"}}


@pytest.mark.parametrize("allergens", [{"çikolata": "contains"}, {"gluten": "belki"}])
def test_invalid_allergens_are_rejected(db, food, allergens):
    with pytest.raises(sqlite3.IntegrityError):
        repo.set_allergens(db, food, allergens)


def test_details_are_deleted_with_food(db, food):
    repo.set_portions(db, food, {"kase": 200})
    repo.set_tags(db, food, {"nonheme_iron": 1})
    repo.set_allergens(db, food, {"gluten": "may_contain"})

    db.execute("DELETE FROM Food WHERE food_id = ?", (food,))

    for table in ("FoodPortion", "FoodTag", "FoodAllergen"):
        assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_upsert_food_keeps_id_and_updates_fields(db):
    first = repo.upsert_food(db, "Ayran", "sut_urunu", "Türetilmiş tahmin")
    second = repo.upsert_food(db, "ayran", "sut_urunu", USDA, source_ref="123")

    assert first == second
    assert repo.get_food(db, first).source_ref == "123"


def test_set_aliases_replaces_and_deduplicates(db, food):
    repo.set_aliases(db, food, ["kırmızı mercimek"])
    repo.set_aliases(db, food, ["Yeşil Mercimek", "yeşil mercimek"])

    assert repo.get_aliases(db, food) == ["yeşil mercimek"]


def test_bulk_lookups_with_no_ids(db):
    assert repo.get_tags_for_foods(db, []) == {}
    assert repo.get_allergens_for_foods(db, []) == {}
