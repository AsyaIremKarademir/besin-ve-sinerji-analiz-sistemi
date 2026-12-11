from __future__ import annotations

import pytest

from besin_sinerji.data import food_repository as repo
from besin_sinerji.data import rule_repository
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import InteractionRule, MealItem, UserProfile
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import seed_all
from besin_sinerji.nutrition.calculation import calculate_meal
from besin_sinerji.nutrition.comparison import compare_meal
from besin_sinerji.rules.engine import (
    RuleContext,
    evaluate_rule,
    evaluate_rules,
    nutrient_threshold,
)

PROFILE = UserProfile(age=30, sex="male", height_cm=178.0, weight_kg=75.0, activity_level="active")


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    create_schema(connection)
    seed_all(connection)
    yield connection
    connection.close()


def _item(conn, name, grams):
    food = repo.get_food_by_name(conn, name)
    return MealItem(food.food_id, name, "given", 1.0, grams, food_name=name)


def _evaluate(conn, foods, profile=PROFILE):
    meal = calculate_meal(conn, [_item(conn, name, grams) for name, grams in foods])
    comparison = compare_meal(conn, meal, profile)
    return evaluate_rules(conn, meal, comparison, profile)


def _context(profile=PROFILE, tags=None, amounts=None, thresholds=None):
    return RuleContext(
        profile=profile,
        scope="meal",
        tag_foods=tags or {},
        amounts=amounts or {},
        thresholds=thresholds or {},
        names={},
    )


def _rule(conn, rule_id):
    return rule_repository.get_rule(conn, rule_id)


def test_threshold_prefers_explicit_minimum():
    assert nutrient_threshold(90.0, 300) == 300.0
    assert nutrient_threshold(90.0, None) == 9.0
    assert nutrient_threshold(None, None) == 0.0


def test_vitamin_c_with_plant_iron_triggers_r01(conn):
    result = _evaluate(conn, [("ıspanak", 200)])
    match = next(m for m in result.matches if m.rule_id == "R01")

    assert match.foods == ("ıspanak",)
    assert match.nutrients[0].code == "vitamin_c"
    assert match.nutrients[0].amount >= match.nutrients[0].threshold
    assert [s.source_id for s in match.sources] == list(match.rule.source_ids)


def test_tea_with_lentil_soup_triggers_r03(conn):
    result = _evaluate(conn, [("mercimek çorbası", 250), ("çay", 200)])

    match = next(m for m in result.matches if m.rule_id == "R03")

    assert match.tag_foods["polyphenol"] == ("çay",)
    assert "mercimek çorbası" in match.tag_foods["nonheme_iron"]


def test_calcium_threshold_for_r05(conn):
    low = _evaluate(conn, [("ıspanak", 200)])
    high = _evaluate(conn, [("ıspanak", 200), ("yoğurt", 150)])

    assert "R05" not in low.rule_ids
    assert "R05" in high.rule_ids


def test_sodium_caution_r18(conn):
    result = _evaluate(conn, [("tuz", 5)])

    assert result.matches[0].rule_id == "R18"
    assert result.matches[0].nutrients[0].threshold == 1150


def test_profile_rules_follow_profile(conn):
    vegan = UserProfile(age=60, sex="female", height_cm=160.0, weight_kg=60.0, activity_level="sedentary", diet_pattern="vegan")

    young = _evaluate(conn, [("elma", 150)])
    older = _evaluate(conn, [("elma", 150)], vegan)

    assert not {"R13", "R14", "R16"} & set(young.rule_ids)
    assert {"R13", "R14"} <= set(older.rule_ids)
    assert "R16" not in older.rule_ids


def test_r16_only_for_pregnant_profiles(conn):
    rule = _rule(conn, "R16")
    pregnant = UserProfile(age=30, sex="female", height_cm=160.0, weight_kg=60.0, activity_level="sedentary", life_stage="pregnant")
    woman = UserProfile(age=30, sex="female", height_cm=160.0, weight_kg=60.0, activity_level="sedentary")
    lactating = UserProfile(age=30, sex="female", height_cm=160.0, weight_kg=60.0, activity_level="sedentary", life_stage="lactating")

    assert evaluate_rule(rule, _context(pregnant))[0]
    assert not evaluate_rule(rule, _context(woman))[0]
    assert not evaluate_rule(rule, _context(lactating))[0]
    assert not evaluate_rule(rule, _context(PROFILE))[0]


def test_health_context_matching_ignores_case_and_turkish_letters(conn):
    rule = _rule(conn, "R17")
    profile = UserProfile(age=40, sex="male", height_cm=175.0, weight_kg=80.0, activity_level="active", health_context="KAN SULANDIRICI kullanıyorum")
    ctx = _context(profile, amounts={"vitamin_k": 50.0}, thresholds={"vitamin_k": 120.0})

    hit, trace = evaluate_rule(rule, ctx)

    assert hit
    assert trace.profile == ["health_context"]
    assert not evaluate_rule(rule, _context(PROFILE, amounts={"vitamin_k": 50.0}))[0]


def test_missing_nutrient_is_reported_not_matched(conn):
    rule = _rule(conn, "R08")
    ctx = _context(amounts={"calcium": 500.0, "vitamin_d": None}, thresholds={"calcium": 1000.0})

    hit, trace = evaluate_rule(rule, ctx)

    assert not hit
    assert trace.unknown == {"vitamin_d"}


def test_any_condition():
    rule = InteractionRule(
        rule_id="R99",
        component_a="a",
        component_b="b",
        direction="context",
        type_label="Bağlam",
        scope="meal",
        trigger_condition={"any": [{"tag": "curcumin"}, {"profile": "age", "min": 70}]},
        condition_text="x",
        effect_text="y",
        evidence_level="limited",
        status="active",
        version=1,
    )

    assert evaluate_rule(rule, _context(tags={"curcumin": ("zerdeçal",)}))[0]
    assert not evaluate_rule(rule, _context())[0]


def test_rules_in_review_are_skipped(conn):
    result = _evaluate(conn, [("somon", 150), ("zeytinyağı", 10)])

    assert "R20" not in result.rule_ids


def test_matches_are_ordered_by_direction(conn):
    result = _evaluate(conn, [("mercimek çorbası", 250), ("çay", 200), ("tuz", 5)])
    order = [m.rule.direction for m in result.matches]

    assert order[0] == "caution"
    assert order == sorted(order, key=["caution", "reducing", "conditional", "supportive", "context"].index)
