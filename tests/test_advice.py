from __future__ import annotations

from datetime import datetime

import pytest
from google.genai import types

from besin_sinerji import service
from besin_sinerji.assistant.agent import NutritionAssistant, answer
from besin_sinerji.data import food_repository, meal_repository
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, UserProfile
from besin_sinerji.nutrition.advice import daily_advice, is_raw_ingredient, pick_portion
from besin_sinerji.response.advice import TITLE, advice_text
from besin_sinerji.rules.checks import diet_conflicts

PROFILE = UserProfile(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active")
BREAKFAST = "2 yumurta, 1 dilim beyaz peynir, 5 zeytin, 2 dilim beyaz ekmek ve 1 çay bardağı çay"


@pytest.fixture(scope="module")
def seeded():
    connection = connect(MEMORY_DB)
    service.prepare_database(connection)
    yield connection
    connection.close()


@pytest.fixture
def conn(seeded):
    seeded.execute("SAVEPOINT test")
    yield seeded
    seeded.execute("ROLLBACK TO test")
    seeded.execute("RELEASE test")


def items_for(conn, text: str, profile: UserProfile = PROFILE):
    return service.meal_items(service.analyze_meal(conn, text, profile).analysis)


def suggested_ids(advice) -> list[int]:
    return [s.food_id for foods in advice.suggestions.values() for s in foods]


def test_empty_day_lists_every_target_as_gap(conn):
    advice = daily_advice(conn, PROFILE, [], 0)
    codes = {g.code for g in advice.gaps}
    assert {"vitamin_b12", "iron", "calcium", "protein", "fiber"} <= codes
    assert "sodium" not in codes and "energy" not in codes
    assert all(g.amount == 0 and g.remaining == g.target for g in advice.gaps)
    assert advice.met == ()


def test_gaps_are_sorted_and_shrink_after_meal(conn):
    empty = {g.code: g for g in daily_advice(conn, PROFILE, [], 0).gaps}
    advice = daily_advice(conn, PROFILE, items_for(conn, BREAKFAST), 1)
    percents = [g.percent_of_target for g in advice.gaps]
    assert percents == sorted(percents)
    b12 = next((g for g in advice.gaps if g.code == "vitamin_b12"), None)
    assert b12 is None or b12.remaining < empty["vitamin_b12"].remaining


def test_suggestions_come_from_database_with_real_portions(conn):
    advice = daily_advice(conn, PROFILE, items_for(conn, BREAKFAST), 1)
    assert advice.suggestions
    for code, foods in advice.suggestions.items():
        assert len(foods) <= 3
        for s in foods:
            portions = food_repository.get_portions(conn, s.food_id)
            assert pick_portion(portions) == s.portion
            per_100 = food_repository.get_food_nutrients(conn, s.food_id)[code].amount_per_100g
            assert s.amount == pytest.approx(per_100 * s.portion.grams / 100, abs=1e-3)
            assert not is_raw_ingredient(s.name)


def test_same_food_is_not_suggested_twice(conn):
    ids = suggested_ids(daily_advice(conn, PROFILE, [], 0))
    assert len(ids) == len(set(ids))


def test_allergens_are_never_suggested(conn):
    profile = UserProfile(**{**PROFILE.__dict__, "allergies": (Allergy("milk"), Allergy("fish"))})
    ids = suggested_ids(daily_advice(conn, profile, [], 0, max_gaps=20))
    allergens = food_repository.get_allergens_for_foods(conn, ids)
    assert ids
    assert not any({"milk", "fish"} & set(a) for a in allergens.values())


def test_vegan_profile_gets_only_plant_foods(conn):
    profile = UserProfile(**{**PROFILE.__dict__, "diet_pattern": "vegan"})
    ids = suggested_ids(daily_advice(conn, profile, [], 0, max_gaps=20))
    assert ids
    assert not diet_conflicts(conn, ids, "vegan")


def test_suggestions_do_not_push_day_over_upper_limit(conn):
    advice = daily_advice(conn, PROFILE, items_for(conn, BREAKFAST), 1, max_gaps=20)
    for s in (s for foods in advice.suggestions.values() for s in foods):
        values = food_repository.get_food_nutrients(conn, s.food_id)
        for c in advice.comparison.nutrients.values():
            value = values.get(c.code)
            if c.upper_amount is None or value is None or value.amount_per_100g is None:
                continue
            assert (c.amount or 0) + value.amount_per_100g * s.portion.grams / 100 <= c.upper_amount


def test_met_targets_are_reported(conn):
    advice = daily_advice(conn, PROFILE, items_for(conn, "1 porsiyon dana ciğeri"), 1)
    assert "B12 vitamini" in advice.met
    assert "vitamin_b12" not in advice.suggestions


def test_raw_ingredients_are_recognized():
    assert is_raw_ingredient("kırmızı mercimek (kuru)")
    assert is_raw_ingredient("beyaz un")
    assert not is_raw_ingredient("mercimek çorbası")
    assert not is_raw_ingredient("çiğ köfte")


def test_advice_text_mentions_gap_and_food(conn):
    advice = daily_advice(conn, PROFILE, items_for(conn, BREAKFAST), 1)
    text = advice_text(advice)
    gap = advice.gaps[0]
    first = advice.suggestions[gap.code][0]
    assert text.startswith(f"**{TITLE}**")
    assert gap.name in text and first.name in text
    assert "kcal enerji alanın kaldı" in text


def test_list_meals_on_filters_by_local_day(conn):
    user_id = service.save_profile(conn, PROFILE).user_id
    service.analyze_meal(conn, BREAKFAST, service.save_profile(conn, PROFILE, user_id), save=True)
    old = meal_repository.create_meal(conn, "eski öğün", user_id)
    conn.execute("UPDATE Meal SET created_at = '2020-01-01 10:00:00' WHERE meal_id = ?", (old,))
    assert len(meal_repository.list_meals_on(conn, user_id, service.today())) == 1
    assert meal_repository.list_meals_on(conn, user_id, "2020-01-01")[0].meal_id == old


def test_day_advice_combines_saved_and_unsaved_meals(conn):
    profile = service.save_profile(conn, PROFILE)
    service.analyze_meal(conn, BREAKFAST, profile, save=True)
    lunch = items_for(conn, "1 kase mercimek çorbası", profile)
    advice = service.day_advice(conn, profile, lunch, 1)
    assert advice.meal_count == 2
    assert {i.label for i in advice.day.items} >= {"yumurta", "mercimek çorbası"}


def test_rule_based_answer_appends_daily_advice(conn):
    reply = answer(conn, PROFILE, BREAKFAST, None)
    assert f"**{TITLE}**" in reply.text


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def generate_content(self, *, model, contents, config):
        self.requests.append(list(contents))
        return self.responses.pop(0)


class FakeClient:
    def __init__(self, responses):
        self.models = FakeModels(responses)


def call_response(name: str, args: dict) -> types.GenerateContentResponse:
    part = types.Part(function_call=types.FunctionCall(name=name, args=args, id="c0"))
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))])


