from __future__ import annotations

import dataclasses
import json
import random
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from besin_sinerji.api.server import KEY_HEADER, create_app
from besin_sinerji.config import PROJECT_ROOT, load_settings
from besin_sinerji.data.condition_repository import list_conditions
from besin_sinerji.data.db import get_connection
from besin_sinerji.data.schema import ACTIVITY_LEVELS, ALLERGENS, DIET_PATTERNS, GOALS

RUNNER = PROJECT_ROOT / "mobil" / "test" / "run.mjs"
KEY = "deneme"
BASE = {
    "display_name": "Deneme",
    "age": 30,
    "sex": "female",
    "life_stage": "none",
    "height_cm": 165.0,
    "weight_kg": 60.0,
    "activity_level": "low_active",
    "diet_pattern": "omnivore",
    "goal": "general",
    "health_context": None,
    "conditions": [],
    "allergies": [],
}
ERRORS = [
    {"age": 17},
    {"age": 121, "height_cm": 90.0, "weight_kg": 20.0},
    {"height_cm": 1.65},
    {"height_cm": 250.0, "weight_kg": 30.0},
    {"sex": "male", "life_stage": "pregnant"},
    {"age": 51, "life_stage": "lactating"},
    {"age": 17, "life_stage": "pregnant", "display_name": "a" * 51},
    {"health_context": "ş" * 201},
    {"conditions": ["olmayan"], "goal": "uçmak"},
    {"allergies": [{"allergen": "tavuk", "kind": "allergy", "note": None}]},
    {"allergies": [{"allergen": "milk", "kind": "allergy", "note": "n" * 101}]},
]
VALID = [
    {},
    {"display_name": "  Ayşe   Nur ", "health_context": "   "},
    {"life_stage": "pregnant", "goal": "lose", "conditions": ["celiac"]},
    {"life_stage": "lactating", "health_context": "Şekerim var, TANSİYON ilacı\nkullanıyorum"},
    {
        "allergies": [
            {"allergen": "milk", "kind": "intolerance", "note": " biraz  dokunuyor "},
            {"allergen": "egg", "kind": "allergy", "note": None},
            {"allergen": "milk", "kind": "allergy", "note": None},
        ]
    },
]


def phone(calls: list[list]) -> list[dict]:
    result = subprocess.run(
        ["node", "--no-warnings", str(RUNNER)],
        input=json.dumps(calls).encode(),
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    return json.loads(result.stdout)


@pytest.fixture(scope="module")
def computer(tmp_path_factory):
    if shutil.which("node") is None:
        pytest.skip("Node.js kurulu değil")
    folder = tmp_path_factory.mktemp("mobil")
    settings = load_settings(env_file=folder / "olmayan.env")
    settings = dataclasses.replace(settings, db_path=folder / "deneme.db", gemini_api_key=None)
    client = TestClient(create_app(settings, KEY), headers={KEY_HEADER: KEY})
    client.db_path = settings.db_path
    return client


def compare(computer, steps: list[tuple[str, str, list]]) -> None:
    routes = {
        "options": lambda: ("GET", "/options", None),
        "profiles": lambda: ("GET", "/profiles", None),
        "saveProfile": lambda data, i=None: ("PUT", f"/profiles/{i}", data) if i else ("POST", "/profiles", data),
        "details": lambda i: ("GET", f"/profiles/{i}/details", None),
        "deleteProfile": lambda i: ("DELETE", f"/profiles/{i}", None),
    }
    for call, actual in zip(steps, phone(steps), strict=True):
        method, path, body = routes[call[0]](*call[1:])
        response = computer.request(method, path, json=body)
        if response.is_success:
            assert actual == {"ok": response.json()}, call
        else:
            assert actual == {"error": response.json()["detail"], "status": response.status_code}, call


@pytest.fixture(autouse=True)
def clean(computer):
    for profile in computer.get("/profiles").json():
        computer.delete(f"/profiles/{profile['id']}")


def test_options_match(computer):
    compare(computer, [["options"], ["profiles"]])


def test_profile_life_cycle_matches(computer):
    steps = []
    for number, changes in enumerate(VALID, 1):
        steps += [["saveProfile", BASE | changes], ["details", number]]
    steps += [
        ["saveProfile", BASE | VALID[2] | {"age": 41}, 5],
        ["saveProfile", BASE | {"age": 5}, 5],
        ["details", 5],
        ["deleteProfile", 2],
        ["details", 2],
        ["deleteProfile", 2],
        ["saveProfile", BASE, 2],
        ["profiles"],
    ]
    compare(computer, steps)


def test_errors_match(computer):
    compare(computer, [["saveProfile", BASE | changes] for changes in ERRORS] + [["profiles"]])


def test_random_profiles_match(computer):
    with get_connection(computer.db_path) as conn:
        codes = [c.code for c in list_conditions(conn)]
    rng = random.Random(7)
    steps = []
    for number in range(1, 81):
        sex = rng.choice(["female", "male"])
        data = BASE | {
            "age": rng.randint(18, 50),
            "sex": sex,
            "life_stage": rng.choice(["none", "pregnant", "lactating"]) if sex == "female" else "none",
            "height_cm": rng.randint(300, 400) / 2,
            "weight_kg": rng.randint(4500, 11000) / rng.choice([100, 100.0]),
            "activity_level": rng.choice(ACTIVITY_LEVELS),
            "diet_pattern": rng.choice(DIET_PATTERNS),
            "goal": rng.choice(GOALS),
            "conditions": rng.sample(codes, rng.randint(0, 4)),
            "allergies": [
                {"allergen": a, "kind": rng.choice(["allergy", "intolerance"]), "note": None}
                for a in rng.sample(ALLERGENS, rng.randint(0, 3))
            ],
        }
        steps += [["saveProfile", data], ["details", number]]
    compare(computer, steps)


def test_note_hints_match(computer):
    with get_connection(computer.db_path) as conn:
        terms = [t for c in list_conditions(conn) for t in (c.name, *c.aliases)]
    notes = [f"Bende {t} var" for t in terms] + [f"{t.upper()}im, 2{t}" for t in terms]
    notes += [f"{t[:-1]}ğı" for t in terms] + [f"é{t} (x){t}’den" for t in terms]
    compare(computer, [["saveProfile", BASE | {"health_context": n[:200]}] for n in notes])
