from __future__ import annotations

import sqlite3

import pytest

from besin_sinerji import service
from besin_sinerji.analysis import analyze_text
from besin_sinerji.data import condition_repository, food_repository, profile_repository
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import UserProfile
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import seed_all
from besin_sinerji.profile.validation import validate_profile
from besin_sinerji.rules.conditions import active_codes, conditions_in_note, nutrient_hit, restricted_foods


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    create_schema(connection)
    seed_all(connection)
    yield connection
    connection.close()


def _profile(*conditions, **changes):
    fields = {"age": 35, "sex": "female", "height_cm": 165.0, "weight_kg": 65.0, "activity_level": "active"}
    return UserProfile(**{**fields, "conditions": conditions, **changes})


def _warnings(conn, text, *conditions, **changes):
    checks = analyze_text(conn, text, _profile(*conditions, **changes)).checks
    return [w for w in checks.warnings if w.kind == "condition"]


def _tags(conn, name):
    food_id = food_repository.get_food_by_name(conn, name).food_id
    return condition_repository.get_food_label_tags(conn, [food_id])[food_id]


@pytest.mark.parametrize(
    ("condition", "text", "severity", "food"),
    [
        ("celiac", "1 porsiyon makarna", "high", "makarna"),
        ("celiac", "1 kase mercimek çorbası", "high", "mercimek çorbası"),
        ("lactose_intolerance", "1 su bardağı süt", "medium", "süt"),
        ("galactosemia", "1 kase yoğurt", "high", "yoğurt"),
        ("diabetes", "1 porsiyon baklava", "medium", "baklava"),
        ("hypertension", "100 g pastırma", "medium", "pastırma"),
        ("ckd", "1 kutu kola", "medium", "kola"),
        ("g6pd_deficiency", "1 porsiyon kuru bakla", "high", "kuru bakla"),
        ("gout", "1 porsiyon adana kebap", "medium", "adana kebap"),
        ("pku", "1 haşlanmış yumurta", "high", "yumurta"),
        ("warfarin", "1 porsiyon ıspanak yemeği", "low", "ıspanak yemeği"),
        ("hereditary_fructose_intolerance", "1 elma", "high", "elma"),
    ],
)
def test_condition_triggers_warning(conn, condition, text, severity, food):
    found = _warnings(conn, text, condition)

    assert any(w.severity == severity and food in w.foods and w.source_ids for w in found)
    assert _warnings(conn, text) == []


def test_uncertain_ingredient_is_softer_than_certain_one(conn):
    warning = _warnings(conn, "100 g yulaf", "celiac")[0]

    assert warning.severity == "medium"
    assert "içerebilir" in warning.message


def test_food_without_amount_still_warns(conn):
    analysis = analyze_text(conn, "makarna yedim", _profile("celiac"))

    assert analysis.meal.items == ()
    assert [w.foods for w in analysis.checks.warnings] == [("makarna",)]
    assert "Gluten içeriyor" in analysis.text


def test_safe_food_has_no_warning(conn):
    assert _warnings(conn, "1 porsiyon pirinç pilavı", "celiac") == []
    assert _warnings(conn, "100 g karabuğday", "celiac") == []


def test_favor_is_not_listed_as_warning(conn):
    analysis = analyze_text(conn, "1 portakal", _profile("iron_deficiency_anemia"))

    assert [w.kind for w in analysis.checks.favors] == ["condition"]
    assert analysis.checks.warnings == ()


def test_warning_source_is_cited(conn):
    analysis = analyze_text(conn, "1 porsiyon makarna", _profile("celiac"))

    assert "niddk_celiac" in {s.ref_key for s in analysis.response.sources}


def test_recipe_inherits_tags_with_share(conn):
    soup = _tags(conn, "mercimek çorbası")

    assert soup["gluten"].certainty == "contains"
    assert soup["gluten"].share < 0.02
    assert soup["protein_rich"].share > 0.1


