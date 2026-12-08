from __future__ import annotations

import json
import sqlite3

import pytest

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data import rule_repository as rules
from besin_sinerji.data.db import connect
from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.schema import RULE_DIRECTIONS, RULE_SCOPES, EVIDENCE_LEVELS, create_schema
from besin_sinerji.data.seed import SeedError, load_json, seed_all, seed_nutrients, seed_rules, seed_sources

RULES = load_json(SEED_DIR / "rules.json")
SOURCE_IDS = {s["source_id"] for s in load_json(SEED_DIR / "sources.json")}
NUTRIENT_CODES = {n["code"] for n in load_json(SEED_DIR / "nutrients.json")}


@pytest.fixture
def seeded(db):
    seed_nutrients(db)
    seed_sources(db)
    seed_rules(db)
    return db


def test_rule_file_has_twenty_valid_rules():
    assert [r["rule_id"] for r in RULES] == [f"R{i:02d}" for i in range(1, 21)]
    for rule in RULES:
        assert rule["direction"] in RULE_DIRECTIONS
        assert rule["scope"] in RULE_SCOPES
        assert rule["evidence_level"] in EVIDENCE_LEVELS
        assert rule["sources"] and set(rule["sources"]) <= SOURCE_IDS
        assert (rule["status"] == "active") == (rule["reviewed_at"] is not None)
        rules.validate_condition(rule["trigger_condition"], NUTRIENT_CODES)


def test_every_direction_is_used():
    assert {r["direction"] for r in RULES} == set(RULE_DIRECTIONS) - {"conditional"}


def test_seed_rules_loads_rules_with_sources(seeded):
    rule = rules.get_rule(seeded, "R01")

    assert rule.status == "active"
    assert rule.source_ids == (1, 2)
    assert rule.trigger_condition == {"all": [{"tag": "nonheme_iron"}, {"nutrient": "vitamin_c"}]}


def test_unverified_rule_stays_in_review(seeded):
    active = {r.rule_id for r in rules.list_rules(seeded)}

    assert len(active) == 19
    assert "R20" not in active
    assert rules.get_rule(seeded, "R20").status == "review"
    assert len(rules.list_rules(seeded, status=None)) == 20


def test_reseeding_rules_is_stable(seeded):
    seed_rules(seeded)

    assert seeded.execute("SELECT COUNT(*) FROM RuleSource").fetchone()[0] == sum(
        len(r["sources"]) for r in RULES
    )
    assert len(rules.list_rules(seeded)) == 19


def test_missing_rule_is_reported(seeded):
    with pytest.raises(NotFoundError, match="Kural"):
        rules.get_rule(seeded, "R99")


@pytest.mark.parametrize(
    "condition",
    [
        {},
        {"all": []},
        {"tag": "gluten"},
        {"nutrient": "kafein"},
        {"nutrient": "iron", "min": -1},
        {"profile": "diet_pattern", "in": ["keto"]},
        {"profile": "boy", "in": ["uzun"]},
        {"profile": "age"},
        {"health_context_any": []},
        {"food": "çay"},
    ],
)
def test_invalid_conditions_are_rejected(condition):
    with pytest.raises(ValueError):
        rules.validate_condition(condition, NUTRIENT_CODES)


def test_nested_condition_is_accepted():
    rules.validate_condition(
        {"any": [{"all": [{"tag": "phytate"}, {"profile": "age", "min": 51}]}, {"nutrient": "zinc", "min": 40}]},
        NUTRIENT_CODES,
    )


def test_seed_rules_rejects_invalid_condition(seeded, tmp_path):
    record = dict(RULES[0], trigger_condition={"tag": "kafein"})
    path = tmp_path / "rules.json"
    path.write_text(json.dumps([record], ensure_ascii=False), encoding="utf-8")

    with pytest.raises(SeedError, match="R01"):
        seed_rules(seeded, path)


def test_rule_without_source_is_rejected(seeded, tmp_path):
    record = dict(RULES[0], sources=[])
    path = tmp_path / "rules.json"
    path.write_text(json.dumps([record], ensure_ascii=False), encoding="utf-8")

    with pytest.raises(SeedError, match="kaynak"):
        seed_rules(seeded, path)


def test_seed_all_builds_complete_database(tmp_path):
    conn = connect(tmp_path / "besin.db")
    try:
        create_schema(conn)
        counts = seed_all(conn)
        conn.commit()

        assert counts["etkileşim kuralı"] == 20
        assert counts["tarif"] >= 60
        assert counts["referans değeri"] > 500
        assert conn.execute("SELECT COUNT(*) FROM Food").fetchone()[0] == (
            counts["USDA gıdası"] + counts["TürKomp gıdası"] + counts["tarif"]
        )
    finally:
        conn.close()


def test_rule_cannot_reference_unknown_source(seeded):
    with pytest.raises(sqlite3.IntegrityError):
        seeded.execute("INSERT INTO RuleSource (rule_id, source_id) VALUES ('R01', 999)")
