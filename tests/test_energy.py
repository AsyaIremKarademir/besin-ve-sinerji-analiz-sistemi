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


def test_goal_does_not_change_estimate():
    assert estimate_energy(_profile(goal="lose")) == estimate_energy(_profile(goal="gain"))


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
