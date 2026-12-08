from __future__ import annotations

import json

import pytest

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data import food_repository, rule_repository
from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.schema import NUTRIENT_CATEGORIES, NUTRIENT_UNITS, SOURCE_TYPES
from besin_sinerji.data.seed import SeedError, load_json, seed_nutrients, seed_sources

RULE_COMPONENT_NUTRIENTS = {
    "iron",
    "vitamin_c",
    "calcium",
    "vitamin_d",
    "zinc",
    "copper",
    "fat",
    "vitamin_a",
    "vitamin_e",
    "vitamin_k",
}


@pytest.fixture
def nutrient_records():
    return load_json(SEED_DIR / "nutrients.json")


@pytest.fixture
def source_records():
    return load_json(SEED_DIR / "sources.json")


def test_nutrient_file_is_consistent(nutrient_records):
    codes = [r["code"] for r in nutrient_records]

    assert len(codes) == len(set(codes))
    assert all(r["unit"] in NUTRIENT_UNITS for r in nutrient_records)
    assert all(r["category"] in NUTRIENT_CATEGORIES for r in nutrient_records)


def test_nutrient_file_covers_macros_and_rule_components(nutrient_records):
    codes = {r["code"] for r in nutrient_records}

    assert {"energy", "protein", "carbohydrate", "fat"} <= codes
    assert RULE_COMPONENT_NUTRIENTS <= codes


def test_source_file_matches_report_numbering(source_records):
    assert [r["source_id"] for r in source_records] == list(range(1, len(source_records) + 1))
    assert [r["ref_key"] for r in source_records][:3] == ["nih_iron", "health_canada_iron", "mifflin_1990"]
    assert len({r["ref_key"] for r in source_records}) == len(source_records)
    assert all(r["source_type"] in SOURCE_TYPES for r in source_records)
    assert all(r.get("url") or r.get("doi") for r in source_records)


def test_journal_articles_have_doi_authors_and_year(source_records):
    articles = [r for r in source_records if r["source_type"] == "journal_article"]

    assert {r["ref_key"] for r in articles} == {
        "mifflin_1990",
        "antwi_2023",
        "allman_farinelli_2023",
        "shoba_1998",
        "israr_2013",
    }
    for record in articles:
        assert record["doi"] and record["authors"] and record["year"]
        assert record["url"] == f"https://doi.org/{record['doi']}"


def test_seed_nutrients(db):
    count = seed_nutrients(db)

    assert count == len(food_repository.list_nutrients(db))
    iron = food_repository.get_nutrient(db, "iron")
    assert (iron.name, iron.unit) == ("Demir", "mg")
    assert food_repository.get_nutrient(db, "vitamin_d").unit == "µg"


def test_seed_sources(db):
    assert seed_sources(db) == len(load_json(SEED_DIR / "sources.json"))

    mifflin = rule_repository.get_source(db, 3)
    assert mifflin.ref_key == "mifflin_1990"
    assert mifflin.doi == "10.1093/ajcn/51.2.241"
    assert rule_repository.get_source_by_key(db, "nih_iron").source_id == 1


def test_seeding_twice_does_not_duplicate(db):
    seed_nutrients(db)
    seed_sources(db)

    seed_nutrients(db)
    seed_sources(db)

    assert db.execute("SELECT COUNT(*) FROM Nutrient").fetchone()[0] == len(
        load_json(SEED_DIR / "nutrients.json")
    )
    assert db.execute("SELECT COUNT(*) FROM Source").fetchone()[0] == len(
        load_json(SEED_DIR / "sources.json")
    )


def test_reseeding_updates_changed_values(db, tmp_path):
    seed_nutrients(db)
    nutrient_id = food_repository.get_nutrient(db, "iron").nutrient_id
    changed = tmp_path / "nutrients.json"
    changed.write_text(
        json.dumps([{"code": "iron", "name": "Demir (Fe)", "unit": "mg", "category": "mineral"}]),
        encoding="utf-8",
    )

    seed_nutrients(db, changed)

    iron = food_repository.get_nutrient(db, "iron")
    assert iron.name == "Demir (Fe)"
    assert iron.nutrient_id == nutrient_id


def test_source_citation_format(db):
    seed_sources(db)

    assert rule_repository.get_source(db, 3).citation == (
        "[3] Mifflin, M. D.; St Jeor, S. T.; Hill, L. A.; Scott, B. J.; Daugherty, S. A.; "
        "Koh, Y. O. (1990). A new predictive equation for resting energy expenditure in healthy "
        "individuals. The American Journal of Clinical Nutrition, 51(2), 241–247. "
        "https://doi.org/10.1093/ajcn/51.2.241"
    )
    assert rule_repository.get_source(db, 1).citation == (
        "[1] National Institutes of Health, Office of Dietary Supplements. "
        "Iron: Fact Sheet for Health Professionals. "
        "https://ods.od.nih.gov/factsheets/Iron-HealthProfessional/"
    )


def test_list_sources_and_missing_source(db):
    seed_sources(db)

    assert [s.source_id for s in rule_repository.list_sources(db)] == list(
        range(1, len(load_json(SEED_DIR / "sources.json")) + 1)
    )
    with pytest.raises(NotFoundError, match="Kaynak"):
        rule_repository.get_source(db, 99)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{bozuk", "geçerli JSON"),
        ('{"code": "iron"}', "dizisi"),
        ('[{"code": "iron", "name": "Demir", "unit": "mg"}]', "eksik alanlar"),
        (
            '[{"code": "iron", "name": "Demir", "unit": "mg", "category": "mineral", "x": 1}]',
            "tanınmayan alanlar",
        ),
    ],
)
def test_invalid_seed_files_are_reported(db, tmp_path, content, message):
    path = tmp_path / "nutrients.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(SeedError, match=message):
        seed_nutrients(db, path)


def test_missing_seed_file_is_reported(db, tmp_path):
    with pytest.raises(SeedError, match="bulunamadı"):
        seed_sources(db, tmp_path / "yok.json")
