from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Iterable
from pathlib import Path

SOURCE_VERSION = "USDA FoodData Central, SR Legacy (2018-04)"

NUTRIENT_NUMBERS = {
    "energy": "208",
    "protein": "203",
    "carbohydrate": "205",
    "fat": "204",
    "fiber": "291",
    "iron": "303",
    "calcium": "301",
    "zinc": "309",
    "magnesium": "304",
    "potassium": "306",
    "sodium": "307",
    "copper": "312",
    "vitamin_c": "401",
    "vitamin_a": "320",
    "vitamin_d": "328",
    "vitamin_e": "323",
    "vitamin_k": "430",
    "vitamin_b12": "418",
    "folate": "435",
}


def apply_usda_values(food: dict, fdc_id: str, nutrients: dict[str, float | None]) -> None:
    food["fdc_id"] = str(fdc_id)
    food["source_version"] = SOURCE_VERSION
    food["status"] = "measured"
    food["nutrients"] = {code: nutrients.get(code) for code in NUTRIENT_NUMBERS}


def apply_derived(foods: list[dict]) -> None:
    by_name = {f["name"]: f for f in foods}
    for food in foods:
        derived = food.get("derived_from")
        if not derived:
            continue
        base = by_name[derived["food"]]
        factor = derived["factor"]
        food["nutrients"] = {
            code: None if value is None else round(value * factor, 3)
            for code, value in base["nutrients"].items()
        }
        food["status"] = "estimated"
        food["source_version"] = f"{derived['food']} × {factor}"


class SrLegacyArchive:
    def __init__(self, zip_path: Path) -> None:
        self.zip_path = zip_path
        self._zip = zipfile.ZipFile(zip_path)

    def _rows(self, table: str) -> Iterable[dict[str, str]]:
        name = next(n for n in self._zip.namelist() if n.endswith(f"/{table}.csv"))
        with self._zip.open(name) as raw:
            yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8"))

    def food_ids(self, descriptions: Iterable[str]) -> dict[str, str]:
        wanted = set(descriptions)
        return {
            row["description"]: row["fdc_id"]
            for row in self._rows("food")
            if row["description"] in wanted
        }

    def nutrient_values(self, fdc_ids: Iterable[str]) -> dict[str, dict[str, float]]:
        code_by_id = {}
        numbers = {number: code for code, number in NUTRIENT_NUMBERS.items()}
        for row in self._rows("nutrient"):
            number = row["nutrient_nbr"].split(".")[0]
            if number in numbers:
                code_by_id[row["id"]] = numbers[number]

        wanted = set(fdc_ids)
        values: dict[str, dict[str, float]] = {fdc_id: {} for fdc_id in wanted}
        for row in self._rows("food_nutrient"):
            code = code_by_id.get(row["nutrient_id"])
            if code and row["fdc_id"] in wanted and row["amount"] != "":
                values[row["fdc_id"]][code] = float(row["amount"])
        return values

    def close(self) -> None:
        self._zip.close()
