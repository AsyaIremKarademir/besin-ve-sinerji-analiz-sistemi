from __future__ import annotations

import pytest

from besin_sinerji.text.portion import parse_number_token, parse_quantity, resolve_portion

PORTIONS = {"adet": 50.0, "dilim": 25.0, "su bardağı": 200.0, "kase": 250.0}


@pytest.mark.parametrize(
    "token, expected",
    [("2", 2.0), ("1,5", 1.5), ("1.5", 1.5), ("1/2", 0.5), ("üç", 3.0), ("yarım", 0.5), ("çeyrek", 0.25), ("1/0", None), ("elma", None)],
)
def test_parse_number_token(token, expected):
    assert parse_number_token(token) == expected


@pytest.mark.parametrize(
    "tokens, expected",
    [(["bir", "buçuk", "bardak"], (1.5, 2)), (["2", "1/2", "bardak"], (2.5, 2)), (["iki", "dilim"], (2.0, 1)), (["0", "elma"], None)],
)
def test_parse_quantity(tokens, expected):
    assert parse_quantity(tokens, 0) == expected


def test_gram_amount_is_given():
    portion = resolve_portion(1.5, "kg", PORTIONS)

    assert (portion.amount_g, portion.status, portion.note) == (1500.0, "given", None)


def test_volume_is_converted_with_note():
    portion = resolve_portion(250, "ml", None)

    assert portion.amount_g == 250.0
    assert portion.status == "estimated"
    assert "1 ml ≈ 1 g" in portion.note


def test_household_measure_uses_food_portion():
    portion = resolve_portion(2, "dilim", PORTIONS)

    assert (portion.amount_g, portion.status) == (50.0, "estimated")
    assert "1 dilim ≈ 25 g" in portion.note


def test_unit_alias_is_explained():
    portion = resolve_portion(1, "bardak", PORTIONS)

    assert portion.amount_g == 200.0
    assert "su bardağı" in portion.note


def test_count_without_unit_uses_piece():
    portion = resolve_portion(3, None, PORTIONS)

    assert portion.amount_g == 150.0
    assert "adet" in portion.note


def test_count_without_unit_falls_back_to_serving():
    assert resolve_portion(1, None, {"porsiyon": 200.0}).amount_g == 200.0


@pytest.mark.parametrize(
    "quantity, unit, portions, vague",
    [
        (None, None, PORTIONS, None),
        (None, None, PORTIONS, "biraz"),
        (1, "tabak", PORTIONS, None),
        (2, None, {"kase": 250.0}, None),
        (None, "g", PORTIONS, None),
        (1, "kase", None, None),
    ],
)
def test_unknown_amount_is_never_invented(quantity, unit, portions, vague):
    portion = resolve_portion(quantity, unit, portions, vague)

    assert portion.amount_g is None
    assert portion.status == "unknown"
    assert portion.note


def test_unknown_measure_lists_known_ones():
    assert "dilim" in resolve_portion(1, "tabak", PORTIONS).note
