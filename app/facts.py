from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import streamlit as st

from besin_sinerji.config import SEED_DIR
from besin_sinerji.response.format import number


APP_DIR = Path(__file__).resolve().parent
FOOD_VALUE_SOURCES = {"usda", "dri"}
SHORT_NAMES = {"vitamin_a": "A vitamini", "folate": "folat"}


def _read(name: str):
    return json.loads((SEED_DIR / f"{name}.json").read_text(encoding="utf-8"))


def _asset(name: str) -> str:
    return (APP_DIR / name).read_text(encoding="utf-8")


def _figure(food: str, value: float, nutrient: dict) -> dict[str, str]:
    name = SHORT_NAMES.get(nutrient["code"], nutrient["name"])
    if "vitamini" not in name:
        name = name.lower()
    return {
        "value": number(value, 0 if value >= 20 else 1),
        "unit": nutrient["unit"],
        "label": name,
        "food": food,
    }


def _comparison(fact: dict, foods: dict, unit: str) -> list[dict] | None:
    food, code = fact["figure"]
    other = next((name for name, nutrient, _ in fact["checks"] if nutrient == code and name != food), None)
    if other is None:
        return None
    values = [(name, foods[name][code]) for name in (food, other)]
    top = max(value for _, value in values)
    return [
        {"food": name, "amount": f"{number(value, 0 if value >= 20 else 1)} {unit}", "share": round(100 * value / top, 1)}
        for name, value in values
    ]


@lru_cache(maxsize=1)
def slides() -> list[dict]:
    content = _read("food_facts")
    foods = {f["name"]: f["nutrients"] for f in _read("foods")}
    nutrients = {n["code"]: n for n in _read("nutrients")}
    result = []
    for fact in content["facts"]:
        source = content["sources"][fact["source"]]
        label, figure, compare = source["label"], None, None
        if "figure" in fact:
            food, code = fact["figure"]
            figure = _figure(food, foods[food][code], nutrients[code])
            compare = _comparison(fact, foods, nutrients[code]["unit"])
            if fact["source"] not in FOOD_VALUE_SOURCES:
                label = f"USDA; {label}"
        result.append(
            {
                "tone": fact["tone"],
                "art": fact["art"],
                "title": fact["title"],
                "text": fact["text"],
                "figure": figure,
                "compare": compare,
                "source": label,
                "url": source["url"],
            }
        )
    return result


_carousel = st.components.v2.component(
    "food_facts",
    html=_asset("facts.html").replace("<!-- foods -->", _asset("foods.svg")),
    css=_asset("facts.css"),
    js=_asset("facts.js"),
)


def show() -> None:
    _carousel(data=slides(), key="food_facts")
