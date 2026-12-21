import json
import re

import pytest

from besin_sinerji.config import PROJECT_ROOT, SEED_DIR
from besin_sinerji.facts import DRAWINGS_FILE, drawings, slides


CONTENT = json.loads((SEED_DIR / "food_facts.json").read_text(encoding="utf-8"))
FACTS = CONTENT["facts"]
FOODS = {f["name"]: f["nutrients"] for f in json.loads((SEED_DIR / "foods.json").read_text(encoding="utf-8"))}
SPRITE = DRAWINGS_FILE.read_text(encoding="utf-8")
CSS = (PROJECT_ROOT / "app" / "facts.css").read_text(encoding="utf-8")


def test_there_are_100_different_facts():
    assert len(FACTS) == 100
    assert len({f["title"] for f in FACTS}) == 100
    assert len({f["text"] for f in FACTS}) == 100


def test_every_drawing_is_defined_once_and_used():
    ids = re.findall(r'id="([^"]+)"', SPRITE)
    symbols = re.findall(r'<symbol id="([^"]+)"', SPRITE)

    assert len(ids) == len(set(ids))
    assert {name for f in FACTS for name in f["art"]} == set(symbols)


def test_every_source_is_defined_and_used():
    assert {f["source"] for f in FACTS} == set(CONTENT["sources"])
    assert all(s["url"].startswith("https://") for s in CONTENT["sources"].values())


def test_neighbouring_facts_have_different_colours():
    tones = [f["tone"] for f in FACTS]

    assert all(f".{tone} {{" in CSS for tone in tones)
    assert all(tone != tones[i - 1] for i, tone in enumerate(tones))


@pytest.mark.parametrize("fact", FACTS, ids=lambda f: f["title"])
def test_values_match_the_food_table(fact):
    if "figure" in fact:
        food, nutrient = fact["figure"]
        assert FOODS[food][nutrient] is not None
    for food, nutrient, value in fact.get("checks", []):
        assert FOODS[food][nutrient] == pytest.approx(value)


def test_slides_are_ready_to_show():
    for fact, slide in zip(FACTS, slides(), strict=True):
        assert (slide["figure"] is not None) == ("figure" in fact)
        assert set(slide["art"]) <= set(drawings())
        if slide["compare"]:
            assert max(row["share"] for row in slide["compare"]) == 100
