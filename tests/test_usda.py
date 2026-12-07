from __future__ import annotations

import zipfile

import pytest

from besin_sinerji.data.usda import (
    NUTRIENT_NUMBERS,
    SOURCE_VERSION,
    SrLegacyArchive,
    apply_derived,
    apply_usda_values,
)

FOLDER = "FoodData_Central_sr_legacy_food_csv_2018-04"


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "sr_legacy.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            f"{FOLDER}/food.csv",
            '"fdc_id","data_type","description","food_category_id","publication_date"\n'
            '"172421","sr_legacy_food","Lentils, mature seeds, cooked, boiled, without salt","16","2019-04-01"\n'
            '"168462","sr_legacy_food","Spinach, raw","11","2019-04-01"\n',
        )
        z.writestr(
            f"{FOLDER}/nutrient.csv",
            '"id","name","unit_name","nutrient_nbr","rank"\n'
            '"1008","Energy","KCAL","208.0","300"\n'
            '"1089","Iron, Fe","MG","303.0","5400"\n'
            '"1003","Protein","G","203.0","600"\n'
            '"1253","Cholesterol","MG","601.0","15700"\n',
        )
        z.writestr(
            f"{FOLDER}/food_nutrient.csv",
            '"id","fdc_id","nutrient_id","amount"\n'
            '"1","172421","1008","116"\n'
            '"2","172421","1089","3.33"\n'
            '"3","172421","1253","0"\n'
            '"4","168462","1008","23"\n'
            '"5","168462","1089",""\n',
        )
    reader = SrLegacyArchive(path)
    yield reader
    reader.close()


def test_food_ids_match_exact_descriptions(archive):
    ids = archive.food_ids(["Spinach, raw", "Spinach, cooked", "Lentils, mature seeds, cooked, boiled, without salt"])

    assert ids == {
        "Spinach, raw": "168462",
        "Lentils, mature seeds, cooked, boiled, without salt": "172421",
    }


def test_nutrient_values_keep_only_known_codes_and_skip_blanks(archive):
    values = archive.nutrient_values(["172421", "168462"])

    assert values["172421"] == {"energy": 116.0, "iron": 3.33}
    assert values["168462"] == {"energy": 23.0}


def test_apply_usda_values_marks_unmeasured_as_none():
    food = {"name": "ıspanak"}

    apply_usda_values(food, 168462, {"energy": 23.0})

    assert food["fdc_id"] == "168462"
    assert food["status"] == "measured"
    assert food["source_version"] == SOURCE_VERSION
    assert set(food["nutrients"]) == set(NUTRIENT_NUMBERS)
    assert food["nutrients"]["energy"] == 23.0
    assert food["nutrients"]["iron"] is None


def test_apply_derived_scales_base_food_and_keeps_missing():
    foods = [
        {"name": "yoğurt", "nutrients": {"energy": 61.0, "calcium": 121.0, "vitamin_k": None}},
        {"name": "ayran", "derived_from": {"food": "yoğurt", "factor": 0.5}},
    ]

    apply_derived(foods)

    assert foods[1]["nutrients"] == {"energy": 30.5, "calcium": 60.5, "vitamin_k": None}
    assert foods[1]["status"] == "estimated"
    assert foods[1]["source_version"] == "yoğurt × 0.5"
