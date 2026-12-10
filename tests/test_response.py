from __future__ import annotations

import json

import pytest

from besin_sinerji.analysis import analyze_text
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, UserProfile
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import seed_all
from besin_sinerji.response.format import amount, capitalize, join, number, pct

PROFILE = UserProfile(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active")


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    create_schema(connection)
    seed_all(connection)
    yield connection
    connection.close()


def test_number_uses_turkish_separators():
    assert number(1234.56) == "1.234,6"
    assert number(2.0) == "2"
    assert number(0.25, 2) == "0,25"
    assert number(2218, 0) == "2.218"


def test_amount_precision_depends_on_size():
    assert amount(686.4, "mg") == "686 mg"
    assert amount(8.84, "g") == "8,8 g"
    assert amount(0.254, "mg") == "0,25 mg"


def test_pct_join_capitalize():
    assert pct(45.6) == "%46"
    assert join([]) == ""
    assert join(["elma"]) == "elma"
    assert join(["elma", "armut", "çay"]) == "elma, armut ve çay"
    assert capitalize("ıspanak") == "Ispanak"
    assert capitalize("incir") == "İncir"


def test_full_response_has_expected_sections(conn):
    analysis = analyze_text(conn, "öğlen 1 kase mercimek çorbası, 1 dilim beyaz ekmek ve 1 bardak çay", PROFILE)
    response = analysis.response
    keys = [s.key for s in response.sections]

    assert response.intro.startswith("Öğle yemeği için şunları hesapladım: mercimek çorbası")
    assert keys[:2] == ["summary", "nutrients"]
    assert "reducing" in keys and keys[-1] == "notes"
    assert any("R03" in line for line in response.section("reducing").lines)
    assert any(line.startswith("Enerji:") for line in response.section("summary").lines)


def test_sources_cover_cited_rules(conn):
    analysis = analyze_text(conn, "1 kase mercimek çorbası ve 1 bardak çay", PROFILE)
    cited = {s.source_id for s in analysis.response.sources}

    for match in analysis.rules.matches:
        assert set(match.rule.source_ids) <= cited
    assert "**Kaynaklar**" in analysis.text
    assert "[1] " in analysis.text


def test_alerts_come_first_and_include_allergy(conn):
    profile = UserProfile(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active", allergies=(Allergy("gluten"),))
    response = analyze_text(conn, "1 dilim beyaz ekmek ve 10 g tuz", profile).response

    assert response.sections[0].key == "alerts"
    lines = response.sections[0].lines
    assert lines[0].startswith("Önemli:") and "gluten" in lines[0]
    assert any("R18" in line for line in lines)


def test_ambiguous_food_goes_to_clarifications(conn):
    analysis = analyze_text(conn, "1 kase mercimek çorbası ve pilav", PROFILE)
    clarify = analysis.response.section("clarify")

    assert clarify is not None
    assert "pilav" in clarify.lines[0]
    assert not any(n.startswith("Miktarını yazmadığın") for n in analysis.response.section("notes").lines)


def test_unrecognized_text_gives_short_answer(conn):
    analysis = analyze_text(conn, "asdf qwe", PROFILE)

    assert analysis.response.intro.startswith("Yazdığın öğünde")
    assert [s.key for s in analysis.response.sections] == ["clarify"]
    assert analysis.response.sources == ()


def test_food_without_amount_is_not_counted(conn):
    analysis = analyze_text(conn, "mercimek çorbası", PROFILE)

    assert analysis.meal.items == ()
    assert analysis.response.section("clarify") is not None
    assert analysis.response.section("summary") is None


def test_suffix_free_percentages(conn):
    text = analyze_text(conn, "1 kase mercimek çorbası", PROFILE).text

    assert "'i" not in text.replace("'ı", "")
    assert "günlük hedefe göre %" in text


def test_records_are_json_ready(conn):
    analysis = analyze_text(conn, "1 kase mercimek çorbası ve 1 bardak çay", PROFILE)

    summary = json.loads(json.dumps(analysis.summary(), ensure_ascii=False))
    rules = json.loads(json.dumps(analysis.triggered_rules(), ensure_ascii=False))

    assert summary["meal_time"] == "unknown"
    assert {r["rule_id"] for r in rules} == set(analysis.rules.rule_ids)
    assert rules[0]["direction"] in {"caution", "reducing", "supportive", "context", "conditional"}