def test_tiny_ingredient_counts_only_for_avoid_rules(conn):
    text = "1 porsiyon zeytinyağlı taze fasulye"

    assert _warnings(conn, text, "diabetes") == []
    assert _warnings(conn, text, "hereditary_fructose_intolerance")[0].severity == "high"


def test_portion_threshold_catches_large_servings(conn):
    thresholds = condition_repository.list_thresholds(conn)

    assert nutrient_hit("salt_high", {"sodium": 900.0}, 300.0, thresholds)
    assert not nutrient_hit("salt_high", {"sodium": 300.0}, 300.0, thresholds)
    assert nutrient_hit("salt_high", {"sodium": 350.0}, 50.0, thresholds)
    assert not nutrient_hit("salt_high", {"sodium": None}, 50.0, thresholds)


def test_pregnancy_follows_life_stage(conn):
    profile = _profile("pregnancy", "celiac")

    assert active_codes(profile) == ("celiac",)
    assert active_codes(_profile(life_stage="pregnant")) == ("pregnancy",)
    assert _warnings(conn, "1 porsiyon dana ciğeri", life_stage="pregnant")[0].severity == "high"


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ("Çölyağım var", ["celiac"]),
        ("ÇÖLYAK hastasıyım", ["celiac"]),
        ("Warfarin kullanıyorum", ["warfarin"]),
        ("Akdeniz anemisi taşıyıcısıyım", []),
        ("", []),
    ],
)
def test_note_suggests_conditions(conn, note, expected):
    conditions = condition_repository.list_conditions(conn)

    assert [c.code for c in conditions_in_note(conditions, _profile(health_context=note))] == expected


def test_selected_condition_is_not_suggested_again(conn):
    conditions = condition_repository.list_conditions(conn)

    assert conditions_in_note(conditions, _profile("celiac", health_context="çölyak")) == []


def test_selected_medication_triggers_existing_rule(conn):
    text = "1 porsiyon ıspanak yemeği"

    assert "R17" in analyze_text(conn, text, _profile("warfarin")).rules.rule_ids
    assert "R17" not in analyze_text(conn, text, _profile()).rules.rule_ids


def test_daily_suggestions_respect_conditions(conn):
    for code in [c.code for c in condition_repository.list_conditions(conn) if c.code != "pregnancy"]:
        profile = _profile(code)
        advice = service.day_advice(conn, profile)
        portions = {s.food_id: s.portion.grams for foods in advice.suggestions.values() for s in foods}

        assert portions
        assert restricted_foods(conn, portions, profile) == set()


def test_withheld_nutrients_are_not_suggested(conn):
    assert "protein" not in service.day_advice(conn, _profile("ckd")).suggestions
    assert "iron" not in service.day_advice(conn, _profile("hemochromatosis")).suggestions


def test_profile_stores_and_updates_conditions(conn):
    saved = service.save_profile(conn, _profile("gout", "celiac"))
    assert saved.conditions == ("celiac", "gout")

    updated = service.save_profile(conn, _profile("diabetes"), saved.user_id)
    assert updated.conditions == ("diabetes",)

    service.delete_user(conn, saved.user_id)
    assert profile_repository.get_conditions(conn, saved.user_id) == []


def test_unknown_condition_is_rejected(conn):
    with pytest.raises(sqlite3.IntegrityError):
        service.save_profile(conn, _profile("olmayan"))
    conn.rollback()


def test_validation_keeps_conditions_once():
    raw = {
        "age": 30,
        "sex": "female",
        "height_cm": 165,
        "weight_kg": 60,
        "activity_level": "active",
        "conditions": ["celiac", "celiac", "gout"],
    }

    assert validate_profile(raw).unwrap().conditions == ("celiac", "gout")


def test_reseeding_keeps_user_conditions():
    connection = connect(MEMORY_DB)
    service.prepare_database(connection)
    saved = service.save_profile(connection, _profile("celiac"))
    connection.commit()
    seed_all(connection)

    assert profile_repository.get_profile(connection, saved.user_id).conditions == ("celiac",)
    connection.close()
