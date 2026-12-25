from __future__ import annotations

import ast
import dataclasses
import json
import random
from pathlib import Path

import pytest

from besin_sinerji.api.payloads import label_payload
from besin_sinerji.data import condition_repository, label_repository, rule_repository
from besin_sinerji.data.db import connect
from besin_sinerji.data.models import Allergy, UserProfile
from besin_sinerji.data.schema import ALLERGENS, DIET_PATTERNS
from besin_sinerji.rules import label as label_rules
from scripts.build_mobile_catalog import build_catalog
from tests.mobile_runner import phone

BASE = UserProfile(30, "female", 165.0, 60.0, "low_active")
TRACES = (
    "Eser miktarda {} ve {} içerebilir.",
    "Alerjen uyarısı: {}, {}",
    "{} içermez. {} içerir.",
    "Aynı hatta {} ve {} işlenmektedir.",
    "{} ve {} bulunma ihtimali vardır",
    "İz miktarda {} içerebilir. Besin Değerleri 100 g için enerji 200 kcal, {}",
)


@pytest.fixture(scope="module")
def conn(tmp_path_factory):
    path = tmp_path_factory.mktemp("etiket") / "katalog.db"
    build_catalog(path)
    conn = connect(path)
    conn.execute("CREATE TABLE LabelExplanation (term_key, term, recognized, description, tags, model)")
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def ingredients(conn):
    return label_repository.list_label_ingredients(conn)


@pytest.fixture(scope="module")
def terms(conn, ingredients):
    found = [t for i in ingredients for t in (i.name, *i.aliases, *([i.e_code] if i.e_code else []))]
    return found + [t for f in label_repository.list_label_functions(conn) for t in (f.name, *f.aliases)]


@pytest.fixture(scope="module")
def profiles(conn):
    codes = [c.code for c in condition_repository.list_conditions(conn) if c.code != "pregnancy"]
    everything = dataclasses.replace(
        BASE,
        life_stage="pregnant",
        diet_pattern="vegan",
        conditions=tuple(sorted(codes)),
        allergies=tuple(Allergy(a) for a in sorted(ALLERGENS)),
        health_context="gut hastasıyım",
    )
    rng = random.Random(3)
    some = [
        dataclasses.replace(
            BASE,
            diet_pattern=diet,
            conditions=tuple(sorted(rng.sample(codes, 4))),
            allergies=tuple(Allergy(a, rng.choice(["allergy", "intolerance"])) for a in sorted(rng.sample(ALLERGENS, 4))),
        )
        for diet in DIET_PATTERNS
    ]
    return [BASE, everything, *some]


@pytest.fixture
def compare(conn, ingredients, profiles, monkeypatch):
    matcher = label_rules.LabelMatcher(ingredients, label_repository.list_label_functions(conn))
    monkeypatch.setattr(label_rules, "LabelMatcher", lambda *_: matcher)
    monkeypatch.setattr(label_repository, "list_label_ingredients", lambda _: ingredients)
    conditions = condition_repository.list_conditions(conn)
    all_sources = rule_repository.list_sources(conn)

    def run(cases: list[tuple[int, str]]) -> None:
        calls = [["saveProfile", _payload(p)] for p in profiles]
        calls += [["checkLabel", number + 1, text] for number, text in cases]
        answers = phone(calls)[len(profiles) :]
        wrong = []
        for (number, text), actual in zip(cases, answers, strict=True):
            profile = profiles[number]
            result = label_rules.analyze_label(conn, text.strip(), profile)
            sources = [s for s in all_sources if s.source_id in result.source_ids]
            expected = json.loads(json.dumps(label_payload(result, profile, conditions, sources)))
            if actual != {"ok": expected}:
                keys = [k for k in expected if expected[k] != actual.get("ok", {}).get(k)]
                wrong.append((number, text, [(k, expected[k], actual.get("ok", {}).get(k)) for k in keys[:2]]))
        assert not wrong, f"{len(wrong)} fark: {wrong[:3]}"

    return run


def _payload(profile: UserProfile) -> dict:
    skipped = ("user_id", "created_at", "updated_at")
    return {k: v for k, v in dataclasses.asdict(profile).items() if k not in skipped}


def test_every_term_matches(compare, terms):
    lines = [", ".join(terms[i : i + 6]) for i in range(0, len(terms), 6)]
    compare([(1, line) for line in lines] + [(0, line.replace("i", "İ").upper()) for line in lines])


def test_labels_in_other_tests_match(compare):
    texts = set()
    for name in ("test_label_analysis", "test_label_data", "test_label_explainer", "test_label_reader", "test_api"):
        tree = ast.parse((Path(__file__).parent / f"{name}.py").read_text(encoding="utf-8"))
        texts |= {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    texts = sorted(t for t in texts if t.strip())
    compare([(number, text) for text in texts for number in (1, 2)])


def test_random_labels_match(compare, terms, profiles):
    rng = random.Random(11)

    def misspelled(term: str) -> str:
        at = rng.randrange(len(term))
        return term[:at] + rng.choice(["", term[at] * 2, "e", "ı"]) + term[at + 1 :]

    def item(depth: int = 0) -> str:
        term = rng.choice(terms)
        roll = rng.random()
        if roll < 0.12:
            term = misspelled(term)
        elif roll < 0.2:
            term = f"{term} (%{rng.randint(1, 90)},{rng.randint(1, 9)})"
        elif roll < 0.3:
            term = f"{rng.choice(['organik', 'glutensiz', 'toz', 'laktozsuz', 'zırtapoz'])} {term}"
        elif roll < 0.5 and depth < 2:
            opened, closed = rng.choice(["()", "[]", "{}"])
            term = f"{term} {opened}{', '.join(item(depth + 1) for _ in range(rng.randint(1, 3)))}{closed}"
        elif roll < 0.57:
            term = f"{term}: {item(2)}"
        elif roll < 0.64:
            term = term + rng.choice(["ları", "den", "lı", "nın", "\n", "*", "-\nli"])
        return term if rng.random() < 0.7 else term.replace("i", "İ").upper()

    cases = []
    for _ in range(1200):
        text = rng.choice([", ", ", ", "; ", ",\n", "\n", " ve "]).join(item() for _ in range(rng.randint(1, 9)))
        text = rng.choice(["", "", "Ürün adı: Bisküvi. İçindekiler: ", "İÇİNDEKİLER\n"]) + text
        if rng.random() < 0.6:
            text += rng.choice([". ", ".\n", "\n", " "]) + rng.choice(TRACES).format(rng.choice(terms), rng.choice(terms))
        cases.append((rng.randrange(len(profiles)), text))
    compare(cases)


def test_errors_match():
    assert phone([["checkLabel", 1, "  "], ["checkLabel", 1, "su"]]) == [
        {"error": "Önce içindekiler listesini yaz.", "status": 422},
        {"error": "Profil bulunamadı. Silinmiş olabilir.", "status": 404},
    ]
