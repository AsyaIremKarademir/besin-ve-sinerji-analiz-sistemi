from __future__ import annotations

import json

import pytest

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.schema import ALLERGEN_CERTAINTIES, ALLERGENS, FOOD_CATEGORIES, FOOD_TAGS
from besin_sinerji.data.seed import (
    SeedError,
    load_json,
    seed_foods,
    seed_nutrients,
    seed_sources,
    seed_turkomp_foods,
)
from besin_sinerji.data.turkomp import (
    COMPONENTS,
    SOURCE_VERSION,
    TurkompParseError,
    parse_food_list,
    parse_food_page,
    parse_number,
    to_nutrients,
)

TURKOMP_FOODS = load_json(SEED_DIR / "turkomp_foods.json")
USDA_FOODS = load_json(SEED_DIR / "foods.json")
NUTRIENT_CODES = {n["code"] for n in load_json(SEED_DIR / "nutrients.json")}
SOURCE_IDS = {s["source_id"] for s in load_json(SEED_DIR / "sources.json")}


def _row(tag: str, name: str, unit: str, mean: str) -> str:
    return (
        '<tr tabindex="0" class="line line1">'
        f'<td><a href="component_result-x" class="link">{name}</a></td>'
        f"<td>{unit}</td>"
        f'<td title="Ortalama"><a href="foodanalysisresult-x?comp={tag}">{mean}</a></td>'
        "<td>0</td><td>0</td>"
        "<!-- <td>Göster</td> -->"
        "</tr>"
    )


PAGE = (
    '<div class="col-sm-4">Türkomp Gıda Kodu <span class="twopoint">:</span></div>'
    '<div class="col-sm-8"> 08.01.0001 </div>'
    + _row("ENERC", "Enerji", "kcal", "22")
    + _row("TR_ENERJ", "Enerji", "kJ", "92")
    + _row("FE", "Demir, Fe", "mg", "0,49")
    + _row("VITA", "A vitamini", "RE", "9")
    + _row("VITC", "C vitamini", "mg", "8,7")
)


@pytest.fixture
def seeded(db):
    seed_nutrients(db)
    seed_sources(db)
    seed_foods(db)
    seed_turkomp_foods(db)
    return db


@pytest.mark.parametrize("text, expected", [("0,49", 0.49), ("237", 237.0), ("", None), ("-", None)])
def test_parse_number_reads_turkish_decimals(text, expected):
    assert parse_number(text) == expected


def test_parse_number_rejects_text():
    with pytest.raises(TurkompParseError):
        parse_number("yok")


def test_parse_food_list():
    page = (
        '<a href="food-acur-204" class="link" title="x">Acur</a>'
        '<a href="food-kayseri-sucugu-90" class="link" title="x">Kayseri sucuğu</a>'
    )

    assert parse_food_list(page) == {"Acur": "food-acur-204", "Kayseri sucuğu": "food-kayseri-sucugu-90"}
    with pytest.raises(TurkompParseError):
        parse_food_list("<html></html>")


def test_parse_food_page_keeps_first_unit_per_component():
    code, components = parse_food_page(PAGE)

    assert code == "08.01.0001"
    assert components["ENERC"] == ("kcal", 22.0)
    assert components["FE"] == ("mg", 0.49)


def test_parse_food_page_requires_code_and_energy():
    with pytest.raises(TurkompParseError):
        parse_food_page(_row("ENERC", "Enerji", "kcal", "22"))
    with pytest.raises(TurkompParseError):
        parse_food_page(PAGE.replace("ENERC", "XX"))


def test_to_nutrients_maps_components_and_leaves_rest_missing():
    _, components = parse_food_page(PAGE)

    nutrients = to_nutrients(components)

    assert set(nutrients) == NUTRIENT_CODES
    assert nutrients["iron"] == 0.49
    assert nutrients["vitamin_c"] == 8.7
    assert nutrients["vitamin_a"] is None
    assert nutrients["copper"] is None
    assert nutrients["protein"] is None


def test_to_nutrients_rejects_unexpected_unit():
    with pytest.raises(TurkompParseError, match="birim"):
        to_nutrients({"ENERC": ("kJ", 92.0)})


def test_component_map_covers_dictionary():
    assert set(COMPONENTS) | {"copper", "vitamin_a"} == NUTRIENT_CODES


def test_turkomp_file_is_valid():
    names = [f["name"] for f in TURKOMP_FOODS]
    usda_terms = {t for f in USDA_FOODS for t in [f["name"], *f["aliases"]]}

    assert len(TURKOMP_FOODS) >= 40
    assert len(names) == len(set(names))
    assert not set(names) & usda_terms
    for food in TURKOMP_FOODS:
        assert food["category"] in FOOD_CATEGORIES
        assert set(food["tags"]) <= set(FOOD_TAGS)
        assert set(food["tags"].values()) <= SOURCE_IDS
        assert set(food["allergens"]) <= set(ALLERGENS)
        assert set(food["allergens"].values()) <= set(ALLERGEN_CERTAINTIES)
        assert food["portions"] and all(g > 0 for g in food["portions"].values())
        assert set(food["nutrients"]) == NUTRIENT_CODES
        assert food["nutrients"]["energy"] is not None
        assert food["status"] == "measured"
        assert food["source_version"] == SOURCE_VERSION
        assert food["turkomp_code"].replace(".", "").isdigit()


def test_seed_turkomp_foods_loads_catalog(seeded):
    sucuk = repo.get_food_by_name(seeded, "sucuk")
    values = repo.get_food_nutrients(seeded, sucuk.food_id)

    assert len(repo.list_foods(seeded)) == len(USDA_FOODS) + len(TURKOMP_FOODS)
    assert sucuk.source == "TürKomp"
    assert sucuk.source_ref == "12.02.0075"
    assert values["energy"].status == "measured"
    assert values["vitamin_a"].is_missing
    assert "TürKomp" in values["energy"].source_note


def test_turkomp_foods_are_found_by_alias(seeded):
    assert {f.name for f in repo.find_foods(seeded, "pekmez")} == {"dut pekmezi", "üzüm pekmezi"}
    assert [f.name for f in repo.find_foods(seeded, "döner")] == ["et döner"]


def test_seed_turkomp_foods_requires_nutrient_dictionary(db):
    with pytest.raises(SeedError, match="sözlüğü"):
        seed_turkomp_foods(db)


def test_seed_turkomp_foods_rejects_food_without_values(db, tmp_path):
    seed_nutrients(db)
    record = {k: v for k, v in TURKOMP_FOODS[0].items() if k != "nutrients"}
    path = tmp_path / "turkomp_foods.json"
    path.write_text(json.dumps([record], ensure_ascii=False), encoding="utf-8")

    with pytest.raises(SeedError, match="fetch_turkomp_foods"):
        seed_turkomp_foods(db, path)


def test_turkomp_food_cannot_overwrite_usda_food(seeded, tmp_path):
    record = dict(TURKOMP_FOODS[0], name="mercimek")
    path = tmp_path / "turkomp_foods.json"
    path.write_text(json.dumps([record], ensure_ascii=False), encoding="utf-8")

    with pytest.raises(SeedError, match="başka kaynaklı"):
        seed_turkomp_foods(seeded, path)
