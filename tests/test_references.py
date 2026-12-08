from __future__ import annotations

import json
import sqlite3

import pytest

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data import reference_repository as refs
from besin_sinerji.data.schema import REFERENCE_SCOPES, REFERENCE_TYPES, REFERENCE_UNITS
from besin_sinerji.data.seed import SeedError, load_json, seed_nutrients, seed_references, seed_sources

DRI = load_json(SEED_DIR / "dri.json")
NUTRIENTS = {n["code"]: n["unit"] for n in load_json(SEED_DIR / "nutrients.json")}


@pytest.fixture
def seeded(db):
    seed_nutrients(db)
    seed_sources(db)
    seed_references(db)
    return db


def test_dri_file_is_valid():
    keys = [(r["nutrient"], r["ref_type"]) for r in DRI]

    assert len(keys) == len(set(keys))
    for record in DRI:
        assert record["nutrient"] in NUTRIENTS
        assert record["ref_type"] in REFERENCE_TYPES
        assert record["unit"] in REFERENCE_UNITS
        assert record.get("applies_to", "total_intake") in REFERENCE_SCOPES
        if record["ref_type"] in {"RDA", "AI", "UL", "CDRR"}:
            assert record["unit"] == NUTRIENTS[record["nutrient"]]


def test_every_nutrient_except_energy_has_intake_target():
    targets = {r["nutrient"] for r in DRI if r["ref_type"] in {"RDA", "AI"}}

    assert targets == set(NUTRIENTS) - {"energy", "fat"}


def test_seed_references_expands_age_groups(seeded):
    assert refs.count_references(seeded) == sum(
        len(amounts) for r in DRI for amounts in r["values"].values()
    )


@pytest.mark.parametrize(
    ("sex", "age", "life_stage", "code", "ref_type", "amount"),
    [
        ("female", 30, "none", "iron", "RDA", 18),
        ("female", 55, "none", "iron", "RDA", 8),
        ("male", 30, "none", "iron", "RDA", 8),
        ("male", 18, "none", "iron", "RDA", 11),
        ("female", 30, "pregnant", "iron", "RDA", 27),
        ("female", 30, "lactating", "iron", "RDA", 9),
        ("female", 60, "none", "calcium", "RDA", 1200),
        ("male", 60, "none", "calcium", "RDA", 1000),
        ("male", 75, "none", "vitamin_d", "RDA", 20),
        ("male", 40, "none", "vitamin_k", "AI", 120),
        ("female", 25, "pregnant", "folate", "RDA", 600),
        ("male", 40, "none", "sodium", "CDRR", 2300),
        ("male", 40, "none", "protein", "RDA_PER_KG", 0.8),
        ("female", 30, "lactating", "protein", "RDA_PER_KG", 1.3),
        ("male", 40, "none", "fat", "AMDR_MAX", 35),
    ],
)
def test_reference_lookup_matches_dri_tables(seeded, sex, age, life_stage, code, ref_type, amount):
    found = refs.get_references(seeded, sex, age, life_stage)

    assert found[code][ref_type].amount == amount
    assert found[code][ref_type].source_id == 16


def test_supplement_only_limits_are_marked(seeded):
    found = refs.get_references(seeded, "female", 30)

    assert found["magnesium"]["UL"].applies_to == "supplement_only"
    assert found["folate"]["UL"].applies_to == "supplement_only"
    assert found["vitamin_a"]["UL"].applies_to == "preformed_only"
    assert found["iron"]["UL"].applies_to == "total_intake"


def test_open_ended_age_group(seeded):
    assert refs.get_references(seeded, "female", 101)["calcium"]["RDA"].amount == 1200
    assert refs.get_references(seeded, "female", 101)["calcium"]["RDA"].age_max is None


def test_pregnancy_after_50_has_no_reference(seeded):
    assert refs.get_references(seeded, "female", 52, "pregnant") == {}


def test_pregnancy_reference_requires_female(seeded):
    with pytest.raises(sqlite3.IntegrityError):
        refs.set_reference(seeded, "iron", "RDA", 27, "mg", "male", "pregnant", 19, 30, 16)


def test_reference_unit_is_checked(seeded):
    with pytest.raises(sqlite3.IntegrityError):
        refs.set_reference(seeded, "iron", "RDA", 8, "kg", "male", "none", 19, 30, 16)


def test_seeding_references_twice_is_stable(seeded):
    before = refs.count_references(seeded)

    seed_references(seeded)

    assert refs.count_references(seeded) == before


def test_wrong_number_of_age_values_is_rejected(seeded, tmp_path):
    path = tmp_path / "dri.json"
    record = {"nutrient": "iron", "ref_type": "RDA", "unit": "mg", "source_id": 16, "values": {"male": [8, 8]}}
    path.write_text(json.dumps([record]), encoding="utf-8")

    with pytest.raises(SeedError, match="yaş grubu"):
        seed_references(seeded, path)