def text_response(text: str) -> types.GenerateContentResponse:
    part = types.Part(text=text)
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))])


def last_tool_result(client: FakeClient) -> dict:
    request = client.models.requests[-1]
    return next(p.function_response.response for c in reversed(request) for p in c.parts or [] if p.function_response)


def test_meal_tool_result_includes_daily_advice(conn):
    args = {"ogun_zamani": "breakfast", "kalemler": [{"gida": "yumurta", "yazilan": "iki yumurta", "miktar": 2, "olcu": "adet"}]}
    client = FakeClient([call_response("ogun_analiz_et", args), text_response("tamam")])
    NutritionAssistant(client, "m", retry_delays=()).reply(conn, PROFILE, "iki yumurta yedim")
    result = last_tool_result(client)
    assert result["gunluk_durum"].startswith(f"**{TITLE}**")


def test_daily_tool_uses_previous_meals_of_the_day(conn):
    analysis = service.analyze_meal(conn, BREAKFAST, PROFILE).analysis
    earlier = service.meal_items(analysis)
    meals = [service.DayMeal(analysis, datetime.now().astimezone())]
    client = FakeClient([call_response("gunluk_durum", {}), text_response("öneriler")])
    reply = NutritionAssistant(client, "m", retry_delays=()).reply(
        conn, PROFILE, "akşam ne yemeliyim?", day_meals=meals
    )
    expected = advice_text(service.day_advice(conn, PROFILE, earlier, 1))
    assert last_tool_result(client) == {"gunluk_durum": expected}
    assert reply.text == "öneriler"
    assert reply.analyses == []
