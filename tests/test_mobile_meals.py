from __future__ import annotations

import ast
import dataclasses
import json
import random
from pathlib import Path

import pytest

from besin_sinerji import service
from besin_sinerji.api.meals import reply_message
from besin_sinerji.assistant.agent import answer
from besin_sinerji.data import condition_repository
from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, UserProfile
from besin_sinerji.data.schema import ALLERGENS, DIET_PATTERNS
from besin_sinerji.evaluation import load_cases
from besin_sinerji.text.matching import FoodIndex
from tests.mobile_runner import phone

BASE = UserProfile(30, "female", 165.0, 60.0, "low_active")
ITEMS = (
    "SELECT i.meal_id, {name} AS food_name, matched_text, amount_g, portion_status, portion_note, match_confidence "
    "FROM MealItem i {join} ORDER BY meal_item_id"
)
MEALS = "SELECT meal_id, user_id, raw_text, meal_time FROM Meal ORDER BY meal_id"
ANALYSES = "SELECT meal_id, nutrient_summary, triggered_rules, response_text FROM AnalysisResult ORDER BY meal_id"
TEST_FILES = (
    "test_meal_parser",
    "test_smart_matching",
    "test_everyday_foods",
    "test_scenarios",
    "test_response",
    "test_conditions",
    "test_service",
    "test_api_meals",
    "test_meal_update",
)


@pytest.fixture(scope="module")
def seeded():
    conn = connect(MEMORY_DB)
    service.prepare_database(conn)
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def index(seeded):
    return FoodIndex.from_connection(seeded)


@pytest.fixture(scope="module")
def profiles(seeded):
    codes = [c.code for c in condition_repository.list_conditions(seeded) if c.code != "pregnancy"]
    rng = random.Random(5)
    everything = dataclasses.replace(
        BASE,
        life_stage="pregnant",
        diet_pattern="vegan",
        conditions=tuple(sorted(codes)),
        allergies=tuple(Allergy(a) for a in sorted(ALLERGENS)),
    )
    some = [
        dataclasses.replace(
            BASE,
            age=rng.choice([19, 45, 55, 72]),
            sex="male",
            weight_kg=rng.choice([71.5, 93.0]),
            activity_level=rng.choice(["sedentary", "active", "very_active"]),
            health_context=rng.choice(["sigara içiyorum", "Kumadin kullanıyorum", None]),
            diet_pattern=diet,
            conditions=tuple(sorted(rng.sample(codes, 4))),
            allergies=tuple(Allergy(a, rng.choice(["allergy", "intolerance"])) for a in sorted(rng.sample(ALLERGENS, 4))),
        )
        for diet in DIET_PATTERNS
    ]
    return [BASE, everything, *some]


@pytest.fixture
def compare(seeded, index, profiles, monkeypatch):
    monkeypatch.setattr(FoodIndex, "from_connection", classmethod(lambda cls, conn: index))
    seeded.execute("SAVEPOINT test")
    stored = [service.save_profile(seeded, p) for p in profiles]
    skipped = ("user_id", "created_at", "updated_at")
    create = [["saveProfile", {k: v for k, v in dataclasses.asdict(p).items() if k not in skipped}] for p in profiles]

    def run(talks: list[tuple[int, list[tuple[str, bool]]]]) -> None:
        calls, expected = [], []
        for number, messages in talks:
            meals: list[service.DayMeal] = []
            for text, save in messages:
                reply = answer(seeded, stored[number], text.strip(), None, (), save, meals)
                if reply.latest.analysis.meal.items:
                    service.update_day(meals, reply.latest, reply.replaced)
                calls.append(["sendMeal", number + 1, text, save])
                expected.append(json.loads(json.dumps(reply_message(reply))))
            calls.append(["clearChat", number + 1])
            expected.append({"ok": True})
        names = {"name": "f.name", "join": "JOIN Food f USING (food_id)"}
        queries = [(ITEMS.format(**names), ITEMS.format(name="food_name", join="")), (MEALS, MEALS), (ANALYSES, ANALYSES)]
        answers = phone([*create, *calls, *(["rows", q] for _, q in queries)])[len(create) :]
        wrong = [
            (call, _difference(want, got.get("ok", got)))
            for call, want, got in zip(calls, expected, answers)
            if got != {"ok": want}
        ]
        assert not wrong, f"{len(wrong)} fark: {wrong[:4]}"
        for (query, _), got in zip(queries, answers[len(calls) :], strict=True):
            rows = [_decoded(dict(r)) for r in seeded.execute(query)]
            wrong = [_difference(a, b) for a, b in zip(rows, map(_decoded, got["ok"]), strict=True) if a != b]
            assert not wrong, f"{len(wrong)} fark: {wrong[:4]}"

    yield run
    seeded.execute("ROLLBACK TO test")
    seeded.execute("RELEASE test")


