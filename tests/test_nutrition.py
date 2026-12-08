from __future__ import annotations

import json

import pytest

from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import MealItem, NutrientReference, UserProfile
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import seed_all
from besin_sinerji.nutrition.calculation import NutrientTotal, calculate_meal, combine_meals, scale
from besin_sinerji.nutrition.comparison import compare_meal, compare_nutrient, percent, summary_dict
from besin_sinerji.profile.energy import estimate_energy

PROFILE = UserProfile(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active")


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    create_schema(connection)
    seed_all(connection)
    yield connection
    connection.close()


def _item(conn, name, grams, status="estimated"):
    food = repo.get_food_by_name(conn, name)
    if grams is None:
        status = "unknown"
    return MealItem(food.food_id, name, status, 1.0, grams, food_name=name)


def _ref(ref_type, amount, applies_to="total_intake", note=None):
    return NutrientReference("x", ref_type, amount, "mg", "female", "none", 19, 30, applies_to, 16, note)


def _total(amount, missing=()):
    return NutrientTotal("iron", "Demir", "mg", amount, "measured", missing)


def test_scale():
    assert scale(10.0, 250) == 25.0
    assert scale(None, 250) is None


def test_meal_total_matches_hand_calculation(conn):
    lentil = repo.get_food_by_name(conn, "mercimek")
    iron = repo.get_food_nutrients(conn, lentil.food_id)["iron"].amount_per_100g
    bread = repo.get_food_by_name(conn, "beyaz ekmek")
    bread_iron = repo.get_food_nutrients(conn, bread.food_id)["iron"].amount_per_100g

    meal = calculate_meal(conn, [_item(conn, "mercimek", 200), _item(conn, "beyaz ekmek", 50)])

    assert meal.totals["iron"].amount == pytest.approx(iron * 2 + bread_iron / 2, abs=1e-3)
    assert meal.total_g == 250.0
    assert [i.label for i in meal.items] == ["mercimek", "beyaz ekmek"]
    assert meal.items[0].values["iron"] == pytest.approx(iron * 2, abs=1e-3)


def test_unknown_portion_is_excluded_not_guessed(conn):
    meal = calculate_meal(conn, [_item(conn, "mercimek", 200), _item(conn, "çay", None)])

    assert meal.excluded_items == ("çay",)
    assert len(meal.items) == 1
    assert not meal.is_complete


def test_missing_value_gives_partial_total(conn):
    meal = calculate_meal(conn, [_item(conn, "mercimek", 100), _item(conn, "sucuk", 50)])
    vitamin_a = meal.totals["vitamin_a"]

    assert vitamin_a.missing_items == ("sucuk",)
    assert vitamin_a.is_partial
    assert vitamin_a.amount is not None


def test_all_missing_value_stays_missing(conn):
    meal = calculate_meal(conn, [_item(conn, "sucuk", 50)])

    assert meal.totals["vitamin_a"].is_missing
    assert meal.totals["vitamin_a"].status == "missing"


def test_status_reflects_sources(conn):
    measured = calculate_meal(conn, [_item(conn, "mercimek", 100)])
    mixed = calculate_meal(conn, [_item(conn, "mercimek", 100), _item(conn, "mercimek çorbası", 250)])

    assert measured.totals["iron"].status == "measured"
    assert mixed.totals["iron"].status == "estimated"


def test_combine_meals_sums_totals(conn):
    a = calculate_meal(conn, [_item(conn, "mercimek", 100)])
    b = calculate_meal(conn, [_item(conn, "sucuk", 50), _item(conn, "çay", None)])

    day = combine_meals([a, b])

    assert day.totals["iron"].amount == pytest.approx(a.totals["iron"].amount + b.totals["iron"].amount, abs=1e-3)
    assert day.totals["vitamin_a"].amount == a.totals["vitamin_a"].amount
    assert day.totals["vitamin_a"].missing_items == ("sucuk",)
    assert day.excluded_items == ("çay",)


def test_percent():
    assert percent(9, 18) == 50.0
    assert percent(None, 18) is None
    assert percent(5, None) is None


def test_compare_nutrient_uses_rda_and_ul():
    result = compare_nutrient(_total(9.0), {"RDA": _ref("RDA", 18), "UL": _ref("UL", 45)}, PROFILE)

    assert (result.target_type, result.percent_of_target) == ("RDA", 50.0)
    assert (result.upper_type, result.percent_of_upper) == ("UL", 20.0)
    assert result.flags == ()
    assert result.source_ids == (16,)


def test_above_upper_limit_is_flagged():
    assert "above_ul" in compare_nutrient(_total(50.0), {"UL": _ref("UL", 45)}, PROFILE).flags
    assert "above_cdrr" in compare_nutrient(_total(2500.0), {"CDRR": _ref("CDRR", 2300)}, PROFILE).flags


def test_supplement_only_limit_is_not_compared():
    result = compare_nutrient(_total(500.0), {"RDA": _ref("RDA", 310), "UL": _ref("UL", 350, "supplement_only")}, PROFILE)

    assert result.upper_type is None
    assert "above_ul" not in result.flags
    assert any("takviye" in n for n in result.notes)


def test_partial_and_missing_flags():
    assert "partial" in compare_nutrient(_total(3.0, ("sucuk",)), {"RDA": _ref("RDA", 18)}, PROFILE).flags
    missing = compare_nutrient(_total(None, ("sucuk",)), {"RDA": _ref("RDA", 18)}, PROFILE)
    assert "missing" in missing.flags
    assert missing.percent_of_target is None


def test_vegetarian_iron_target_is_raised():
    vegetarian = UserProfile(**{**PROFILE.__dict__, "diet_pattern": "vegetarian"})

    result = compare_nutrient(_total(9.0), {"RDA": _ref("RDA", 18)}, vegetarian)

    assert result.target_amount == 32.4
    assert any("1,8" in n for n in result.notes)


def test_compare_meal_with_profile(conn):
    meal = calculate_meal(conn, [_item(conn, "mercimek çorbası", 250), _item(conn, "tam buğday ekmeği", 50), _item(conn, "çay", None)])

    result = compare_meal(conn, meal, PROFILE, estimate_energy(PROFILE))

    assert "energy" not in result.nutrients
    assert result.nutrients["protein"].target_type == "RDA_PER_KG"
    assert result.nutrients["protein"].target_amount == 48.0
    assert result.nutrients["iron"].target_amount == 18.0
    assert result.energy.percent_of_mid == pytest.approx(meal.totals["energy"].amount / estimate_energy(PROFILE).kcal_mid * 100, abs=0.1)
    assert {m.code for m in result.macros} == {"protein", "carbohydrate", "fat"}
    assert sum(m.percent_of_energy for m in result.macros) == pytest.approx(100, abs=0.2)
    assert any("Miktarını yazmadığın için" in n and "çay" in n for n in result.notes)


def test_pregnancy_uses_own_references(conn):
    pregnant = UserProfile(**{**PROFILE.__dict__, "life_stage": "pregnant"})
    meal = calculate_meal(conn, [_item(conn, "mercimek", 100)])

    assert compare_meal(conn, meal, pregnant).nutrients["iron"].target_amount == 27.0


def test_invalid_scope_is_rejected(conn):
    meal = calculate_meal(conn, [_item(conn, "mercimek", 100)])

    with pytest.raises(ValueError):
        compare_meal(conn, meal, PROFILE, scope="week")


def test_summary_is_json_ready(conn):
    meal = calculate_meal(conn, [_item(conn, "mercimek çorbası", 250), _item(conn, "sucuk", 40)])
    comparison = compare_meal(conn, meal, PROFILE, estimate_energy(PROFILE))

    summary = json.loads(json.dumps(summary_dict(meal, comparison), ensure_ascii=False))

    assert summary["scope"] == "meal"
    assert summary["nutrients"]["vitamin_a"]["missing_items"] == ["sucuk"]
    assert summary["energy"]["kcal_min"] == estimate_energy(PROFILE).kcal_min
