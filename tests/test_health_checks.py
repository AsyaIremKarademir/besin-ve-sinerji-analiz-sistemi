from __future__ import annotations

import pytest

from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, MealItem, UserProfile
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import seed_all
from besin_sinerji.nutrition.calculation import calculate_meal
from besin_sinerji.nutrition.comparison import compare_meal
from besin_sinerji.rules.checks import (
    check_allergies,
    check_diet_pattern,
    check_upper_limits,
    run_checks,
)


def _profile(**changes):
    values = dict(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active")
    values.update(changes)
    return UserProfile(**values)


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    create_schema(connection)
    seed_all(connection)
    yield connection
    connection.close()


def _meal(conn, *foods):
    items = []
    for name, grams in foods:
        food = repo.get_food_by_name(conn, name)
        items.append(MealItem(food.food_id, name, "given", 1.0, grams, food_name=name))
    return calculate_meal(conn, items)


def test_no_allergy_no_warning(conn):
    meal = _meal(conn, ("beyaz ekmek", 50))

    assert check_allergies(conn, meal.items, _profile()) == []


def test_gluten_allergy_is_high(conn):
    meal = _meal(conn, ("beyaz ekmek", 50), ("elma", 150))
    warnings = check_allergies(conn, meal.items, _profile(allergies=(Allergy("gluten"),)))

    assert len(warnings) == 1
    assert warnings[0].severity == "high"
    assert warnings[0].foods == ("beyaz ekmek",)
    assert "gluten" in warnings[0].message


def test_lactose_intolerance_is_medium(conn):
    meal = _meal(conn, ("yoğurt", 150))
    warnings = check_allergies(conn, meal.items, _profile(allergies=(Allergy("lactose", "intolerance"),)))

    assert [w.severity for w in warnings] == ["medium"]
    assert "intolerans" in warnings[0].message


def test_may_contain_is_softer(conn):
    food_id = next(
        fid
        for fid, allergens in repo.get_allergens_for_foods(conn, [f.food_id for f in repo.list_foods(conn)]).items()
        if allergens.get("gluten") == "may_contain"
    )
    food = repo.get_food(conn, food_id)
    meal = _meal(conn, (food.name, 100))
    warnings = check_allergies(conn, meal.items, _profile(allergies=(Allergy("gluten"),)))

    assert warnings[0].severity == "medium"
    assert "içerebilir" in warnings[0].message


def test_vegetarian_meat_conflict(conn):
    meal = _meal(conn, ("sucuk", 30), ("yoğurt", 100))

    warnings = check_diet_pattern(conn, meal.items, _profile(diet_pattern="vegetarian"))

    assert warnings[0].foods == ("sucuk",)


def test_vegan_dairy_conflict_and_pescatarian_fish(conn):
    meal = _meal(conn, ("somon", 100), ("yoğurt", 100))

    vegan = check_diet_pattern(conn, meal.items, _profile(diet_pattern="vegan"))
    pescatarian = check_diet_pattern(conn, meal.items, _profile(diet_pattern="pescatarian"))

    assert set(vegan[0].foods) == {"somon", "yoğurt"}
    assert pescatarian == []


def test_omnivore_has_no_diet_warning(conn):
    meal = _meal(conn, ("sucuk", 30))

    assert check_diet_pattern(conn, meal.items, _profile()) == []


def test_sodium_above_cdrr(conn):
    profile = _profile()
    meal = _meal(conn, ("tuz", 10))
    comparison = compare_meal(conn, meal, profile)

    warnings = check_upper_limits(comparison)

    assert [w.code for w in warnings] == ["sodium"]
    assert "CDRR" in warnings[0].message


def test_run_checks_sorts_by_severity(conn):
    profile = _profile(diet_pattern="vegan", allergies=(Allergy("gluten"),))
    meal = _meal(conn, ("tuz", 10), ("beyaz ekmek", 50), ("yoğurt", 100))
    result = run_checks(conn, meal.items, profile, compare_meal(conn, meal, profile))

    assert result.has_high
    assert [w.kind for w in result.warnings] == ["allergy", "diet", "upper_limit"]
