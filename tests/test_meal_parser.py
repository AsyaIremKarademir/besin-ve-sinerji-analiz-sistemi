from __future__ import annotations

import pytest

from besin_sinerji.data import food_repository as repo
from besin_sinerji.data import meal_repository
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.schema import MEAL_TEXT_MAX_LENGTH, create_schema
from besin_sinerji.data.seed import seed_all
from besin_sinerji.text.matching import FoodIndex, stems
from besin_sinerji.text.parser import detect_meal_time, parse_meal


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    create_schema(connection)
    seed_all(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def index(conn):
    return FoodIndex.from_connection(conn)


def _items(index, text):
    return {i.food_name or "/".join(n for _, n in i.candidates): i for i in parse_meal(index, text).items}


def test_index_covers_catalog(conn, index):
    assert len(index.names) == len(repo.list_foods(conn))
    assert {"kase", "dilim", "su bardağı", "g", "ml", "adet"} <= set(index.units.values())


def test_scenario_meal_is_split_into_items(index):
    result = parse_meal(index, "Öğlen 1 kase mercimek çorbası ve 2 dilim tam buğday ekmeği yedim, yanında bir bardak ayran")

    assert result.meal_time == "lunch"
    assert [i.food_name for i in result.items] == ["mercimek çorbası", "tam buğday ekmeği", "ayran"]
    assert [i.amount_g for i in result.items] == [250.0, 50.0, 200.0]
    assert all(i.portion_status == "estimated" for i in result.items)
    assert result.unrecognized == ()


def test_items_without_separators(index):
    items = _items(index, "kahvaltıda 2 yumurta 1 dilim beyaz peynir yarım simit")

    assert items["yumurta"].quantity == 2
    assert items["beyaz peynir"].unit == "dilim"
    assert items["simit"].amount_g == 55.0


def test_gram_amount_is_given(index):
    item = _items(index, "200 g tavuk göğsü")["tavuk göğsü"]

    assert (item.amount_g, item.portion_status, item.portion_note) == (200.0, "given", None)


def test_portion_after_food_is_attached(index):
    items = _items(index, "ekmek 2 dilim 1 bardak süt")

    assert items["beyaz ekmek"].text == "ekmek 2 dilim"
    assert items["beyaz ekmek"].amount_g == 50.0
    assert items["süt"].amount_g == 200.0


def test_unit_is_preferred_over_food_with_same_word(index):
    items = _items(index, "1 su bardağı süt, 1 çay kaşığı tarçın")

    assert set(items) == {"süt", "tarçın"}
    assert items["tarçın"].unit == "çay kaşığı"


def test_food_name_starting_with_number_word(index):
    items = _items(index, "yarım yağlı süt ve az yağlı süt")

    assert set(items) == {"yarım yağlı süt", "az yağlı süt"}
    assert all(i.quantity is None for i in items.values())


def test_text_without_turkish_letters_matches(index):
    item = _items(index, "mercimek corbasi")["mercimek çorbası"]

    assert item.match_method == "folded"
    assert item.match_confidence == 0.95


def test_suffixed_word_matches_by_stem(index):
    item = _items(index, "ekmeği")["beyaz ekmek"]

    assert item.match_method == "stem"
    assert stems("ekmegi")[-1] == "ekmek"


def test_typo_matches_with_lower_confidence(index):
    item = _items(index, "1 kase mercimekk çorbası")["mercimek çorbası"]

    assert item.match_method == "fuzzy"
    assert item.match_confidence < 0.9
    assert item.needs_clarification


def test_ambiguous_term_asks_for_clarification(index):
    item = parse_meal(index, "1 porsiyon pilav").items[0]

    assert item.food_id is None
    assert {n for _, n in item.candidates} == {"bulgur", "pirinç pilavı"}
    assert item.amount_g is None
    assert item.needs_clarification
    with pytest.raises(ValueError):
        item.to_meal_item()


def test_missing_amount_is_not_invented(index):
    items = _items(index, "biraz peynir ve çay")

    assert items["çay"].portion_status == "unknown"
    assert items["çay"].amount_g is None
    assert "biraz" in items["beyaz peynir/kaşar peyniri"].portion_note


def test_unknown_measure_is_reported(index):
    item = _items(index, "1 tabak kuru fasulye")["kuru fasulye"]

    assert item.amount_g is None
    assert "tabak" in item.portion_note


def test_unrecognized_words_are_listed(index):
    result = parse_meal(index, "elma ve xyzzy")

    assert result.unrecognized == ("xyzzy",)
    assert result.needs_clarification


@pytest.mark.parametrize(
    "text, expected",
    [("sabah kahvaltısı", "breakfast"), ("öğle yemeğinde", "lunch"), ("Akşam", "dinner"), ("ara öğün", "snack"), ("elma", "unknown")],
)
def test_detect_meal_time(text, expected):
    assert detect_meal_time(text) == expected


@pytest.mark.parametrize("text", ["", "   ", "a" * (MEAL_TEXT_MAX_LENGTH + 1)])
def test_invalid_text_is_rejected(index, text):
    with pytest.raises(ValueError):
        parse_meal(index, text)


def test_parsed_items_can_be_saved(conn, index):
    result = parse_meal(conn, "1 kase mercimek çorbası ve çay")

    meal_id = meal_repository.create_meal(conn, result.raw_text, meal_time=result.meal_time)
    meal_repository.add_meal_items(conn, meal_id, [i.to_meal_item() for i in result.items])
    meal = meal_repository.get_meal(conn, meal_id)

    assert [i.food_name for i in meal.items] == ["mercimek çorbası", "çay"]
    assert meal.needs_clarification


def test_missing_amount_warns_user_with_example(index):
    warnings = parse_meal(index, "1 kase mercimek çorbası ve çay").warnings

    assert len(warnings) == 1
    assert warnings[0].startswith("Çay için miktar yazmadın")
    assert "hesaba katılmadı" in warnings[0]
    assert "1 çay bardağı çay" in warnings[0]


def test_warning_capitalizes_turkish_letters(index):
    assert parse_meal(index, "ıspanak yemeği").warnings[0].startswith("Ispanak yemeği için")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("biraz beyaz peynir", "belirsiz"),
        ("1 tabak kuru fasulye", "'tabak' ölçüsünü grama çeviremedim"),
        ("1 porsiyon pilav", "Hangisini kastettin"),
        ("1 kase mercimekk çorbası", "olarak anladım"),
        ("2 elma ve xyzzy", "'xyzzy' ifadesini tanıyamadım"),
    ],
)
def test_each_problem_has_a_user_warning(index, text, expected):
    warnings = parse_meal(index, text).warnings

    assert any(expected in w for w in warnings)


def test_clear_meal_has_no_warnings(index):
    assert parse_meal(index, "200 g tavuk göğsü ve 1 kase mercimek çorbası").warnings == ()
