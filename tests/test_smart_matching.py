from __future__ import annotations

import pytest

from besin_sinerji import service
from besin_sinerji.analysis import analyze_text
from besin_sinerji.api.meals import meal_card
from besin_sinerji.assistant.tools import build_parse, resolve_items
from besin_sinerji.data import family_repository
from besin_sinerji.data import food_repository as repo
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, UserProfile
from besin_sinerji.data.seed import SeedError, seed_food_defaults, seed_food_families
from besin_sinerji.nutrition.calculation import calculate_meal
from besin_sinerji.response.view import fallback_text
from besin_sinerji.text.matching import FoodIndex
from besin_sinerji.text.parser import parse_meal

BASE = dict(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active")
PROFILE = UserProfile(**BASE)


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    service.prepare_database(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def index(conn):
    return FoodIndex.from_connection(conn)


def _parsed(index, text):
    return [(i.food_name, i.amount_g) for i in parse_meal(index, text).items]


@pytest.mark.parametrize(
    "text, expected, kcal",
    [
        ("Bir bardak çay ve bir adet yumurta", [("çay", 100.0), ("yumurta", 50.0)], (75, 85)),
        ("Bir çikolatalı poğaça", [("çikolatalı poğaça", 75.0)], (280, 360)),
        ("İki adet patatesli börek", [("patatesli börek", 300.0)], (450, 650)),
        ("Bir tabak mantı", [("mantı", 170.0)], (500, 600)),
        ("Bir kase mercimek çorbası", [("mercimek çorbası", 250.0)], (100, 180)),
        ("Bir dilim ev yapımı kek", [("kek", 60.0)], (190, 250)),
        ("Bir porsiyon tavuklu pilav", [("tavuklu pilav", 200.0)], (260, 360)),
        ("Bir bardak süt ve iki dilim ekmek", [("süt", 200.0), ("beyaz ekmek", 50.0)], (230, 280)),
    ],
)
def test_requested_scenarios_are_fully_counted(conn, index, text, expected, kcal):
    parse = parse_meal(index, text)
    meal = calculate_meal(conn, [i.to_meal_item() for i in parse.items])

    assert _parsed(index, text) == expected
    assert parse.warnings == ()
    assert meal.excluded_items == ()
    assert kcal[0] <= meal.totals["energy"].amount <= kcal[1]


def test_breakfast_sentence_reports_estimate_and_measured_foods(conn):
    analysis = analyze_text(
        conn, "Kahvaltıda bir bardak çay, bir çikolatalı poğaça ve bir adet yumurta yedim.", PROFILE
    )
    lines = analysis.response.section("estimates").lines

    assert len(analysis.meal.items) == 3
    assert any("tahmin" in line and "çikolatalı poğaça" in line for line in lines)
    assert any("ölçülmüş" in line and "çay ve yumurta" in line for line in lines)
    assert "çikolatalı poğaça" in fallback_text(analysis.text, analysis)


def test_unknown_filling_is_composed_from_known_foods(index):
    parse = parse_meal(index, "1 adet vişneli poğaça")
    base, filling = parse.items

    assert (base.food_name, filling.food_name) == ("sade poğaça", "vişne")
    assert base.amount_g + filling.amount_g == pytest.approx(70.0)
    assert filling.amount_g / 70 == pytest.approx(index.families["pogaca"].filling_share, abs=0.01)
    assert base.display_name == "sade poğaça (vişneli poğaça tahmini)"
    assert len(parse.estimates) == 1
    assert "peynirli poğaça tarifinden" in parse.estimates[0]


def test_composed_estimate_keeps_allergens_of_the_filling(conn):
    profile = UserProfile(**BASE, allergies=(Allergy("tree_nut"),))

    for text in ("1 dilim fındıklı kek", "fındıklı kek"):
        analysis = analyze_text(conn, text, profile)
        assert [w.code for w in analysis.checks.warnings if w.kind == "allergy"] == ["tree_nut"]


def test_grams_of_a_composed_dish_are_split(index):
    parse = parse_meal(index, "200 g fındıklı kek")

    assert sum(i.amount_g for i in parse.items) == pytest.approx(200.0)


@pytest.mark.parametrize(
    "text, food",
    [
        ("2 dilim köy ekmeği", "beyaz ekmek"),
        ("1 yemek kaşığı çilek reçeli", "reçel"),
        ("1 bardak armut suyu", "şeftali suyu"),
        ("1 bardak laktozsuz süt", "süt"),
        ("1 kase çorba", "mercimek çorbası"),
        ("1 porsiyon pilav", "pirinç pilavı"),
        ("1 fincan kahve", "filtre kahve"),
    ],
)
def test_near_matches_are_counted_and_marked(index, text, food):
    parse = parse_meal(index, text)
    item = parse.items[0]

    assert len(parse.items) == 1
    assert item.food_name == food and item.amount_g > 0
    assert item.match_confidence < 0.9
    assert parse.estimates and not parse.unrecognized


@pytest.mark.parametrize(
    "text, food",
    [
        ("bir patetesli börek", "patatesli börek"),
        ("1 tane çikolatlı poaça", "çikolatalı poğaça"),
        ("1 kaşarlı sucuklu tost", "karışık tost"),
        ("1 bardak ıhlamur çayı", "bitki çayı"),
        ("1 sandöviç", "peynirli sandviç"),
    ],
)
def test_typos_and_word_order_find_the_right_food(index, text, food):
    assert [i.food_name for i in parse_meal(index, text).items] == [food]


@pytest.mark.parametrize(
    "text", ["1 porsiyon kokoreç", "1 kase kelle paça çorbası", "1 yemek kaşığı badem ezmesi", "1 bardak et suyu"]
)
def test_unreliable_matches_ask_instead_of_guessing(index, text):
    parse = parse_meal(index, text)

    assert parse.items == ()
    assert len(parse.warnings) == 1


def test_joined_modifiers_stay_in_one_dish(index):
    parse = parse_meal(index, "1 porsiyon peynirli ve domatesli omlet")

    assert {i.food_name for i in parse.items} == {"omlet", "beyaz peynir", "domates"}
    assert sum(i.amount_g for i in parse.items) == pytest.approx(120.0)


def test_range_is_averaged_and_ablative_suffix_is_understood(index):
    assert _parsed(index, "3-4 tane siyah zeytin") == [("siyah zeytin", 14.0)]
    assert _parsed(index, "1 kase mercimek çorbasından içtim") == [("mercimek çorbası", 250.0)]


def test_missing_measure_uses_the_foods_own_serving(index):
    item = parse_meal(index, "1 tabak kuru fasulye").items[0]

    assert item.amount_g == index.portions[item.food_id]["porsiyon"]
    assert any("tabak" in e for e in parse_meal(index, "1 tabak kuru fasulye").estimates)


def test_same_measure_differs_by_food(index):
    grams = {f: parse_meal(index, f"1 adet {f}").items[0].amount_g for f in ("yumurta", "simit", "lahmacun", "elma")}

    assert len(set(grams.values())) == 4


def test_loaf_and_whole_fruit_are_not_taken_as_a_slice(index):
    assert parse_meal(index, "1 adet karpuz").items[0].amount_g is None
    assert parse_meal(index, "1 adet ekmek").items[0].amount_g is None


def test_measured_food_has_no_estimate_section(conn):
    analysis = analyze_text(conn, "1 adet yumurta ve 1 elma", PROFILE)

    assert analysis.response.section("estimates") is None


def test_assistant_items_use_the_same_estimates(index):
    items, unresolved = resolve_items(
        index, [{"gida": "vişneli poğaça", "yazilan": "2 vişneli poğaça", "miktar": 2, "olcu": "adet"}]
    )
    parse = build_parse(index, "2 vişneli poğaça", "breakfast", items)

    assert unresolved == []
    assert sum(i.amount_g for i in parse.items) == pytest.approx(140.0)
    assert parse.estimates


def test_candidate_chosen_by_assistant_is_marked_as_estimate(index):
    pizza = next(i for i, name in index.names.items() if name == "pizza")
    items, _ = resolve_items(
        index, [{"gida": "focaccia", "food_id": pizza, "yazilan": "1 dilim focaccia", "miktar": 1, "olcu": "dilim"}]
    )
    item = build_parse(index, "1 dilim focaccia", "lunch", items).items[0]

    assert item.display_name == "pizza (focaccia tahmini)"
    assert item.estimates


def test_card_and_saved_meal_keep_the_estimate(conn):
    conn.execute("SAVEPOINT estimate")
    try:
        user = service.save_profile(conn, PROFILE)
        saved = service.analyze_meal(conn, "1 adet vişneli poğaça", user, save=True)
        card = meal_card(saved.analysis)
        entry = service.history(conn, user.user_id)[0]

        assert all("tahmini" in f["name"] and f["estimated"] for f in card["foods"])
        assert all("tahmin" in i.portion_note for i in entry.meal.items)
        assert entry.analysis.nutrient_summary["estimates"]
    finally:
        conn.execute("ROLLBACK TO estimate")
        conn.execute("RELEASE estimate")


def test_family_shares_come_from_recipes(conn):
    families = {f.name: f for f in family_repository.list_families(conn)}
    basis = repo.get_food_by_name(conn, families["poğaça"].share_source)

    assert basis.source == "Tarif hesaplaması"
    assert all(0 < f.filling_share < 0.5 for f in families.values() if f.filling_share is not None)


@pytest.mark.parametrize(
    "loader, record",
    [
        (seed_food_defaults, '[{"term": "pilav", "food": "elma"}]'),
        (seed_food_defaults, '[{"term": "pilav", "food": "yok böyle"}]'),
        (
            seed_food_families,
            '[{"name": "x", "terms": ["x"], "base": "kek", "portions_from": null,'
            ' "filling_from": {"recipe": "cevizli kek", "ingredients": ["elma"]}, "filling_categories": []}]',
        ),
    ],
)
def test_invalid_family_seed_is_rejected(conn, tmp_path, loader, record):
    path = tmp_path / "kayit.json"
    path.write_text(record, encoding="utf-8")

    with pytest.raises(SeedError):
        loader(conn, path)


@pytest.mark.parametrize(
    "text",
    [
        "1 tabak yoğurtlu mantı",
        "yoğurtlu 1 tabak mantı",
        "1 tabak sarımsaklı yoğurtlu mantı",
        "1 tabak kıymalı yoğurtlu mantı",
        "1 tabak yoğurtlu kayseri mantısı",
    ],
)
def test_yogurt_in_the_recipe_is_counted_and_shown(conn, text):
    parse = parse_meal(conn, text)
    lines = analyze_text(conn, text, PROFILE).response.section("estimates").lines

    assert [(i.food_name, i.amount_g) for i in parse.items] == [("yoğurtlu mantı", 300.0)]
    assert parse.warnings == ()
    assert not any("hesaba katılmadı" in line for line in lines)
    assert any("yoğurt" in line and "dahil" in line for line in lines)


def test_removed_ingredient_is_reported_as_still_included(conn):
    parse = parse_meal(conn, "1 porsiyon yoğurtsuz iskender")

    assert [i.food_name for i in parse.items] == ["iskender"]
    assert "yoğurt var ve çıkarılmadı" in parse.estimates[0]


def test_plain_and_yogurt_manti_are_separate_dishes(conn):
    def totals(text):
        items = [i.to_meal_item() for i in parse_meal(conn, text).items]
        return calculate_meal(conn, items).totals

    plain, yogurt = totals("1 tabak mantı"), totals("1 tabak yoğurtlu mantı")
    added = totals("128 g yoğurt")

    assert parse_meal(conn, "1 tabak yoğurtsuz mantı").items[0].food_name == "mantı"
    for code in ("energy", "protein", "calcium"):
        assert yogurt[code].amount - plain[code].amount == pytest.approx(added[code].amount, rel=0.1)


def test_without_is_never_read_as_with(conn):
    parse = parse_meal(conn, "1 bardak şekersiz çay")

    assert [i.food_name for i in parse.items] == ["çay"]
