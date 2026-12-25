from __future__ import annotations

from datetime import datetime

import pytest

from besin_sinerji import service
from besin_sinerji.assistant.agent import NutritionAssistant, answer
from besin_sinerji.data.models import UserProfile
from besin_sinerji.response.advice import advice_text
from besin_sinerji.text.parser import parse_meal
from test_assistant import FakeClient, call_response, conn, seeded, text_response, tool_results  # noqa: F401

PROFILE = UserProfile(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active")
LUNCH = "öğlen 1 kase mercimek çorbası, 1 porsiyon pirinç pilavı ve tavuk but"
SOUP = {"gida": "mercimek çorbası", "yazilan": "1 kase mercimek çorbası", "miktar": 1, "olcu": "kase"}
RICE = {"gida": "pirinç pilavı", "yazilan": "1 porsiyon pirinç pilavı", "miktar": 1, "olcu": "porsiyon"}
CHICKEN = {"gida": "tavuk but", "yazilan": "tavuk butu 75gram", "gram": 75}
FOLLOW_UP = "tavuk butu 75gram onu da ekler misin"
EATEN_AT = datetime(2026, 12, 25, 12, 30).astimezone()


@pytest.fixture
def user(conn):  # noqa: F811
    return service.save_profile(conn, PROFILE)


def first_meal(conn, user, text=LUNCH, save=False):  # noqa: F811
    result = service.analyze_meal(conn, text, user, save)
    return service.DayMeal(result.analysis, EATEN_AT, result.meal_id)


def ask(conn, user, meals, text, action, items, save=False, meal_time="lunch", **extra):  # noqa: F811
    args = {"ogun_zamani": meal_time, "kalemler": items, **extra}
    if action:
        args["islem"] = action
    client = FakeClient([call_response(("ogun_analiz_et", args)), text_response("Tamam.")])
    reply = NutritionAssistant(client, "m", retry_delays=()).reply(conn, user, text, save=save, day_meals=meals)
    return reply, tool_results(client.models.requests[-1])[-1]


def foods(reply):
    return [(i.food_name, i.amount_g) for i in reply.latest.analysis.parse.items]


@pytest.mark.parametrize(
    ("action", "items"),
    [("ekle", [CHICKEN]), ("ekle", [SOUP, RICE, CHICKEN]), ("yeni_ogun", [SOUP, RICE, CHICKEN]), (None, [SOUP, RICE, CHICKEN])],
)
@pytest.mark.parametrize("meal_time", ["lunch", "unknown"])
def test_missing_amount_completes_the_same_meal(conn, user, action, items, meal_time):  # noqa: F811
    meals = [first_meal(conn, user)]
    assert meals[0].analysis.parse.items[2].amount_g is None
    reply, result = ask(conn, user, meals, FOLLOW_UP, action, items, meal_time=meal_time)
    assert foods(reply) == [("mercimek çorbası", 250.0), ("pirinç pilavı", meals[0].analysis.parse.items[1].amount_g), ("tavuk but", 75.0)]
    assert reply.replaced is meals[0]
    assert result["guncellenen_ogun"] is True
    service.update_day(meals, reply.latest, reply.replaced)
    assert len(meals) == 1 and meals[0].eaten_at == EATEN_AT
    assert service.unsaved_items(meals)[1] == 1


def test_same_food_again_is_added(conn, user):  # noqa: F811
    tea = {"gida": "çay", "yazilan": "1 bardak çay", "miktar": 1, "olcu": "bardak"}
    meals = [first_meal(conn, user, "sabah 1 çay bardağı çay ve 1 haşlanmış yumurta")]
    reply, _ = ask(conn, user, meals, "1 bardak çay daha ekle", "ekle", [tea], meal_time="breakfast")
    assert [name for name, _ in foods(reply)] == ["çay", "yumurta", "çay"]


def test_new_meal_stays_separate(conn, user):  # noqa: F811
    meals = [first_meal(conn, user)]
    reply, result = ask(conn, user, meals, "akşam 1 kase mercimek çorbası", "yeni_ogun", [SOUP], meal_time="dinner")
    assert reply.replaced is None and "guncellenen_ogun" not in result
    service.update_day(meals, reply.latest, reply.replaced)
    assert len(meals) == 2


def test_addition_goes_to_the_named_meal(conn, user):  # noqa: F811
    breakfast = first_meal(conn, user, "sabah 1 haşlanmış yumurta")
    meals = [breakfast, first_meal(conn, user)]
    tea = {"gida": "çay", "yazilan": "1 çay", "miktar": 1, "olcu": "çay bardağı"}
    reply, _ = ask(conn, user, meals, "kahvaltıya 1 çay ekle", "ekle", [tea], meal_time="breakfast")
    assert reply.replaced is breakfast


def test_correction_changes_only_the_named_food(conn, user):  # noqa: F811
    meals = [first_meal(conn, user)]
    two = {**SOUP, "yazilan": "2 kase mercimek çorbası", "miktar": 2}
    reply, _ = ask(conn, user, meals, "aslında 2 kase çorbaydı, pilav yemedim", "duzelt", [two], cikarilanlar=["pirinç pilavı"])
    assert foods(reply) == [("mercimek çorbası", 500.0), ("tavuk but", None)]


def test_removing_everything_is_refused(conn, user):  # noqa: F811
    meals = [first_meal(conn, user, "öğlen 1 kase mercimek çorbası")]
    reply, result = ask(conn, user, meals, "çorbayı içmedim", "duzelt", [], cikarilanlar=["mercimek çorbası"])
    assert "hata" in result and reply.analyses == [] and reply.replaced is None


def test_saved_meal_is_updated_in_place(conn, user):  # noqa: F811
    meals = [first_meal(conn, user, save=True)]
    reply, _ = ask(conn, user, meals, FOLLOW_UP, "ekle", [CHICKEN])
    entries = service.history(conn, user.user_id)
    assert reply.latest.saved and len(entries) == 1
    assert [i.amount_g for i in entries[0].meal.items][-1] == 75
    assert service.saved_items_on(conn, user.user_id, EATEN_AT.date().isoformat())[1] == 1


def test_deleted_meal_is_not_brought_back(conn, user):  # noqa: F811
    meals = [first_meal(conn, user, save=True)]
    service.delete_meal(conn, user.user_id, meals[0].meal_id)
    reply, _ = ask(conn, user, meals, FOLLOW_UP, "ekle", [CHICKEN])
    assert reply.replaced is None and foods(reply) == [("tavuk but", 75.0)]


def test_daily_total_counts_the_updated_meal_once(conn, user):  # noqa: F811
    for save in (False, True):
        meals = [first_meal(conn, user, save=save)]
        _, result = ask(conn, user, meals, FOLLOW_UP, "ekle", [CHICKEN])
        whole = first_meal(conn, user, "öğlen 1 kase mercimek çorbası, 1 porsiyon pirinç pilavı ve 75 gram tavuk but")
        items = service.meal_items(whole.analysis)
        service.delete_history(conn, user.user_id)
        assert result["gunluk_durum"] == advice_text(service.day_advice(conn, user, items, 1))


@pytest.mark.parametrize("text", [FOLLOW_UP, "75 gram tavuk but", "75 gram tavuk but ekle"])
def test_rule_based_parser_also_updates_the_meal(conn, user, text):  # noqa: F811
    meals = [first_meal(conn, user)]
    reply = answer(conn, user, text, None, day_meals=meals)
    assert reply.replaced is meals[0]
    assert [name for name, _ in foods(reply)] == ["mercimek çorbası", "pirinç pilavı", "tavuk but"]
    assert foods(reply)[2][1] == 75


def test_rule_based_parser_keeps_a_new_meal_separate(conn, user):  # noqa: F811
    meals = [first_meal(conn, user)]
    assert answer(conn, user, "akşam 1 kase yoğurt", None, day_meals=meals).replaced is None
    assert answer(conn, user, "1 kase yoğurt", None, day_meals=meals).replaced is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [("2 ekler yedim", ["ekler"]), ("1 çay ekler misin", ["çay"]), ("1 çay ekle", ["çay"]), ("1 çay ekleyebilir misin", ["çay"]), ("1 ekler ekler misin", ["ekler"])],
)
def test_add_request_is_not_the_pastry(conn, text, expected):  # noqa: F811
    parse = parse_meal(conn, text)
    assert [i.food_name for i in parse.items] == expected
    assert parse.unrecognized == ()


def test_eclair_is_a_new_meal(conn, user):  # noqa: F811
    meals = [first_meal(conn, user)]
    assert answer(conn, user, "2 ekler yedim", None, day_meals=meals).replaced is None