def _decoded(row: dict) -> dict:
    return {k: json.loads(v) if k in ("nutrient_summary", "triggered_rules") else v for k, v in row.items()}


def _difference(want, got, path: str = ""):
    if isinstance(want, dict) and isinstance(got, dict) and want.keys() == got.keys():
        return next((_difference(want[k], got[k], f"{path}/{k}") for k in want if want[k] != got[k]), None)
    if isinstance(want, list) and isinstance(got, list) and len(want) == len(got):
        return next((_difference(a, b, f"{path}/{i}") for i, (a, b) in enumerate(zip(want, got)) if a != b), None)
    if isinstance(want, str) and isinstance(got, str):
        start = max(0, next((i for i, (a, b) in enumerate(zip(want, got)) if a != b), 0) - 40)
        return path, want[start : start + 160], got[start : start + 160]
    return path, want, got


def _texts() -> list[str]:
    found = {case.text for case in load_cases()}
    for name in TEST_FILES:
        tree = ast.parse((Path(__file__).parent / f"{name}.py").read_text(encoding="utf-8"))
        found |= {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    return sorted(t for t in found if t.strip() and len(t.strip()) <= 1000)


def test_known_meals_match(compare):
    texts = _texts()
    compare([(number, [(text, number == 1)]) for number in (0, 1) for text in texts])


@pytest.mark.parametrize("part", [0, 1, 2])
def test_every_food_name_matches(compare, seeded, part):
    terms = sorted(repo.all_food_terms(seeded))[part::3]
    lines = [", ".join(f"1 {t}" for t in terms[i : i + 4]) for i in range(0, len(terms), 4)]
    lines += [", ".join(f"{t} 1 porsiyon" for t in terms[i : i + 4]).upper() for i in range(0, len(terms), 4)]
    compare([(1 + i % 5, [(line, True)]) for i, line in enumerate(lines)])


@pytest.mark.parametrize("seed", [23, 24, 25])
def test_random_talks_match(compare, seeded, index, profiles, seed):
    rng = random.Random(seed)
    terms = sorted(repo.all_food_terms(seeded))
    units = sorted({u for p in index.portions.values() for u in p}) + ["gram", "gr", "ml", "kg", "litre", "tane", "bardak", "kaşık"]
    heads = ["böreği", "çorbası", "poğaça", "salatası", "omlet", "tost", "pilavı", "makarna", "kek", "suyu", "yemeği"]
    numbers = ["1", "2", "yarım", "çeyrek", "bir buçuk", "1,5", "1/2", "½", "3-4", "100", "250", "bir", "iki", "biraz", "birkaç", "0"]

    def name() -> str:
        term, roll = rng.choice(terms), rng.random()
        if roll < 0.12:
            at = rng.randrange(len(term))
            return term[:at] + rng.choice(["", term[at] * 2, "e", "ı"]) + term[at + 1 :]
        if roll < 0.3:
            return f"{rng.choice(terms)}{rng.choice(['lı', 'li', 'lu', 'siz', 'suz', ''])} {rng.choice(heads)}"
        if roll < 0.4:
            return f"{rng.choice(['peynirli', 'kıymalı ve patatesli', 'zırtapoz', 'ev yapımı', 'şekersiz'])} {term}"
        return term + rng.choice(["", "", "", "yı", "den", "la", "nin", "ları"])

    def item() -> str:
        number, unit, food, roll = rng.choice(numbers), rng.choice(units), name(), rng.random()
        if roll < 0.5:
            return f"{number} {unit} {food}"
        if roll < 0.7:
            return f"{number} {food}"
        if roll < 0.8:
            return f"{food} {number} {unit}"
        return food if roll < 0.9 else f"{food} biraz"

    def meal() -> str:
        text = rng.choice([", ", " ve ", " ile ", " ", "\n", ". ", "; "]).join(item() for _ in range(rng.randint(1, 4)))
        text = rng.choice(["", "", "Sabah ", "Öğlen ", "akşam yemeğinde ", "Ara öğünde "]) + text
        return rng.choice([text, text, text + " yedim", text.replace("i", "İ").upper()])

    talks = []
    for _ in range(150):
        messages = [(meal(), rng.random() < 0.6)]
        while rng.random() < 0.5:
            first = messages[0][0]
            follow = rng.choice([f"{item()} da ekle", f"{item()} unuttum", f"{first}, {item()}", item(), meal()])
            messages.append((follow, rng.random() < 0.6))
        talks.append((rng.randrange(len(profiles)), messages))
    compare(talks)


def test_errors_match():
    assert phone([["sendMeal", 1, "  ", False], ["sendMeal", 1, "a" * 1001, False], ["sendMeal", 1, "elma", False]]) == [
        {"error": "Önce yediklerini yaz.", "status": 422},
        {"error": "Öğün metni en fazla 1000 karakter olabilir", "status": 422},
        {"error": "Profil bulunamadı. Silinmiş olabilir.", "status": 404},
    ]
