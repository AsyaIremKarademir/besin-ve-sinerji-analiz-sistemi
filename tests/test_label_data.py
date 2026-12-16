from __future__ import annotations

from collections import Counter

import pytest

from besin_sinerji.config import SEED_DIR
from besin_sinerji.data.seed import load_json
from besin_sinerji.text.normalize import normalize_term

LEVELS = {"avoid", "limit", "caution", "info", "favor"}
NUTRIENT_TARGETS = {"fat_high", "saturated_fat_high", "sugars_high", "salt_high", "fiber_source"}


def load(name):
    return load_json(SEED_DIR / f"{name}.json")


@pytest.fixture(scope="module")
def ingredients():
    return load("label_ingredients")


@pytest.fixture(scope="module")
def additives():
    return load("additives")


@pytest.fixture(scope="module")
def conditions():
    return load("conditions")


@pytest.fixture(scope="module")
def tag_codes():
    return {t["code"] for t in load("label_tags")}


@pytest.fixture(scope="module")
def tags_by_term(ingredients, additives):
    return {
        normalize_term(term): set(record["tags"])
        for record in [*additives, *ingredients]
        for term in [record["name"], *record["aliases"]]
    }


def test_every_reference_points_to_a_known_source(additives, conditions):
    known = {s["source_id"] for s in load("sources")}
    used = {r["source_id"] for c in conditions for r in c["rules"]}
    used |= {a["source_id"] for a in additives}
    used |= {r["source_id"] for n in ("label_claims", "label_thresholds") for r in load(n)}
    used |= {t["source_id"] for t in load("label_tags")} - {None}

    assert used <= known


def test_every_tag_is_defined(ingredients, additives, conditions, tag_codes):
    used = {t for r in [*ingredients, *additives] for t in r["tags"]}
    targets = {t for c in conditions for r in c["rules"] if r["target_type"] == "tag" for t in r["targets"]}

    assert used | targets <= tag_codes
    assert targets <= used


def test_rules_are_complete(conditions):
    rules = [r for c in conditions for r in c["rules"]]

    assert len({r["rule_id"] for r in rules}) == len(rules)
    assert all(c["rules"] and c["aliases"] for c in conditions)
    assert all(r["level"] in LEVELS and r["message"] and r["evidence"] for r in rules)
    assert all(set(r["targets"]) <= NUTRIENT_TARGETS for r in rules if r["target_type"] == "nutrient")


def test_condition_aliases_are_unambiguous(conditions):
    counts = Counter(normalize_term(a) for c in conditions for a in c["aliases"])

    assert [a for a, n in counts.items() if n > 1] == []
    assert not {"anemi", "kansizlik", "kan sulandirici"} & {normalize_term(a) for a in counts}


def test_same_term_never_has_two_meanings(ingredients, additives):
    seen = {}
    for record in [*ingredients, *additives]:
        for term in [record["name"], *record["aliases"]]:
            tags = seen.setdefault(normalize_term(term), record["tags"])
            assert tags == record["tags"], term


def test_additive_codes_are_unique(additives):
    codes = [a["e_code"] for a in additives]

    assert len(codes) == len(set(codes))
    assert sum(a["permitted_2023"] for a in additives) == 333


@pytest.mark.parametrize(
    ("term", "present", "absent"),
    [
        ("malt özütü", {"gluten"}, set()),
        ("irmik", {"gluten"}, set()),
        ("karabuğday", set(), {"gluten", "gluten_possible"}),
        ("maltodekstrin", set(), {"gluten"}),
        ("maltitol", {"polyol", "sweetener"}, {"gluten"}),
        ("mısır nişastası", set(), {"gluten_possible"}),
        ("modifiye nişasta", {"gluten_possible"}, set()),
        ("peynir altı suyu tozu", {"milk", "lactose"}, set()),
        ("laktik asit", set(), {"milk", "lactose"}),
        ("kakao yağı", set(), {"milk"}),
        ("soya sütü", {"soy"}, {"milk", "lactose"}),
        ("hindistan cevizi", set(), {"tree_nut"}),
        ("acı bakla", {"lupin"}, {"fava"}),
        ("aspartam", {"phenylalanine"}, set()),
        ("sodyum metabisülfit", {"sulfite"}, set()),
        ("sodyum fosfatlar", {"phosphate"}, set()),
        ("amonyum sülfit karamel", set(), {"sulfite"}),
    ],
)
def test_known_terms_have_expected_tags(tags_by_term, term, present, absent):
    tags = tags_by_term[normalize_term(term)]

    assert present <= tags
    assert not absent & tags
