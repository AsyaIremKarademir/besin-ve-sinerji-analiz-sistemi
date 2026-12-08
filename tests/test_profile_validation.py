from __future__ import annotations

import pytest

from besin_sinerji.data import profile_repository
from besin_sinerji.data.models import Allergy
from besin_sinerji.data.schema import ACTIVITY_LEVELS, DIET_PATTERNS, GOALS, LIFE_STAGES, SEXES
from besin_sinerji.profile.validation import (
    ACTIVITY_EXAMPLES,
    ACTIVITY_LABELS,
    DIET_LABELS,
    GOAL_LABELS,
    LIFE_STAGE_LABELS,
    SEX_LABELS,
    ProfileValidationError,
    bmi,
    parse_number,
    validate_profile,
)

VALID = {"age": 30, "sex": "female", "height_cm": 165, "weight_kg": 60, "activity_level": "low_active"}


def _with(**changes):
    raw = dict(VALID)
    raw.update(changes)
    return raw


def test_labels_cover_all_choices():
    assert set(SEX_LABELS) == set(SEXES)
    assert set(LIFE_STAGE_LABELS) == set(LIFE_STAGES)
    assert set(ACTIVITY_LABELS) == set(ACTIVITY_LEVELS) == set(ACTIVITY_EXAMPLES)
    assert set(DIET_LABELS) == set(DIET_PATTERNS)
    assert set(GOAL_LABELS) == set(GOALS)


@pytest.mark.parametrize(
    "value, expected",
    [(65, 65.0), (1.5, 1.5), ("72,5", 72.5), (" 165 ", 165.0), ("1.65", 1.65), ("abc", None), ("1,2,3", None), (True, None), (None, None)],
)
def test_parse_number(value, expected):
    assert parse_number(value) == expected


def test_bmi():
    assert bmi(60, 165) == pytest.approx(22.04, abs=0.01)


def test_valid_profile_with_defaults():
    result = validate_profile(VALID)

    assert result.is_valid
    assert result.errors == {}
    assert result.warnings == ()
    profile = result.unwrap()
    assert profile.age == 30
    assert profile.height_cm == 165.0
    assert profile.life_stage == "none"
    assert profile.diet_pattern == "omnivore"
    assert profile.goal == "general"
    assert profile.allergies == ()


def test_text_input_is_parsed():
    result = validate_profile(_with(age="45", height_cm="172,5", weight_kg="80,2", display_name="  Ayşe   Yılmaz "))

    profile = result.unwrap()
    assert profile.age == 45
    assert profile.height_cm == 172.5
    assert profile.weight_kg == 80.2
    assert profile.display_name == "Ayşe Yılmaz"


@pytest.mark.parametrize("field", ["age", "sex", "height_cm", "weight_kg", "activity_level"])
def test_required_fields(field):
    raw = dict(VALID)
    del raw[field]

    result = validate_profile(raw)

    assert not result.is_valid
    assert field in result.errors
    with pytest.raises(ProfileValidationError) as info:
        result.unwrap()
    assert field in info.value.errors


@pytest.mark.parametrize("age", [17, 121, "30,5", "otuz"])
def test_invalid_age(age):
    assert "age" in validate_profile(_with(age=age)).errors


def test_under_18_message_mentions_adults():
    assert "yetişkin" in validate_profile(_with(age=16)).errors["age"]


def test_height_in_meters_is_caught():
    result = validate_profile(_with(height_cm="1,65"))

    assert "santimetre" in result.errors["height_cm"]


@pytest.mark.parametrize("field, value", [("height_cm", 90), ("height_cm", 260), ("weight_kg", 25), ("weight_kg", 310), ("weight_kg", "çok")])
def test_out_of_range_body_values(field, value):
    assert field in validate_profile(_with(**{field: value})).errors


def test_implausible_height_weight_combination():
    result = validate_profile(_with(height_cm=100, weight_kg=300))

    assert "birim" in result.errors["weight_kg"]


@pytest.mark.parametrize("field, value", [("sex", "other"), ("activity_level", "moderate"), ("diet_pattern", "keto"), ("goal", "bulk"), ("life_stage", "menopause")])
def test_invalid_choices(field, value):
    assert field in validate_profile(_with(**{field: value})).errors


def test_male_cannot_be_pregnant():
    result = validate_profile(_with(sex="male", life_stage="pregnant"))

    assert "kadın" in result.errors["life_stage"]


def test_pregnancy_limited_to_reference_ages():
    assert "life_stage" in validate_profile(_with(age=51, life_stage="lactating")).errors
    assert validate_profile(_with(age=50, life_stage="lactating")).is_valid


def test_pregnancy_adds_warnings():
    result = validate_profile(_with(life_stage="pregnant", goal="lose"))

    assert result.is_valid
    assert any("trimester" in w for w in result.warnings)
    assert any("hekim" in w for w in result.warnings)


def test_health_context_warning_and_length():
    assert any("tanı" in w for w in validate_profile(_with(health_context="kansızlık")).warnings)
    assert "health_context" in validate_profile(_with(health_context="a" * 201)).errors
    assert "display_name" in validate_profile(_with(display_name="a" * 51)).errors


def test_allergies_accept_many_forms_and_drop_duplicates():
    result = validate_profile(
        _with(allergies=["gluten", {"allergen": "milk", "kind": "intolerance", "note": "laktoz"}, Allergy("gluten")])
    )

    assert result.unwrap().allergies == (Allergy("gluten"), Allergy("milk", "intolerance", "laktoz"))
    assert validate_profile(_with(allergies="egg")).unwrap().allergies == (Allergy("egg"),)


@pytest.mark.parametrize("allergies", [["fıstık"], [{"allergen": "milk", "kind": "korku"}], [{"allergen": "milk", "note": "x" * 101}]])
def test_invalid_allergies(allergies):
    assert "allergies" in validate_profile(_with(allergies=allergies)).errors


def test_errors_are_collected_together():
    result = validate_profile({"age": 10, "sex": "x", "height_cm": "a", "weight_kg": 5, "activity_level": None})

    assert set(result.errors) == {"age", "sex", "height_cm", "weight_kg", "activity_level"}


def test_validated_profile_can_be_saved(db):
    profile = validate_profile(_with(life_stage="lactating", allergies=["sesame"], health_context="demir eksikliği")).unwrap()

    user_id = profile_repository.create_profile(db, profile)
    stored = profile_repository.get_profile(db, user_id)

    assert stored.life_stage == "lactating"
    assert stored.allergies == (Allergy("sesame"),)
