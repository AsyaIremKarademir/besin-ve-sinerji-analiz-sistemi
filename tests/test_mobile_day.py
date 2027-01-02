from __future__ import annotations

import dataclasses
import random
import shutil
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from besin_sinerji.api.server import KEY_HEADER, create_app
from besin_sinerji.config import load_settings
from besin_sinerji.data.db import connect, get_connection
from besin_sinerji.data.food_repository import all_food_terms
from besin_sinerji.evaluation import load_cases
from besin_sinerji.service import prepare_database
from scripts.build_mobile_catalog import CATALOG_PATH
from tests.mobile_runner import phone
from tests.test_mobile_gemini import PROFILE
from tests.test_mobile_meals import _difference as difference

VEGAN = {**PROFILE, "goal": "gain", "diet_pattern": "vegan", "conditions": ["ckd", "diabetes", "warfarin"], "allergies": []}
PREGNANT = {**PROFILE, "life_stage": "pregnant", "conditions": ["hemochromatosis"], "diet_pattern": "vegetarian"}
MAN = {
    **PROFILE,
    "sex": "male",
    "age": 72,
    "weight_kg": 93.0,
    "activity_level": "active",
    "goal": "lose",
    "conditions": [],
    "allergies": [{"allergen": a, "kind": "intolerance", "note": None} for a in ("gluten", "fish")],
}
PLAIN = {**PROFILE, "conditions": [], "allergies": []}
KEEPS_LAST_ID = ["sendMeal", 5, "100 g elma", True]
PROFILES = [PROFILE, VEGAN, PREGNANT, MAN, PLAIN]


def tidy(value, hidden=()):
    if isinstance(value, dict):
        return {k: tidy(v, hidden) for k, v in value.items() if k not in hidden}
    if isinstance(value, list):
        return [tidy(v, hidden) for v in value]
    return round(value, 8) if isinstance(value, float) else value


@pytest.fixture(scope="session")
def ready_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("hazir") / "deneme.db"
    with get_connection(path) as conn:
        prepare_database(conn)
    return path


@pytest.fixture
def both(tmp_path, ready_db):
    shutil.copy(ready_db, tmp_path / "deneme.db")
    settings = load_settings(env_file=tmp_path / "olmayan.env")
    settings = dataclasses.replace(settings, db_path=tmp_path / "deneme.db", gemini_api_key=None)
    app = create_app(settings, "a")
    computer = TestClient(app, headers={KEY_HEADER: "a"})

    def run(steps):
        requests = {
            "sendMeal": lambda i, text, save: ("POST", "/meals/chat", {"profile_id": i, "text": text, "save": save}),
            "clearChat": lambda i: ("DELETE", f"/meals/chat/{i}", None),
            "today": lambda i: ("GET", f"/profiles/{i}/today", None),
            "history": lambda i: ("GET", f"/profiles/{i}/history", None),
            "deleteMeal": lambda i, meal: ("DELETE", f"/profiles/{i}/history/{meal}", None),
            "deleteHistory": lambda i: ("DELETE", f"/profiles/{i}/history", None),
            "exportData": lambda i, _: ("GET", f"/profiles/{i}/export", None),
            "deleteProfile": lambda i: ("DELETE", f"/profiles/{i}", None),
        }
        expected = []
        for profile in PROFILES:
            assert computer.post("/profiles", json=profile).status_code == 201
        for name, *args in steps:
            method, path, body = requests[name](*args)
            response = computer.request(method, path, json=body)
            data = response.json()
            expected.append({"ok": data} if response.status_code == 200 else {"error": data["detail"], "status": response.status_code})
        actual = phone([*(["saveProfile", p] for p in PROFILES), *steps])[len(PROFILES) :]
        hidden = ("time", "exported_at", "app_version", "created_at", "updated_at")
        for step, want, got in zip(steps, expected, actual, strict=True):
            got, want = tidy(got, hidden), tidy(want, hidden)
            if step[0] == "today" and "ok" in want:
                for slot in (*got["ok"]["log"]["slots"], *want["ok"]["log"]["slots"]):
                    slot["foods"].sort(key=str)
            assert got == want, (step, difference(want, got))
        return actual

    return run


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_days_match(both, seed):
    rng = random.Random(seed)
    with closing(connect(CATALOG_PATH)) as catalog:
        terms = sorted(all_food_terms(catalog))
    texts = [case.text for case in load_cases()]
    steps = []
    for _ in range(45):
        profile = rng.randint(1, len(PROFILES))
        food = rng.choice(terms)
        text = rng.choice([rng.choice(texts), f"1 porsiyon {food}", f"{food} yedim, 200 g {rng.choice(terms)}", f"100 g {food} da ekle"])
        steps += [["sendMeal", profile, text, rng.random() < 0.5], ["today", profile]]
        roll = rng.random()
        if roll < 0.1:
            steps += [["clearChat", profile], ["today", profile]]
        elif roll < 0.25:
            steps += [KEEPS_LAST_ID, ["deleteMeal", rng.randint(1, 4), rng.randint(1, 30)], ["today", profile]]
        elif roll < 0.3:
            steps += [KEEPS_LAST_ID, ["deleteHistory", rng.randint(1, 4)], ["today", profile]]
    for profile in range(1, len(PROFILES) + 1):
        steps += [["history", profile], ["exportData", profile, "1"]]
    both(steps)


def test_empty_and_missing_records_match(both):
    both(
        [
            *(["today", n] for n in range(1, len(PROFILES) + 1)),
            ["history", 1],
            ["sendMeal", 1, "2 yumurta", True],
            ["deleteMeal", 2, 1],
            ["deleteMeal", 1, 1],
            ["deleteMeal", 1, 1],
            ["deleteHistory", 1],
            ["deleteProfile", 1],
            *([name, 1] for name in ("today", "history", "deleteHistory", "clearChat")),
            ["exportData", 1, "1"],
        ]
    )


def test_deleted_meal_is_not_replaced():
    results = phone(
        [
            *(["saveProfile", p] for p in (PLAIN, MAN)),
            ["sendMeal", 1, "Sabah 2 yumurta", True],
            ["deleteMeal", 1, 1],
            ["sendMeal", 2, "Sabah 100 g elma", True],
            ["sendMeal", 1, "Sabah 1 muz da ekle", True],
            ["history", 1],
            ["history", 2],
        ]
    )
    first, second = results[-2]["ok"], results[-1]["ok"]
    assert [m["text"] for m in first] == ["Sabah 1 muz da ekle"]
    assert [m["text"] for m in second] == ["Sabah 100 g elma"]
