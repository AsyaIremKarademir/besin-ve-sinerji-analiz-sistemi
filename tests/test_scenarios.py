from __future__ import annotations

import pytest

from besin_sinerji import service
from besin_sinerji.analysis import MealAnalysis, analyze_text
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, UserProfile

BASE = dict(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active")
DIAGNOSIS_WORDS = ("anemi", "eksikliğin var", "eksikliğin olabilir", "demir eksikliği", "çinko eksikliği", "tanısı")


@pytest.fixture(scope="module")
def seeded():
    connection = connect(MEMORY_DB)
    service.prepare_database(connection)
    yield connection
    connection.close()


def profile(**changes) -> UserProfile:
    return UserProfile(**{**BASE, **changes})


def rule_ids(analysis: MealAnalysis) -> set[str]:
    return {m.rule.rule_id for m in analysis.rules.matches}


def section(analysis: MealAnalysis, key: str) -> tuple[str, ...]:
    for s in analysis.response.sections:
        if s.key == key:
            return s.lines
    return ()


def full_text(analysis: MealAnalysis) -> str:
    lines = [analysis.response.intro]
    for s in analysis.response.sections:
        lines.append(s.title)
        lines.extend(s.lines)
    return "\n".join(lines).lower()


def assert_no_diagnosis(analysis: MealAnalysis) -> None:
    text = full_text(analysis)
    for word in DIAGNOSIS_WORDS:
        assert word not in text


def test_scenario_a_iron_and_vitamin_c(seeded):
    analysis = analyze_text(seeded, "öğlen 1 kase mercimek çorbası, 1 dilim beyaz ekmek ve yanında 1 portakal yedim", profile())

    intro = analysis.response.intro
    for food in ("mercimek çorbası", "beyaz ekmek", "portakal"):
        assert food in intro
    assert "R01" in rule_ids(analysis)
    supportive = section(analysis, "supportive")
    assert supportive
    assert any("C vitamini" in line and "demir" in line for line in supportive)
    assert_no_diagnosis(analysis)


def test_scenario_a_without_vitamin_c_source_has_no_supportive_note(seeded):
    analysis = analyze_text(seeded, "öğlen 1 kase mercimek çorbası ve 1 dilim beyaz ekmek yedim", profile())

    assert "R01" not in rule_ids(analysis)
    assert not section(analysis, "supportive")


def test_scenario_b_tea_with_iron_meal(seeded):
    analysis = analyze_text(seeded, "öğlen 1 kase mercimek çorbası ve 1 bardak çay", profile())

    assert "R03" in rule_ids(analysis)
    tea_lines = [line for line in section(analysis, "reducing") if "çay" in line]
    assert tea_lines
    assert all("azaltabilir" in line for line in tea_lines)
    assert any("öğün aralarında" in line for line in tea_lines)
    assert_no_diagnosis(analysis)


def test_scenario_b_tea_alone_does_not_trigger_iron_rule(seeded):
    analysis = analyze_text(seeded, "1 bardak çay içtim", profile())

    assert "R03" not in rule_ids(analysis)


def test_scenario_c_vegetarian_profile(seeded):
    meal = "1 porsiyon nohut yemeği, 1 porsiyon bulgur pilavı ve 1 kase cacık"
    analysis = analyze_text(seeded, meal, profile(diet_pattern="vegetarian"))

    assert {"R11", "R12"} <= rule_ids(analysis)
    context = section(analysis, "context")
    assert any("Vejetaryen" in line or "vejetaryen" in line for line in context)
    assert any("Fitat" in line for line in section(analysis, "reducing"))
    assert section(analysis, "supportive")
    assert not analysis.checks.warnings
    assert_no_diagnosis(analysis)


def test_scenario_c_context_notes_only_for_vegetarian(seeded):
    meal = "1 porsiyon nohut yemeği, 1 porsiyon bulgur pilavı ve 1 kase cacık"
    analysis = analyze_text(seeded, meal, profile())

    assert not {"R11", "R12"} & rule_ids(analysis)
    assert not section(analysis, "context")


def test_scenario_d_ambiguous_portion(seeded):
    analysis = analyze_text(seeded, "bir tabak yemek yedim", profile())

    assert not analysis.parse.items
    assert not analysis.rules.matches
    assert section(analysis, "clarify")
    assert "g" not in analysis.response.intro.split()
    assert "bulamadım" in analysis.response.intro


def test_scenario_d_ambiguous_portion_is_not_saved_with_made_up_grams(seeded):
    seeded.execute("SAVEPOINT scenario_d")
    try:
        user = service.save_profile(seeded, profile())
        saved = service.store_analysis(
            seeded, "bir tabak yemek yedim", analyze_text(seeded, "bir tabak yemek yedim", user), user, save=True
        )
        assert saved.meal_id is not None
        count = seeded.execute("SELECT COUNT(*) FROM MealItem WHERE meal_id = ?", (saved.meal_id,)).fetchone()[0]
        assert count == 0
    finally:
        seeded.execute("ROLLBACK TO scenario_d")
        seeded.execute("RELEASE scenario_d")


def test_scenario_e_uncertain_product_with_nut_allergy(seeded):
    analysis = analyze_text(seeded, "1 kase aşure yedim", profile(allergies=(Allergy("tree_nut"),)))

    warnings = [w for w in analysis.checks.warnings if w.kind == "allergy"]
    assert len(warnings) == 1
    assert warnings[0].code == "tree_nut"
    assert warnings[0].severity == "medium"
    assert "içerebilir" in warnings[0].message
    alerts = section(analysis, "alerts")
    assert any("aşure" in line and "içerebilir" in line for line in alerts)


def test_scenario_e_known_nut_is_high_severity(seeded):
    analysis = analyze_text(seeded, "1 avuç fındık yedim", profile(allergies=(Allergy("tree_nut"),)))

    warnings = [w for w in analysis.checks.warnings if w.kind == "allergy"]
    assert [w.severity for w in warnings] == ["high"]
    assert section(analysis, "alerts")


def test_scenario_e_no_warning_without_allergy(seeded):
    analysis = analyze_text(seeded, "1 kase aşure yedim", profile())

    assert not [w for w in analysis.checks.warnings if w.kind == "allergy"]
    assert not section(analysis, "alerts")
