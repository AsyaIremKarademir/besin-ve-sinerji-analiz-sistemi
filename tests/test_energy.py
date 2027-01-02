from __future__ import annotations

import pytest

from besin_sinerji.data import rule_repository
from besin_sinerji.data.models import UserProfile
from besin_sinerji.data.schema import ACTIVITY_LEVELS, SEXES
from besin_sinerji.data.seed import seed_sources
from besin_sinerji.profile.energy import (
    PAL_RANGES,
    SEX_CONSTANTS,
    estimate_energy,
    mifflin_st_jeor,
)


def _profile(**changes):
    values = {"age": 30, "sex": "female", "height_cm": 165.0, "weight_kg": 60.0, "activity_level": "sedentary"}
    values.update(changes)
    return UserProfile(**values)


def test_tables_cover_schema_choices():
    assert set(PAL_RANGES) == set(ACTIVITY_LEVELS)
    assert set(SEX_CONSTANTS) == set(SEXES)


def test_pal_ranges_are_contiguous():
    ranges = [PAL_RANGES[level] for level in ACTIVITY_LEVELS]

    assert ranges[0][0] == 1.00
    assert ranges[-1][1] == 2.50
    assert all(a[1] == b[0] for a, b in zip(ranges, ranges[1:]))


def test_mifflin_matches_hand_calculation():
    assert mifflin_st_jeor(60, 165, 30, "female") == pytest.approx(600 + 1031.25 - 150 - 161)
    assert mifflin_st_jeor(80, 180, 40, "male") == pytest.approx(800 + 1125 - 200 + 5)


def test_mifflin_sex_difference_is_166():
    assert mifflin_st_jeor(70, 170, 35, "male") - mifflin_st_jeor(70, 170, 35, "female") == pytest.approx(166)


@pytest.mark.parametrize("args", [(0, 165, 30, "female"), (60, 165, 30, "other")])
def test_mifflin_rejects_bad_input(args):
    with pytest.raises(ValueError):
        mifflin_st_jeor(*args)


def test_estimate_energy_gives_range():
    estimate = estimate_energy(_profile(activity_level="low_active"))

    assert estimate.bmr_kcal == 1320.2
    assert (estimate.pal_min, estimate.pal_max) == (1.53, 1.68)
    assert estimate.kcal_min == round(1320.25 * 1.53)
    assert estimate.kcal_max == round(1320.25 * 1.68)
    assert estimate.kcal_min < estimate.kcal_mid < estimate.kcal_max
    assert estimate.status == "estimated"
    assert estimate.source_ids == (3, 16)


def test_more_activity_means_more_energy():
    estimates = [estimate_energy(_profile(activity_level=level)) for level in ACTIVITY_LEVELS]

    assert all(a.kcal_max == b.kcal_min for a, b in zip(estimates, estimates[1:]))


def _range(**changes):
    estimate = estimate_energy(_profile(**changes))
    return estimate.kcal_min, estimate.kcal_max


def test_goal_changes_estimate():
    low, high = _range(activity_level="very_active")

    assert _range(activity_level="very_active", goal="maintain") == (low, high)
    assert _range(activity_level="very_active", goal="gain") == (low + 300, high + 500)
    assert _range(activity_level="very_active", goal="lose") == (low - 500, high - 500)
    assert estimate_energy(_profile(goal="lose")).source_ids == (3, 16, 54)
    assert estimate_energy(_profile(goal="gain")).source_ids == (3, 16, 55)


@pytest.mark.parametrize("sex, floor", [("female", (1200, 1500)), ("male", (1500, 1800))])
def test_losing_weight_stays_above_floor(sex, floor):
    for weight in range(50, 140, 10):
        for level in ACTIVITY_LEVELS:
            profile = {"sex": sex, "weight_kg": float(weight), "activity_level": level, "height_cm": 160.0}
            kept, lowered = _range(**profile), _range(**profile, goal="lose")
            assert lowered[0] < lowered[1]
            for before, after, limit in zip(kept, lowered, floor):
                assert min(before, limit) <= after <= before


@pytest.mark.parametrize("goal", ["lose", "gain"])
@pytest.mark.parametrize("life_stage", ["pregnant", "lactating"])
def test_goal_is_ignored_in_pregnancy_and_lactation(goal, life_stage):
    assert _range(goal=goal, life_stage=life_stage) == _range(life_stage=life_stage)


def test_underweight_profile_is_not_told_to_eat_less():
    estimate = estimate_energy(_profile(weight_kg=48.0, goal="lose"))

    assert (estimate.kcal_min, estimate.kcal_max) == _range(weight_kg=48.0)
    assert any("kalori azaltılmadı" in n for n in estimate.notes)


def test_health_condition_adds_note_when_goal_changes_energy():
    with_goal = estimate_energy(_profile(goal="gain", conditions=("diabetes",))).notes
    without_goal = estimate_energy(_profile(conditions=("diabetes",))).notes

    assert any("sağlık durumu" in n for n in with_goal)
    assert not any("sağlık durumu" in n for n in without_goal)


def test_estimate_notes_explain_limits():
    notes = " ".join(estimate_energy(_profile()).notes)

    assert "Mifflin" in notes
    assert "diyetisyen" in notes


@pytest.mark.parametrize("life_stage, word", [("pregnant", "trimester"), ("lactating", "Emzirme")])
def test_pregnancy_and_lactation_add_note(life_stage, word):
    assert any(word in n for n in estimate_energy(_profile(life_stage=life_stage)).notes)


def test_unknown_activity_is_rejected():
    with pytest.raises(ValueError):
        estimate_energy(_profile(activity_level="moderate"))


def test_cited_sources_exist(db):
    seed_sources(db)

    assert rule_repository.get_source(db, 3).ref_key == "mifflin_1990"
    assert rule_repository.get_source(db, 16).ref_key == "health_canada_dri"
    assert rule_repository.get_source(db, 54).ref_key == "aha_acc_tos_2013"
    assert rule_repository.get_source(db, 55).ref_key == "nhs_gain_weight"
